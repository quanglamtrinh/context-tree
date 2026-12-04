"""CW native smoke (handoff CW Section 8.2, native checks 1-3) on the pinned runtime, in disposable state, on a private
Xvfb display. No hooks, and task discovery is not allowed, so nothing is added to any prompt.

Fixture keystrokes stand in for a person and are labelled in every event: a typed first prompt and a pasted prepared
prompt, in the terminal this test opened. Nothing is ever answered or approved. Model results are recorded, not judged:
a check that depends on what the lab model writes gets at most three attempts, and says so when none is usable.

Phases:
  --smoke-cw          Suggest fields twice with real jobs: the second run replaces the pending suggestions and leaves
                      the added fields as they are (1). Build prompt from an intent and added fields: the job's request,
                      captured test-only in this state, holds only what Section 4.3 allows, and an accepted prompt ends
                      with the added fields word for word (2). Copy, send, observe:
                      the snapshot is prepared, then observed, and the draft is cleared (3). From the retired s15 smoke:
                      the jobs add no turn and leave no session, a cancelled job changes nothing, and the phase ends
                      while a job is pending.
  --smoke-cw-restart  everything is as it was (the snapshot, the cleared draft, the suggestions); the pending job was not
                      resumed and is reported once.
"""
from __future__ import annotations

import copy
import json
import time
from dataclasses import asdict

from PyQt5 import QtTest, QtWidgets

from contexttree import ui
from contexttree.project import Field, load
from contexttree.prompting import DATA_HEADING, attached
from contexttree.runtime import STATE
from smoke import capture, emit, listed, ready, wait
from smoke_s1 import FINISHED, await_record, first_text, provider_turns, select, submit
from smoke_s2 import open_terminal
from smoke_s2r import grab, observed

VERIFY = STATE / "cw-verification.json"
REQUESTS = STATE / "cw-job-requests.jsonl"
ATTEMPTS = 3
JOB_WAIT = 260
# Text of other nodes, defaults, earlier fields and pending suggestions: never in a drafting request.
MARKERS = ("CT_CW_DEFAULT", "CT_CW_PARENT", "CT_CW_SIBLING", "CT_CW_EARLIER")
OBJECTIVE = "Write a small Python module that validates shipping addresses for an online shop."
INTENT = "Add a function that checks that a postcode has exactly five digits, with a short docstring."
OWN_FIELD = ("CW own field: test cases", "Include unit tests for valid and invalid postcodes.")
REAL_RUN_JOB = ui.run_job


def capturing_run_job(runtime, node_id, request, schema, cancel, limits, **options):
    """Test-only: keep the whole request ContextTree hands to each drafting job, then run the real job."""
    kind = "build" if "prompt" in schema["properties"] else "suggest"
    with REQUESTS.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"node": node_id, "kind": kind, "request": request}, ensure_ascii=False) + "\n")
    return REAL_RUN_JOB(runtime, node_id, request, schema, cancel, limits, **options)


def last_request(kind: str) -> str:
    rows = [json.loads(line) for line in REQUESTS.read_text(encoding="utf-8").splitlines()]
    return next(row for row in reversed(rows) if row["kind"] == kind)["request"]


def payload(request: str) -> dict:
    return json.loads(request.split(DATA_HEADING + "\n", 1)[1])


def job(window, node, start, name: str):
    start()
    assert window.job_cancel is not None, f"{name} did not start"
    wait(lambda: window.job_cancel is None, f"{name} did not finish", JOB_WAIT)
    return window.last_outcome[node.id]


def state(project, node) -> dict:
    return json.loads(json.dumps({
        "intent": node.intent, "objective": node.objective, "fields": [asdict(f) for f in node.fields],
        "draft": [asdict(f) for f in node.prompt_fields], "suggestions": [asdict(s) for s in node.suggestions],
        "dismissed": node.dismissed, "receipts": [asdict(r) for r in node.receipts], "revision": node.revision,
        "defaults": [asdict(f) for f in project.fields]}))


def add_own_field(window, node) -> None:
    """A field the person types in the draft table themselves."""
    if all(f.name != OWN_FIELD[0] for f in node.prompt_fields):
        window.prompt_fields.add(Field(*OWN_FIELD, origin="user"), notify=False)
        window.capture_draft()
    assert node.prompt_fields[-1].name == OWN_FIELD[0]


def check_requests(node) -> None:
    build, suggest = last_request("build"), last_request("suggest")
    for request in (build, suggest):
        assert not any(marker in request for marker in MARKERS), "a drafting request held text it may not hold"
    added = [f for f in node.prompt_fields if f.enabled]
    assert payload(build) == {
        "node_objective": {"title": node.title, "text": OBJECTIVE}, "request": INTENT,
        "fields": [{"name": f.name, "value": f.value} for f in added if f.value],
        "open_points": [f.name for f in added if not f.value],
        "background_from_earlier_work": [], "work_already_started": True}, payload(build)
    data = payload(suggest)
    assert (data["node_objective"], data["request"], data["background_from_earlier_work"]) == (
        {"title": node.title, "text": OBJECTIVE}, INTENT, []), data


# --smoke-cw ------------------------------------------------------------------------------------------------------
def cw(window):
    ui.run_job = capturing_run_job
    project = window.project
    assert project.consent_state() == "none" and window.signal_state == "not_installed", "nothing is added"
    project.fields = [Field("CT_CW_DEFAULT Default rule", "CT_CW_DEFAULT_VALUE never added by itself", origin="user")]
    parent = window.create_node("CW Shop", None, "CT_CW_PARENT_OBJECTIVE Run a small online shop.")
    parent.fields = [Field("CT_CW_PARENT Parent rule", "CT_CW_PARENT_VALUE", origin="user")]
    sibling = window.create_node("CW Sibling", parent, "CT_CW_SIBLING_OBJECTIVE Build the cart.")
    sibling.prompt_fields = [Field("CT_CW_SIBLING Sibling field", "CT_CW_SIBLING_VALUE", origin="user")]
    node = window.create_node("CW Addresses", parent, OBJECTIVE)
    node.fields = [Field("CT_CW_EARLIER Earlier rule", "CT_CW_EARLIER_VALUE", origin="user")]
    window.persist()
    open_terminal(window, node)
    ready(window, node)
    submit(window, node, "CT_CW_FIRST Reply with exactly: ready. No tools.")
    await_record(window, node, lambda o, r: first_text(r).startswith("CT_CW_FIRST") and r.lifecycle in FINISHED,
                 "The first turn did not finish", 240)
    wait(lambda: window.work_started(node), "The node has no turn of its own", 60)
    emit("cw-first-turn", fixture_keystrokes=True, typed=True)
    native_before = provider_turns(window, node.thread)
    select(window, node)
    window.select_tab("Prompt")
    window.intent.setPlainText(INTENT)
    assert node.intent == INTENT
    results: dict = {"node": node.id}

    # 1. Suggest fields twice, with real jobs ------------------------------------------------------------------
    first = None
    for attempt in range(1, ATTEMPTS + 1):
        outcome = job(window, node, window.start_suggest_fields, "Suggest fields")
        rows = [(s.name, s.value, s.basis) for s in node.suggestions]
        emit("cw-suggest", run=1, attempt=attempt, result=outcome.result, message=outcome.message, suggestions=rows)
        if outcome.result == "accepted" and node.suggestions:
            first = list(node.suggestions)
            break
    if first is None:
        emit("cw-suggest-replace", done=False, note="No usable first batch in three attempts; the unit tests cover "
                                                    "the replacement table.")
        add_own_field(window, node)
    else:
        area = window.suggestions_view
        row = area.rows[0]
        row.value.setText(row.value.text() + " (as I need it)")
        row.add_button.click()
        add_own_field(window, node)
        added = copy.deepcopy(node.prompt_fields)
        assert added[0].name == first[0].name and added[0].basis == "user", added
        pending = [(s.name, s.value) for s in node.suggestions]
        second = None
        for attempt in range(1, ATTEMPTS + 1):
            outcome = job(window, node, window.start_suggest_fields, "Suggest fields")
            emit("cw-suggest", run=2, attempt=attempt, result=outcome.result, message=outcome.message,
                 suggestions=[(s.name, s.value, s.basis) for s in node.suggestions])
            assert node.prompt_fields == added, "a run changed an added field"
            if outcome.result in ("accepted", "no_new"):
                second = outcome
                break
            assert [(s.name, s.value) for s in node.suggestions] == pending, "a failed run changed the suggestions"
        if second is None:
            emit("cw-suggest-replace", done=False, note="No valid second run in three attempts; pending unchanged.")
        else:
            kept = [s for s in node.suggestions if any(s is old for old in first)]
            assert kept == [], "an earlier suggestion survived a valid run"
            if second.result == "accepted":
                assert second.message.endswith("replaced the earlier ones. Fields you added are unchanged."), \
                    second.message
            else:
                assert node.suggestions == [], "a valid empty run clears the pending suggestions"
            results["replaced"] = second.result
            emit("cw-suggest-replace", done=True, result=second.result, added_unchanged=True,
                 pending_before=pending, pending_after=[(s.name, s.value) for s in node.suggestions])

    # A cancelled run changes nothing (from s15) ----------------------------------------------------------------
    before = state(project, node)
    window.start_suggest_fields()
    wait(lambda: window.composer_pending is not None, "The job to cancel did not start", 10)
    QtTest.QTest.qWait(1500)
    asked = time.monotonic()
    window.cancel_job()
    wait(lambda: window.job_cancel is None, "The cancelled job did not stop", 120)
    cancelled = window.last_outcome[node.id]
    assert cancelled.result == "cancelled" and state(project, node) == before, cancelled.result
    emit("cw-cancel", result=cancelled.result, seconds_to_stop=round(time.monotonic() - asked, 1), changed=False)

    # 2. Build prompt from the intent and the added fields --------------------------------------------------------
    built = None
    for attempt in range(1, ATTEMPTS + 1):
        outcome = job(window, node, window.start_build, "Build prompt")
        current = project.current(node)
        emit("cw-build", attempt=attempt, result=outcome.result, message=outcome.message,
             prompt=current.text if outcome.result == "accepted" else None)
        if outcome.result == "accepted":
            built = current
            break
    check_requests(node)
    emit("cw-build-request", only_allowed_inputs=True, work_already_started=True,
         fields=[f.name for f in node.prompt_fields], markers_absent=list(MARKERS))
    if built is not None:
        inputs = project.prompt_inputs(node, window.work_started(node))
        assert inputs.fields and built.text.endswith("\n\n" + "\n\n".join(attached(inputs))), \
            "the added fields do not follow the built prompt word for word"
        emit("cw-build-fields", attached=[name for name, _ in inputs.fields], word_for_word=True)
    if built is None:
        window.assemble_manually()
        emit("cw-build-fallback", note="No usable Build output in three attempts; Assemble without AI prepared it.")
    assert provider_turns(window, node.thread) == native_before, "a drafting job changed the native conversation"
    assert listed(window, private_profile=True) == [], "a drafting job left a session"
    emit("cw-jobs-isolated", native_turns_unchanged=True, private_sessions=0)

    # 3. Copy, send, observe ---------------------------------------------------------------------------------------
    window.refresh_prompt()
    receipt = window.prepared(node)
    assert receipt is not None, "nothing to copy"
    clipboard = QtWidgets.QApplication.clipboard()
    window.copy_prepared()
    copied = clipboard.text()
    assert copied == receipt.copied == receipt.text, "no guidance is added: discovery is not allowed"
    snapshot = copy.deepcopy(receipt.snapshot)
    assert (snapshot["intent"], snapshot["produced"]) == (INTENT, receipt.kind), snapshot
    assert snapshot["fields"] == [[f.name, f.value] for f in node.prompt_fields if f.enabled and f.value]
    assert window.receipt_status.text() == "Prepared, not seen in the conversation yet."
    submit(window, node, copied, paste=True)
    record = await_record(window, node, lambda o, r: first_text(r).rstrip() == copied.rstrip() and
                          r.lifecycle in FINISHED, "The prepared prompt did not finish", 300)
    observed(window, node, lambda: receipt.state == "Observed", "The snapshot was not observed", 90)
    window.refresh_prompt()
    ordinal = window.ledger.occurrence(node.session.key, record.anchor).ordinal
    assert window.receipt_status.text() == f"Seen in the conversation, turn {ordinal}.", window.receipt_status.text()
    assert receipt.snapshot == snapshot, "a snapshot's inputs changed"
    assert (node.intent, node.prompt_fields) == ("", []), "the draft was not cleared"
    assert (window.intent.toPlainText(), window.prompt_fields.read()) == ("", [])
    grab(window.prompt_scroll, "cw-prompt-observed")
    emit("cw-copy-send-observe", fixture_keystrokes=True, pasted=True, produced=receipt.kind,
         prepared_then_observed=True, turn=ordinal, draft_cleared=True, snapshot_unchanged=True)

    # Quit while a job is pending (from s15) ------------------------------------------------------------------------
    window.intent.setPlainText("CT_CW_QUIT Next: also check the street name.")
    window.suggest_fields_button.click()
    wait(lambda: window.composer_pending is not None, "The pending job did not start", 10)
    QtTest.QTest.qWait(1000)
    results.update({"receipt": receipt.version, "snapshot": snapshot, "state": state(project, node),
                    "pending_kind": window.composer_pending[1]})
    VERIFY.write_text(json.dumps(results, indent=1))
    emit("cw-quit-while-pending", kind=window.composer_pending[1], job_running=True)


# --smoke-cw-restart ----------------------------------------------------------------------------------------------
def cw_restart(window):
    saved = json.loads(VERIFY.read_text())
    project = window.project
    node = project.nodes[saved["node"]]
    assert window.composer_pending is None and window.job_cancel is None, "no job survives a restart"
    assert state(project, node) == saved["state"], "the draft, suggestions or snapshots changed"
    on_disk = load(STATE / "project.json")
    assert state(on_disk, on_disk.nodes[node.id]) == saved["state"]
    receipt = next(r for r in node.receipts if r.version == saved["receipt"])
    assert receipt.state == "Observed" and receipt.snapshot == saved["snapshot"]
    for _ in range(2):
        window.observe(node)
        wait(lambda: node.id not in window.inflight, "No reconciliation round", 60)
    assert receipt.snapshot == saved["snapshot"] and receipt.state == "Observed"
    select(window, node)
    window.select_tab("Prompt")
    QtTest.QTest.qWait(400)
    assert "was interrupted when ContextTree closed" in window.composer_status.text(), window.composer_status.text()
    assert window.intent.toPlainText() == node.intent == "CT_CW_QUIT Next: also check the street name."
    capture(int(window.winId()), "cw-after-restart")
    emit("cw-restart", intact=True, snapshot="observed", pending_job_resumed=False, interrupted_reported=True)
