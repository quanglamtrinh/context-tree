"""S1.5 job probe and outcome record: run real Build prompt / Suggest fields jobs on the pinned runtime.

Runs inside tests/s15/ns-run.sh (no display) against a disposable state, with the contexttree package of the commit
under test. It records, per job: the result as the product classifies it, timing, output tokens, the raw model
text, and a summary of what reached the local model (tools, instructions, output budget). It changes no logic: the
bridge is wrapped only to observe the adapted request. Model output is never acted on.
Usage (inside the namespace): jobs_probe.py <build|suggest> <a1|a2> <count> [...]
"""
from __future__ import annotations

import json
import sys
import time
from threading import Event, Lock

sys.path.insert(0, "/app")

from contexttree import composer, responses_bridge  # noqa: E402
from contexttree.composer import JobLimits, run_job  # noqa: E402
from contexttree.project import Field, Project  # noqa: E402
from contexttree.runtime import Runtime, STATE  # noqa: E402

OUT = STATE / "probe"
INPUTS = {
    "a1": ("Fix API validation", "Fix incorrect support status for unsupported methods.",
           [("Compatibility", "Preserve existing public behavior."), ("Testing", "Add regression tests."),
            ("Scope", "Minimal changes."), ("Output", "Explain root cause.")]),
    "a2": ("Create clothes website", "Create clothes website",
           [("Location", "New York, USA"), ("Target audience", "25–45 age group"),
            ("Pricing model", "Subscription model"), ("Marketing strategy", "Social media campaign")]),
    "a3": ("Create clothes website", "Create clothes website", []),
    "a4": ("Fix API validation", "Fix incorrect support status for unsupported methods in the API validation layer; "
           "keep the public API unchanged.", []),
}
lock = Lock()
requests: list[dict] = []


def tap() -> None:
    real = responses_bridge.adapt_responses_request

    def adapt(body: bytes, output_limit=None):
        adapted, converted = real(body, output_limit)
        request = json.loads(adapted)
        items = []
        for item in request.get("input") or []:
            content = item.get("content")
            text = content if isinstance(content, str) else "\n".join(
                part.get("text", "") for part in content or [] if isinstance(part, dict))
            items.append({"type": item.get("type"), "role": item.get("role"), "chars": len(text), "head": text[:160]})
        with lock:
            requests.append({"tools": [t.get("name") or t.get("type") for t in request.get("tools") or []],
                             "max_output_tokens": request.get("max_output_tokens"),
                             "format": ((request.get("text") or {}).get("format") or {}).get("type"),
                             "instructions_chars": len(request.get("instructions") or ""), "input": items})
        return adapted, converted

    responses_bridge.adapt_responses_request = adapt


def job(runtime: Runtime, kind: str, name: str, number: int) -> dict:
    title, description, fields = INPUTS[name]
    project = Project()
    node = project.create(title, objective=description)
    node.fields = [Field(n, v) for n, v in fields]
    with lock:
        requests.clear()
    limits = JobLimits(runtime.description.job_output_tokens, runtime.description.job_seconds)
    started = time.monotonic()
    output, error = None, None
    if kind == "build":
        from contexttree.prompting import BUILD_SCHEMA, build_key, build_request
        inputs = project.prompt_inputs(node, False)
        key = build_key(inputs)
        try:
            output = run_job(runtime, node.id, build_request(inputs), BUILD_SCHEMA, Event(), limits)
        except Exception as exc:  # recorded as the product would classify it
            error = exc
        outcome = composer.apply_build(project, node, key, output, error, False)
        applied = {"prompt": project.current(node).text if outcome.result == "accepted" else None,
                   "suggestions": [vars(s) for s in node.suggestions]}
    else:
        from contexttree.prompting import SUGGEST_SCHEMA, suggest_key, suggest_request
        inputs = project.prompt_inputs(node, False)
        key = suggest_key(inputs)
        try:
            output = run_job(runtime, node.id, suggest_request(inputs, node.dismissed), SUGGEST_SCHEMA, Event(),
                             limits)
        except Exception as exc:
            error = exc
        outcome = composer.apply_suggest(project, node, key, output, error, False)
        applied = {"suggestions": [vars(s) for s in node.suggestions], "fields": [vars(f) for f in node.fields]}
    with lock:
        seen = list(requests)
    row = {"kind": kind, "input": name, "run": number, "result": outcome.result, "message": outcome.message,
           "seconds": round(time.monotonic() - started, 1), "output_tokens": output.output_tokens if output else None,
           "limit": limits.output_tokens, "error": f"{type(error).__name__}: {error}" if error else None,
           "raw": output.text if output else None, "applied": applied, "model_requests": seen}
    print(json.dumps({k: row[k] for k in ("kind", "input", "run", "result", "seconds", "output_tokens", "error")},
                     ensure_ascii=False), flush=True)
    return row


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]
    plan = [(args[i], args[i + 1], int(args[i + 2])) for i in range(0, len(args), 3)]
    tap()
    runtime = Runtime()
    runtime.start()
    rows = []
    try:
        for kind, name, count in plan:
            for number in range(1, count + 1):
                rows.append(job(runtime, kind, name, number))
                (OUT / "runs.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
