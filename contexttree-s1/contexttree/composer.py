"""Private drafting jobs (Build prompt, Suggest fields) and how their results are applied.

A job runs only when the user asks for it. By default it is a fresh, ephemeral, restricted session that starts
with this one request: it never adds a turn to a node's native conversation, never runs a
tool or answers anything, never sees earlier drafting exchanges, and never appears among native sessions. The
earlier mechanism, a retained fork of the node's conversation at its last completed turn, stays available through
``fork_from`` but is not used by default.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from threading import Event

from .project import Node, Project, Suggestion, new_id, require_id
from .prompting import ROLE, build_key, classify_build, classify_suggest, suggest_key
from .runtime import AppServer, Cancelled, Runtime, RuntimeFailure, check_drafting_session, scoped_cwd


COMPOSER_SOURCE_KINDS = ["cli", "vscode", "exec", "appServer", "unknown"]
RESTRICTIONS = {"sandbox": "read-only", "approvalPolicy": "never", "baseInstructions": ROLE}
RETRY_HINT = "Nothing was changed. Retry, or use Assemble without AI."


@dataclass(frozen=True)
class JobLimits:
    output_tokens: int | None
    seconds: float


@dataclass(frozen=True)
class JobOutput:
    """The raw result of one job; it is classified before anything is applied."""
    text: str | None
    output_tokens: int | None
    limit: int | None
    seconds: float
    mechanism: str
    session: str | None = None
    input_tokens: int | None = None


@dataclass(frozen=True)
class JobOutcome:
    result: str
    message: str
    persist: bool = False
    added: int = 0
    kind: str = "build"


def job_directory(node: str, job: str) -> str:
    return f"/meta/{require_id(node)}/{require_id(job)}"


def composer_directory(node: str, cutoff: str | None) -> str:
    return f"/meta/{require_id(node)}/{require_id(cutoff) if cutoff else 'fresh'}"


def run_job(runtime: Runtime, node: str, request: str, schema: dict, cancel: Event, limits: JobLimits, *,
            fork_from: tuple[str, str] | None = None) -> JobOutput:
    """Run one drafting job and return its raw output. ``fork_from`` = (session, its folder) selects the earlier
    fork-based mechanism; it falls back to a fresh session when that conversation has no completed turn."""
    started = time.monotonic()
    deadline = started + limits.seconds
    if fork_from is not None:
        output = _run_fork(runtime, node, fork_from, request, schema, cancel, limits, deadline, started)
        if output is not None:
            return output
    if cancel.is_set():
        raise Cancelled("Cancelled before the private session was opened.")
    cwd = job_directory(node, new_id())
    with AppServer(runtime, restricted=True, private_profile=True, meta_dir=cwd, drafting=True) as server:
        reply = server.call("thread/start", {"cwd": cwd, "ephemeral": True, **RESTRICTIONS})
        thread = check_drafting_session(reply, cwd, ephemeral=True, hosted=runtime.description.kind == "hosted")
        text, usage = server.draft_text(thread, request, schema, deadline, cancel)
    return JobOutput(text, usage.get("outputTokens"), limits.output_tokens, round(time.monotonic() - started, 1),
                     "fresh", thread, usage.get("inputTokens"))


def _run_fork(runtime: Runtime, node: str, fork_from: tuple[str, str], request: str, schema: dict, cancel: Event,
              limits: JobLimits, deadline: float, started: float) -> JobOutput | None:
    source, source_cwd = fork_from
    with AppServer(runtime) as reader:
        reader.exact(source, source_cwd or scoped_cwd(node))
        turns = reader.turns(source)
    if not turns:
        return None
    cutoff = require_id(turns[-1]["id"])
    if cancel.is_set():
        raise Cancelled("Cancelled before the private session was opened.")
    cwd = composer_directory(node, cutoff)
    thread = None
    try:
        with AppServer(runtime, restricted=True, meta_dir=cwd, drafting=True) as server:
            prior, archived = _saved_composer(server, cwd, source)
            options = {"cwd": cwd, **RESTRICTIONS}
            if prior:
                thread = prior
                if archived:
                    server.call("thread/unarchive", {"threadId": prior})
                reply = server.call("thread/resume", {"threadId": prior, "excludeTurns": True, **options})
            else:
                reply = server.call("thread/fork", {"threadId": source, "lastTurnId": cutoff, "excludeTurns": True,
                                                    "ephemeral": False, **options})
            thread = check_drafting_session(reply, cwd, ephemeral=False, expected=prior, forked_from=source,
                                            hosted=runtime.description.kind == "hosted")
            text, usage = server.draft_text(thread, request, schema, deadline, cancel)
    finally:
        if thread and not runtime.closed.is_set():
            _archive_composer(runtime, cwd, thread, source)
    return JobOutput(text, usage.get("outputTokens"), limits.output_tokens, round(time.monotonic() - started, 1),
                     "fork", thread, usage.get("inputTokens"))


def _saved_composer(server: AppServer, cwd: str, source: str | None) -> tuple[str | None, bool]:
    matches = []
    for archived in (False, True):
        listed = server.call("thread/list", {"cwd": cwd, "limit": 2, "archived": archived,
                                             "sourceKinds": COMPOSER_SOURCE_KINDS})
        if listed.get("nextCursor"):
            raise RuntimeFailure("Multiple private drafts match this boundary. No session was selected.")
        matches.extend((row, archived) for row in listed["data"])
    if not matches:
        return None, False
    if len(matches) != 1:
        raise RuntimeFailure("Multiple private drafts match this boundary. No session was selected.")
    row, archived = matches[0]
    thread_id = require_id(row["id"])
    if row["cwd"] != cwd or thread_id == source:
        raise RuntimeFailure("The private draft did not match the selected source and boundary.")
    # thread/list does not hydrate fork provenance; require it from the exact read.
    record = server.call("thread/read", {"threadId": thread_id, "includeTurns": False})["thread"]
    if (record["id"] != thread_id or record["cwd"] != cwd or record.get("ephemeral") is not False
            or record.get("forkedFromId") != source):
        raise RuntimeFailure("The saved draft's provenance did not match the selected boundary.")
    return thread_id, archived


def _archive_composer(runtime: Runtime, cwd: str, thread: str, source: str | None) -> None:
    # Closing the writer first releases its lock, even if a draft was interrupted.
    with AppServer(runtime, restricted=True, meta_dir=cwd) as server:
        found, archived = _saved_composer(server, cwd, source)
        if found != thread:
            raise RuntimeFailure("The private draft could not be found at its saved location.")
        if not archived:
            server.call("thread/archive", {"threadId": thread})
        if _saved_composer(server, cwd, source) != (thread, True):
            raise RuntimeFailure("Codex did not archive the private draft. Nothing was applied.")


def failure_detail(error: BaseException) -> str:
    if isinstance(error, TimeoutError):
        return "the job exceeded its time limit"
    text = str(error).strip().rstrip(".")
    return text[:1].lower() + text[1:] if text else type(error).__name__


def apply_build(project: Project, node: Node, started_key: str, output: JobOutput | None,
                error: BaseException | None, cancelled: bool, started: bool) -> JobOutcome:
    """Apply a finished Build to the node and the inputs it was started for. Only an accepted output changes
    anything: it becomes the current revision, the model's text followed by the fields that have a value and the
    knowledge, word for word. Build returns the prompt only; Suggest fields is the one source of suggestions."""
    if cancelled or isinstance(error, Cancelled):
        return JobOutcome("cancelled", "Build cancelled. Nothing was changed.")
    if error is not None or output is None:
        detail = failure_detail(error) if error is not None else "no result was returned"
        return JobOutcome("failed", f"Building the prompt failed: {detail}. {RETRY_HINT}")
    inputs = project.prompt_inputs(node, started)
    if node.archived or project.nodes.get(node.id) is not node or build_key(inputs) != started_key:
        return JobOutcome("stale", "The intent, fields or knowledge changed while the prompt was being built, so the "
                                   "result was discarded. Build again to use the changes.")
    verdict = classify_build(output.text, output.output_tokens, output.limit, inputs)
    if verdict.result != "accepted":
        lead = {"rejected": "The model's text was not used", "invalid": "The model's output was not usable",
                "truncated": "The model's output was not usable"}[verdict.result]
        return JobOutcome(verdict.result, f"{lead}: {verdict.detail}. {RETRY_HINT}")
    project.add_revision(node, verdict.prompt, "built", started_key, "AI-written draft")
    return JobOutcome("accepted", f"Prompt built for {node.title}: an AI-written draft. Review it before you copy it.",
                      persist=True)


SUGGEST_UNCHANGED = "Nothing was changed. The earlier suggestions are still here."


def apply_suggest(project: Project, node: Node, started_key: str, output: JobOutput | None,
                  error: BaseException | None, cancelled: bool, started: bool) -> JobOutcome:
    """Apply a finished Suggest fields job (CW Section 4.2). A valid result replaces the pending suggestions with its
    own batch, and an empty one clears them; a failed, cancelled or malformed run leaves them unchanged; a result for
    inputs that changed since the request is ignored. Added fields, edits to them, and snapshots are never touched."""
    if cancelled or isinstance(error, Cancelled):
        return JobOutcome("cancelled", f"Suggest fields cancelled. {SUGGEST_UNCHANGED}", kind="suggest")
    if error is not None or output is None:
        detail = failure_detail(error) if error is not None else "no result was returned"
        return JobOutcome("failed", f"Suggesting fields failed: {detail}. {SUGGEST_UNCHANGED}", kind="suggest")
    inputs = project.prompt_inputs(node, started)
    if node.archived or project.nodes.get(node.id) is not node or suggest_key(inputs) != started_key:
        return JobOutcome("stale", "The intent, fields or knowledge changed while suggestions were being made, so the "
                                   f"result was ignored. {SUGGEST_UNCHANGED}", kind="suggest")
    verdict = classify_suggest(output.text, output.output_tokens, output.limit, inputs)
    if verdict.result != "accepted":
        return JobOutcome(verdict.result, f"The model's output was not usable: {verdict.detail}. {SUGGEST_UNCHANGED}",
                          kind="suggest")
    earlier = bool(node.suggestions)
    kept = project.replace_suggestions(node, [Suggestion(name, value, basis, source, reason, "suggest")
                                              for name, value, basis, source, reason in verdict.suggestions])
    if not kept:
        cleared = " The earlier suggestions were cleared." if earlier else ""
        return JobOutcome("no_new", f"The model proposed no further fields.{cleared} Fields you added are unchanged.",
                          persist=earlier, kind="suggest")
    count = f"{len(kept)} new suggestion{'s' if len(kept) != 1 else ''}"
    if earlier:
        message = f"{count} replaced the earlier ones. Fields you added are unchanged."
    else:
        message = f"{count} for {node.title}. None is used until you add it."
    return JobOutcome("accepted", message, persist=True, added=len(kept), kind="suggest")
