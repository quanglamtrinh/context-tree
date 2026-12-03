"""One explicitly requested inference turn through the native hosted App Server."""
from __future__ import annotations

import sys
import time
from threading import Event

from .composer import RESTRICTIONS, job_directory
from .project import new_id
from .runtime import AppServer, Runtime, check_drafting_session


def check_model() -> None:
    runtime = Runtime()
    try:
        if runtime.description.kind != "hosted":
            raise ValueError("The account check requires the hosted runtime.")
        runtime.start()
        cwd = job_directory(new_id(), new_id())
        with AppServer(runtime, restricted=True, private_profile=True, meta_dir=cwd, drafting=True) as server:
            settings = {"cwd": cwd, "ephemeral": True, **RESTRICTIONS}
            if runtime.description.new_session_model:
                settings["model"] = runtime.description.new_session_model
            reply = server.call("thread/start", settings)
            thread = check_drafting_session(reply, cwd, ephemeral=True, hosted=True)
            print(f"Testing {reply['modelProvider']} / {reply['model']} with one ephemeral turn.", flush=True)
            schema = {"type": "object", "additionalProperties": False, "required": ["answer"],
                      "properties": {"answer": {"type": "integer"}}}
            result, usage = server.draft_json(thread, "Return the product of 6 and 7 in the answer field.",
                                              schema, time.monotonic() + runtime.description.job_seconds, Event())
        if result != {"answer": 42}:
            raise ValueError("The turn completed but the answer failed the arithmetic check.")
        print("Hosted turn completed. Answer: 42.")
        if usage.get("inputTokens") is not None and usage.get("outputTokens") is not None:
            print(f"Reported usage: {usage['inputTokens']} input tokens, {usage['outputTokens']} output tokens.")
    finally:
        runtime.close()


if __name__ == "__main__":
    try:
        check_model()
    except (OSError, ValueError, RuntimeError, KeyError) as error:
        print(f"Hosted check failed: {error}", file=sys.stderr)
        sys.exit(1)
