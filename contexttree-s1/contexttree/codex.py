"""Codex integration for the pinned runtime (0.172.0).

This module alone maps App Server methods, item types and status strings to the
provider-neutral records in ``ledger``. It declares its capabilities as plain flags.
It also owns ContextTree's entries in the provider's hook file (S2): the provider's hook
event names and trust statuses appear here and in ``reporter.py`` only.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from .ledger import Command, HistoryRead, SessionRef, TurnObservation
from .runtime import AppServer, Cancelled, ProviderError, READER_RESPONSE_LIMIT, RuntimeFailure, require_id

PROVIDER = "codex"
PROFILE = "native"
CAPABILITIES = {"turn_listing": True, "historical_fork": True, "command_items": True, "lifecycle_signals": False}
LINEAGE_BASIS = "A fork keeps the source's turn anchors up to the stored boundary (verified on the pinned runtime)."
PAGE_SIZE = 10
MAX_PAGES = 400
LIST_PAGE = 50
SOURCE_KINDS = ["cli", "vscode", "exec", "appServer", "unknown"]
OUTPUT_DISPLAY_CAP = 64 * 1024

_COMMAND_STATES = {"inProgress": "running", "completed": "completed", "failed": "failed", "declined": "not_run"}
_COMMAND_ORIGINS = {"agent": "agent", "userShell": "user", "unifiedExecStartup": "agent_session_start",
                    "unifiedExecInteraction": "agent_session_input"}
_REASONS = (
    ("turn not found", "boundary_not_found", "The saved turn is not in the source conversation."),
    ("no rollout found", "source_missing", "The source conversation no longer exists in this profile."),
    ("is archived", "source_archived",
     "The source conversation is archived. ContextTree does not unarchive conversations."),
    ("invalid session id", "invalid_reference", "The saved conversation reference is not valid."),
    ("in progress", "source_busy", "The source conversation has a turn in progress at that point."),
    ("thread not loaded", "session_unreadable", "The conversation could not be found or read."),
    ("response-size limit", "page_too_large", "A page of history was too large to read at once."),
    ("disconnected", "provider_unavailable", "The provider process stopped while reading."),
)
_METHOD = re.compile(r"\b(?:thread|turn|item|review|account|config)/[A-Za-z/]+")
_page_hint: dict[str, int] = {}


def ref(session_id: str) -> SessionRef:
    return SessionRef(PROVIDER, PROFILE, session_id)


def explain(error: BaseException) -> tuple[str, str]:
    """A neutral reason code and plain text. Provider method names never reach the user."""
    if isinstance(error, TimeoutError):
        return "timeout", "The provider did not answer in time."
    message = error.provider_message if isinstance(error, ProviderError) else str(error)
    lowered = message.lower()
    for needle, code, plain in _REASONS:
        if needle in lowered:
            return code, plain
    text = _METHOD.sub("request", message).strip()[:200]
    return "provider_error", f"The provider could not complete the request: {text}"


def observe_turn(turn: dict) -> TurnObservation:
    items = turn.get("items") or []
    status, completed = turn.get("status"), turn.get("completedAt")
    if status == "completed":
        state = "completed"
    elif status == "interrupted":
        # A turn still running in another process reads as interrupted without a completion time.
        state = "interrupted" if completed is not None else "running"
    elif status == "failed":
        state = "failed"
    elif status == "inProgress":
        state = "running"
    else:
        state = "unknown"
    users, agent, commands, limitations, starts = [], None, [], [], []
    for item in items:
        kind = item.get("type")
        if isinstance(item.get("startedAtMs"), int):
            starts.append(item["startedAtMs"])
        if kind == "userMessage":
            parts = item.get("content") or []
            if any(part.get("type") != "text" for part in parts):
                limitations.append("Part of a user message was not text and is not shown.")
            text = "\n".join(part.get("text", "") for part in parts if part.get("type") == "text")
            users.append((str(item.get("id")), text, item.get("startedAtMs")))
        elif kind == "agentMessage":
            agent = (str(item.get("id")), item.get("text") or "")
        elif kind == "commandExecution":
            actions = item.get("commandActions") or []
            full = item.get("command") or ""
            short = actions[0].get("command") if len(actions) == 1 and actions[0].get("command") else full
            commands.append(Command(str(item.get("id")), full, short, item.get("cwd") or "", item.get("exitCode"),
                                    _COMMAND_STATES.get(item.get("status"), "unknown"),
                                    _COMMAND_ORIGINS.get(item.get("source"), "other"), item.get("durationMs")))
    types = {item.get("type") for item in items}
    if users:
        kind = "conversation"
    elif "contextCompaction" in types:
        kind = "compaction"
    elif commands and all(command.origin == "user" for command in commands):
        kind = "user_command"
    else:
        kind = "other"
    native = {"status": status, "items": len(items)}
    if turn.get("error"):
        native["error"] = str((turn.get("error") or {}).get("message", ""))[:300]
    return TurnObservation(str(turn["id"]), state, kind, turn.get("startedAt"), completed, turn.get("durationMs"),
                           min(starts) if starts else None, users, agent, commands, limitations, native)


def read_history(server: AppServer, session_id: str, page: int | None = None) -> HistoryRead:
    """Read every turn with its items from the beginning, following cursors. Never raises for provider errors."""
    page = page or _page_hint.get(session_id, PAGE_SIZE)
    turns, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"threadId": session_id, "itemsView": "full", "sortDirection": "asc", "limit": page}
        if cursor:
            params["cursor"] = cursor
        try:
            response = server.call("thread/turns/list", params)
        except Cancelled:
            raise
        except (RuntimeFailure, TimeoutError, OSError, ValueError, KeyError) as error:
            code, detail = explain(error)
            if code == "page_too_large":
                _page_hint[session_id] = max(1, page // 2)
            return HistoryRead(ref(session_id), False, turns, code, detail)
        turns.extend(observe_turn(turn) for turn in response.get("data") or [])
        cursor = response.get("nextCursor")
        if not cursor:
            return HistoryRead(ref(session_id), True, turns)
    return HistoryRead(ref(session_id), False, turns, "too_long",
                       "The history is longer than ContextTree reads in one pass.")


def list_sessions(server: AppServer, cwd: str, *, archived: bool = False) -> tuple[bool, list[dict]]:
    """Sessions whose working directory is exactly ``cwd``; the flag says whether the listing completed."""
    rows, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"cwd": cwd, "limit": LIST_PAGE, "sourceKinds": SOURCE_KINDS, "archived": archived}
        if cursor:
            params["cursor"] = cursor
        response = server.call("thread/list", params)
        rows.extend(row for row in response.get("data") or [] if row.get("cwd") == cwd)
        cursor = response.get("nextCursor")
        if not cursor:
            return True, rows
    return False, rows


def describe(server: AppServer, session_id: str) -> dict:
    """Identifying facts about a session, for a person to recognize it. No content is stored beyond a preview."""
    meta = server.call("thread/read", {"threadId": require_id(session_id), "includeTurns": False})["thread"]
    turns, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"threadId": session_id, "itemsView": "notLoaded", "sortDirection": "asc", "limit": LIST_PAGE}
        if cursor:
            params["cursor"] = cursor
        response = server.call("thread/turns/list", params)
        turns.extend(observe_turn(turn) for turn in response.get("data") or [])
        cursor = response.get("nextCursor")
        if not cursor:
            break
    return {"session": session_id, "cwd": meta.get("cwd") or "", "first_message": (meta.get("preview") or "")[:200],
            "started": meta.get("createdAt"), "turns": len(turns),
            "open_turn": any(turn.state == "running" for turn in turns), "forked_from": meta.get("forkedFromId")}


def session_status(server: AppServer, session_id: str) -> str:
    """present, archived or missing, from the provider's own session listing."""
    for archived in (False, True):
        response = server.call("thread/list", {"includedThreadIds": [require_id(session_id)], "archived": archived,
                                               "sourceKinds": SOURCE_KINDS, "limit": 2})
        if any(row.get("id") == session_id for row in response.get("data") or []):
            return "archived" if archived else "present"
    return "missing"


def fork_at(server: AppServer, source_id: str, boundary_anchor: str, cwd: str) -> str:
    """Fork the source through the boundary turn, inclusive. Never substitutes another turn."""
    return server.fork(require_id(source_id), require_id(boundary_anchor), cwd, ephemeral=False)


def fork_provenance(server: AppServer, session_id: str) -> str | None:
    return server.call("thread/read", {"threadId": require_id(session_id), "includeTurns": False})["thread"].get(
        "forkedFromId")


def fetch_details(server: AppServer, session_id: str, turn_anchor: str) -> dict:
    """Full message texts and command outputs for one turn, fetched on demand and never stored."""
    entries, cursor = [], None
    for _ in range(MAX_PAGES):
        params = {"threadId": require_id(session_id), "turnId": require_id(turn_anchor), "limit": LIST_PAGE}
        if cursor:
            params["cursor"] = cursor
        response = server.call("thread/items/list", params)
        entries.extend(response.get("data") or [])
        cursor = response.get("nextCursor")
        if not cursor:
            break
    texts, outputs = {}, {}
    for entry in entries:
        item = entry.get("item", entry)
        kind, anchor = item.get("type"), str(item.get("id"))
        if kind == "userMessage":
            texts[anchor] = "\n".join(p.get("text", "") for p in item.get("content") or [] if p.get("type") == "text")
        elif kind == "agentMessage":
            texts[anchor] = item.get("text") or ""
        elif kind == "commandExecution":
            output = item.get("aggregatedOutput")
            if output is None:
                outputs[anchor] = (None, False)
            else:
                outputs[anchor] = (output[:OUTPUT_DISPLAY_CAP], len(output) > OUTPUT_DISPLAY_CAP)
    return {"texts": texts, "outputs": outputs}


@dataclass
class Target:
    node: str
    seq: int
    session: str | None
    cwd: str
    live: bool
    discover: bool
    excluded: frozenset = frozenset()
    parent: str | None = None
    confirm: tuple = ()


@dataclass
class RoundResult:
    target: Target
    read: HistoryRead | None = None
    listing_complete: bool = False
    candidates: list[dict] | None = None
    bind: str | None = None
    problem: str | None = None
    detail: str | None = None
    extra: list = field(default_factory=list)
    confirmed: dict = field(default_factory=dict)
    unconfirmed: dict = field(default_factory=dict)


_PREFIX = re.compile(r"\b(?:thread|turn|item|review)/[A-Za-z/]+:\s*-?\d*\s*")


def scrub(text: str) -> str:
    """Remove provider method names and error codes from text shown to a person."""
    return _METHOD.sub("request", _PREFIX.sub("", text))


def run_round(runtime, targets: list[Target]) -> list[RoundResult]:
    """One bounded reconciliation round with a single short-lived reader process.

    A target's ``parent`` session is read first in the same round, so inherited turns can be
    matched to their origin; that read is returned in ``extra``.
    """
    results: list[RoundResult] = []
    server: AppServer | None = None
    try:
        for target in targets:
            result = RoundResult(target)
            results.append(result)
            try:
                if server is None:
                    server = AppServer(runtime, response_limit=READER_RESPONSE_LIMIT)
                for other in target.confirm:
                    # A signal named this session; only the provider's persisted history can confirm it exists.
                    try:
                        result.confirmed[other] = describe(server, require_id(other))
                    except (RuntimeFailure, TimeoutError, ValueError, KeyError) as error:
                        result.unconfirmed[other] = explain(error)[0]
                session = target.session
                if target.discover:
                    complete, rows = list_sessions(server, target.cwd)
                    others = [r["id"] for r in rows if r.get("id") not in target.excluded and r.get("id") != session]
                    result.listing_complete = complete
                    if session is None and complete and len(others) == 1:
                        session = result.bind = require_id(others[0])
                    else:
                        result.candidates = [describe(server, require_id(other)) for other in others]
                if session:
                    if target.parent:
                        result.extra.append(read_history(server, target.parent))
                    result.read = read_history(server, session)
                    if not result.read.complete and result.read.problem in ("page_too_large", "provider_unavailable"):
                        server.close()
                        server = None
            except Cancelled:
                raise
            except (RuntimeFailure, TimeoutError, OSError, ValueError, KeyError) as error:
                result.problem, result.detail = explain(error)
                if target.session and result.read is None:
                    result.read = HistoryRead(ref(target.session), False, [], result.problem, result.detail)
                if server is not None:
                    server.close()
                    server = None
    finally:
        if server is not None:
            server.close()
    return results


# Lifecycle hooks (S2) ---------------------------------------------------------------------------
# Three hooks in the managed profile's own hook file. Each runs the reporter that ContextTree mounts read-only into
# its terminals. "|| true" keeps the command's exit status at 0 even when the interpreter cannot start the reporter:
# exit code 2 would make the provider block a prompt or continue a stopped turn.
REPORTER = "/ct/reporter.py"
HOOK_SOURCE = "/profile/codex/hooks.json"
HOOK_TIMEOUT = 3
HOOK_EVENTS = (("SessionStart", "session-started"), ("UserPromptSubmit", "prompt-submitted"), ("Stop", "turn-stopped"))
OWN_PREFIX = f"/usr/bin/python3 -I -S -B {REPORTER} "
SIGNAL_STATES = ("not_installed", "waiting", "active", "changed", "switched_off", "unknown")
# Every released reporter (S2R): its version, the digest of reporter.py, and the hook command prefix it runs under.
# The agent reviews the hook command, not the file behind it. So the kind of a change decides what is needed:
#   - the reporter's capability (what it reads, where it writes, what it prints, which events it handles): a new
#     command (for example a versioned path), so that the agent asks for review again and the new reporter does not
#     run before that review;
#   - the task guidance text: not the reporter at all; consent again inside ContextTree (guidance.VERSION);
#   - anything else within the same capability: a new reporter version with the same command; nothing is asked.
# tests/test_hooks.py fails while reporter.py differs from the latest entry, so a change cannot ship without that
# decision being written down here.
REPORTER_RELEASES = {
    "reporter-1": ("e1222a82b8590bb1e2ac447ac9c5e9cb94e62777add2f35db612e497bd78b9b2", OWN_PREFIX),
}
REPORTER_VERSION = "reporter-1"


def hook_command(kind: str) -> str:
    return f"{OWN_PREFIX}{kind} || true"


HOOK_COMMANDS = tuple(hook_command(kind) for _, kind in HOOK_EVENTS)


def capabilities(signals_active: bool) -> dict:
    """The integration's capabilities; lifecycle signals only while ContextTree's hooks are installed and trusted."""
    return {**CAPABILITIES, "lifecycle_signals": bool(signals_active)}


def _own(handler) -> bool:
    return isinstance(handler, dict) and isinstance(handler.get("command"), str) and \
        handler["command"].startswith(OWN_PREFIX)


def _wanted(kind: str) -> dict:
    return {"type": "command", "command": hook_command(kind), "timeout": HOOK_TIMEOUT}


def read_hook_file(path: Path) -> dict:
    """The hook file as the provider reads it. A form ContextTree does not edit is refused, never rewritten."""
    if not path.exists():
        return {"hooks": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise ValueError(f"The agent's hook file could not be read ({error}). It was not changed.") from error
    groups_by_event = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(groups_by_event, dict) or not all(
            isinstance(groups, list) and all(isinstance(g, dict) and isinstance(g.get("hooks"), list) for g in groups)
            for groups in groups_by_event.values()):
        raise ValueError("The agent's hook file has a form ContextTree does not edit. It was not changed.")
    return data


def _write_hook_file(path: Path, data: dict) -> None:
    temporary = path.with_name("." + path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    os.replace(temporary, path)


def _without_own(groups: list) -> list:
    """The event's groups without ContextTree's handlers; a group left empty by that removal is dropped."""
    kept = []
    for group in groups:
        handlers = [h for h in group["hooks"] if not _own(h)]
        if handlers or not any(_own(h) for h in group["hooks"]):
            kept.append({**group, "hooks": handlers} if len(handlers) != len(group["hooks"]) else group)
    return kept


def install_hooks(path: Path) -> bool:
    """Add or update ContextTree's three entries, and nothing else. Each is its own group at the end of its event's
    list, so other hooks keep their positions. Returns whether the file changed; repeating it changes nothing."""
    data = read_hook_file(path)
    before = json.dumps(data, sort_keys=True)
    events = data["hooks"]
    for event, kind in HOOK_EVENTS:
        groups = events.get(event, [])
        own = [(i, h) for i, g in enumerate(groups) for h in g["hooks"] if _own(h)]
        if len(own) == 1 and own[0][1] == _wanted(kind) and groups[own[0][0]] == {"hooks": [_wanted(kind)]}:
            continue
        events[event] = _without_own(groups) + [{"hooks": [_wanted(kind)]}]
    if json.dumps(data, sort_keys=True) == before and path.exists():
        return False
    _write_hook_file(path, data)
    return True


def remove_hooks(path: Path) -> bool:
    """Delete ContextTree's entries, and nothing else. Returns whether the file changed."""
    if not path.exists():
        return False
    data = read_hook_file(path)
    before = json.dumps(data, sort_keys=True)
    events = data["hooks"]
    for event in list(events):
        if any(_own(h) for g in events[event] for h in g["hooks"]):
            kept = _without_own(events[event])
            if kept:
                events[event] = kept
            else:
                del events[event]
    if json.dumps(data, sort_keys=True) == before:
        return False
    _write_hook_file(path, data)
    return True


def installed_hooks(path: Path) -> str:
    """"none", "current" (exactly ContextTree's three current entries) or "other" (some of them, or older ones)."""
    try:
        data = read_hook_file(path)
    except ValueError:
        return "other"
    own = [(event, h) for event, groups in data["hooks"].items() for g in groups for h in g["hooks"] if _own(h)]
    if not own:
        return "none"
    current = sorted((event, json.dumps(h, sort_keys=True)) for event, h in own)
    wanted = sorted((event, json.dumps(_wanted(kind), sort_keys=True)) for event, kind in HOOK_EVENTS)
    return "current" if current == wanted else "other"


def list_hooks(server: AppServer) -> list[dict]:
    """The provider's own listing of the hooks it found, with each hook's trust status."""
    response = server.call("hooks/list", {"cwds": ["/work"]})
    return [hook for block in response.get("data") or [] for hook in block.get("hooks") or []]


def signal_state(listing: list[dict] | None, installed: str) -> str:
    """One of SIGNAL_STATES, from the provider's listing of ContextTree's own entries. "other" entries (an earlier
    version of them, or only some) read as changed: Install updates them, and the provider then asks again."""
    if installed == "none":
        return "not_installed"
    if installed != "current":
        return "changed"
    if listing is None:
        return "unknown"
    own = [h for h in listing if h.get("sourcePath") == HOOK_SOURCE and h.get("command") in HOOK_COMMANDS]
    if len(own) != len(HOOK_COMMANDS) or {h.get("command") for h in own} != set(HOOK_COMMANDS):
        return "unknown"
    if any(h.get("enabled") is False for h in own):
        return "switched_off"
    statuses = {h.get("trustStatus") for h in own}
    if "modified" in statuses:
        return "changed"
    if statuses <= {"trusted", "managed"}:
        return "active"
    return "waiting"
