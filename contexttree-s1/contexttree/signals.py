"""Signals from the native agent, and where they are kept (provider-neutral, Qt-free).

A signal says that something happened in a native session: it started, a prompt was submitted, or a turn stopped.
It carries identifiers, a time and, for a submitted prompt, the applied discovery state. It never carries prompt or
answer text, and it never supplies record content: it asks for a read of persisted history, says which session a
terminal shows, and records what was added to one prompt.

The store lives in the state directory with mode 0700: an inbox that reporters write one file each into, a bounded
log of processed signal IDs (so processing a signal twice changes nothing, also across restarts), bounded
diagnostics, a bounded registry of the terminals ContextTree opened, and one policy file per open terminal.
"""
from __future__ import annotations

import json
import os
import re
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

KINDS = ("session_started", "prompt_submitted", "turn_stopped")
STARTS = ("new", "resumed", "compacted", "forked")
ADDED = ("full", "reminder", "none")
SIGNAL_BYTES = 4096
INBOX_LIMIT = 500
PROCESSED_LIMIT = 5000
DIAGNOSTIC_LIMIT = 200
TERMINAL_LIMIT = 200
FILE = re.compile(r"\d{13}-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\.json\Z")
ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


@dataclass(frozen=True)
class Applied:
    """What was added to one submitted prompt, as the reporter decided it from the policy in force."""
    applied: bool
    added: str
    version: str | None = None
    epoch: int | None = None
    policy: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class Signal:
    id: str
    kind: str
    terminal: str | None
    session: str
    turn: str | None
    cwd: str | None
    start: str | None
    at: int
    reporter: str
    applied: Applied | None = None


def _identifier(value, name: str, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str) or not ID.match(value):
        raise ValueError(f"The signal's {name} is not an identifier.")
    return value


def _text(value, name: str, limit: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f"The signal's {name} is not usable.")
    return value


def parse(data) -> Signal:
    """A validated signal. Anything unexpected is refused: a signal holds identifiers, times and the applied state
    only, so any other key (prompt or answer text, for instance) makes the whole signal unusable."""
    allowed = {"signal", "id", "kind", "terminal", "session", "turn", "cwd", "start", "at", "reporter", "applied"}
    if not isinstance(data, dict) or data.get("signal") != 1 or set(data) - allowed:
        raise ValueError("Not a signal of a known version.")
    kind = data.get("kind")
    if kind not in KINDS:
        raise ValueError("Unknown signal kind.")
    start = data.get("start")
    if start is not None and (kind != "session_started" or start not in STARTS):
        raise ValueError("Unknown way a session started.")
    at = data.get("at")
    if not isinstance(at, int) or isinstance(at, bool) or not 0 < at < 10 ** 13:
        raise ValueError("The signal has no usable time.")
    applied = None
    if kind == "prompt_submitted":
        row = data.get("applied")
        keys = {"applied", "added", "version", "epoch", "policy", "reason"}
        if not isinstance(row, dict) or set(row) - keys or not isinstance(row.get("applied"), bool) \
                or row.get("added") not in ADDED or row["applied"] != (row["added"] != "none"):
            raise ValueError("The applied discovery state is not usable.")
        for name in ("epoch", "policy"):
            if row.get(name) is not None and (not isinstance(row[name], int) or isinstance(row[name], bool)):
                raise ValueError("The applied discovery state is not usable.")
        applied = Applied(row["applied"], row["added"], _text(row.get("version"), "version", 40), row.get("epoch"),
                          row.get("policy"), _text(row.get("reason"), "reason", 40))
    elif data.get("applied") is not None:
        raise ValueError("Only a submitted prompt has an applied discovery state.")
    return Signal(_identifier(data.get("id"), "id"), kind, _identifier(data.get("terminal"), "terminal", True),
                  _identifier(data.get("session"), "session"), _identifier(data.get("turn"), "turn", True),
                  _text(data.get("cwd"), "folder", 4096), start, at, _text(data.get("reporter"), "reporter", 40) or "",
                  applied)


@dataclass
class TerminalEntry:
    """A terminal ContextTree opened: its node, and the session it was opened on (None for a new conversation).
    ``guidance`` is the task guidance version its policies carried (S2R); a terminal is opened by one build."""
    id: str
    node: str
    opened: str
    opened_for: str | None = None
    closed: str | None = None
    guidance: str | None = None


def _write(path: Path, data) -> None:
    temporary = path.with_name("." + path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False)
    os.replace(temporary, path)


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default
    except (OSError, ValueError):
        return default


class SignalStore:
    def __init__(self, root: Path):
        self.root = root
        self.inbox = root / "inbox"
        self.terminals_dir = root / "terminals"
        for path in (root, self.inbox, self.terminals_dir):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
            if path.is_symlink():
                raise ValueError("The signal store must not be a symlink.")
            os.chmod(path, 0o700)
        self.processed: deque[str] = deque(_read(root / "processed.json", [])[-PROCESSED_LIMIT:],
                                           maxlen=PROCESSED_LIMIT)
        self.seen_ids = set(self.processed)
        self.diagnostics: deque[dict] = deque(_read(root / "diagnostics.json", [])[-DIAGNOSTIC_LIMIT:],
                                              maxlen=DIAGNOSTIC_LIMIT)
        rows = _read(root / "terminals.json", [])
        self.terminals: dict[str, TerminalEntry] = {}
        for row in rows[-TERMINAL_LIMIT:] if isinstance(rows, list) else []:
            try:
                entry = TerminalEntry(**row)
                _identifier(entry.id, "terminal")
            except (TypeError, ValueError):
                continue
            self.terminals[entry.id] = entry

    # Terminals and their policies ---------------------------------------------------------------
    def register(self, entry: TerminalEntry) -> None:
        _identifier(entry.id, "terminal")
        self.terminals[entry.id] = entry
        while len(self.terminals) > TERMINAL_LIMIT:
            oldest = next(iter(self.terminals))
            self.terminals.pop(oldest)
            self.remove_policy(oldest)
        self.save_terminals()

    def terminal(self, terminal_id: str | None) -> TerminalEntry | None:
        return self.terminals.get(terminal_id) if terminal_id else None

    def save_terminals(self) -> None:
        _write(self.root / "terminals.json", [asdict(e) for e in self.terminals.values()])

    def policy_dir(self, terminal_id: str) -> Path:
        return self.terminals_dir / _identifier(terminal_id, "terminal")

    def write_policy(self, terminal_id: str, policy: dict) -> None:
        folder = self.policy_dir(terminal_id)
        folder.mkdir(mode=0o700, exist_ok=True)
        _write(folder / "policy.json", policy)

    def remove_policy(self, terminal_id: str) -> None:
        folder = self.policy_dir(terminal_id)
        for name in ("policy.json", ".policy.json.tmp"):
            try:
                (folder / name).unlink()
            except FileNotFoundError:
                pass
        try:
            folder.rmdir()
        except OSError:
            pass

    # Inbox ------------------------------------------------------------------------------------
    def pending(self) -> list[Path]:
        """Complete signal files, oldest first. The inbox is bounded: beyond its limit the oldest are dropped."""
        try:
            names = sorted(name for name in os.listdir(self.inbox) if FILE.match(name))
        except FileNotFoundError:
            return []
        if len(names) > INBOX_LIMIT:
            for name in names[:len(names) - INBOX_LIMIT]:
                self.diagnostic("inbox_full", "A signal was dropped because the inbox was full.", file=name)
                self._unlink(self.inbox / name)
            names = names[len(names) - INBOX_LIMIT:]
        return [self.inbox / name for name in names]

    def load(self, path: Path) -> Signal | None:
        """The signal in ``path``, or None after recording why it cannot be used (the file is then removed)."""
        try:
            with path.open("rb") as stream:
                raw = stream.read(SIGNAL_BYTES + 1)
            if len(raw) > SIGNAL_BYTES:
                raise ValueError("The signal is larger than a signal can be.")
            return parse(json.loads(raw.decode("utf-8")))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            self.diagnostic("unusable_signal", str(error)[:200], file=path.name)
            self._unlink(path)
            return None

    def seen(self, signal_id: str) -> bool:
        return signal_id in self.seen_ids

    def finish(self, signal: Signal, path: Path | None) -> None:
        """Record the signal as processed first, then remove its file: a crash in between cannot repeat it."""
        if signal.id not in self.seen_ids:
            if len(self.processed) == self.processed.maxlen:
                self.seen_ids.discard(self.processed[0])
            self.processed.append(signal.id)
            self.seen_ids.add(signal.id)
            _write(self.root / "processed.json", list(self.processed))
        if path is not None:
            self._unlink(path)

    def diagnostic(self, code: str, detail: str, *, signal: Signal | None = None, file: str | None = None,
                   at: int | None = None) -> None:
        row = {"code": code, "detail": detail, "file": file, "at": at}
        if signal is not None:
            row.update({"signal": signal.id, "kind": signal.kind, "terminal": signal.terminal,
                        "session": signal.session, "turn": signal.turn, "at": signal.at})
        self.diagnostics.append(row)
        _write(self.root / "diagnostics.json", list(self.diagnostics))

    @staticmethod
    def _unlink(path: Path) -> None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
