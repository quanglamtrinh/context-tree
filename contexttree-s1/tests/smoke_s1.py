"""S1 native smoke (handoff Section 9.2) on the pinned runtime, in disposable state, on a private Xvfb display.

Fixture keystrokes and fixture confirmations stand in for a person; that is labelled in every event. Model
answers are not evaluated. Phases: --smoke-s1 (build), --smoke-s1-crash (partial failure), --smoke-s1-restart.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import threading
import time

from PyQt5 import QtTest, QtWidgets

from contexttree import codex
from contexttree.backlog import BacklogItem
from contexttree.identity import active_candidates
from contexttree.project import new_id, node_folder, timestamp
from contexttree.runtime import AppServer, CODEX, MODEL, SAVED_PROFILE, STATE, WORKSPACE, RuntimeFailure
from contexttree.ui import MISMATCH_TEXT
from smoke import capture, emit, ocr, open_node, ready, terminal, wait

MULTILINE = ("CT_S1_THREE Reply with exactly: three\nLine B: quotes ' \" `tick` $HOME %s \\n and a backslash \\ end\n"
             "\tTabbed: café – 日本語 ✓ <tag> & {braces} [x] 100%\nLast line")
ESSAY = "CT_S1_FIVE Write a detailed 400 word essay about the history of chess openings."
BUSY = "CT_S1_SIX List twelve fruits, one per line, with one sentence about each."
VERIFY = STATE / "s1-verification.json"
# Steps that only need a turn to have ended accept any provider end state: the local model can end a turn as
# failed (for example a malformed tool call rejected by the inference server), which ContextTree must record.
FINISHED = ("completed", "interrupted", "failed")


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def keys(*names: str) -> None:
    subprocess.run(["xdotool", "key", "--clearmodifiers", *names], check=True, timeout=5)


def typed(text: str) -> None:
    subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "3", "--", text], check=True, timeout=30)


def answer_confirmations_yes(window) -> None:
    def ask(title, text):
        emit("confirmation-answered", title=title, answer="yes", fixture=True)
        return True
    window.ask = ask


def entries(window, node):
    return window.ledger.timeline(node.session.key) if node.session else []


def find(window, node, test):
    return next(((occ, rec) for occ, rec in entries(window, node) if test(occ, rec)), None)


def await_record(window, node, test, reason, seconds=150):
    last = [0.0]

    def probe():
        if time.monotonic() - last[0] > 1.5:
            window.observe(node)
            last[0] = time.monotonic()
        found = find(window, node, test)
        return found[1] if found else None

    return wait(probe, reason, seconds)


def focused(window, node):
    pane, xid = ready(window, node)
    focus = subprocess.check_output(["xdotool", "getwindowfocus", "-f"], text=True, timeout=5).strip()
    assert focus == str(xid), f"Native terminal did not own keyboard focus: expected {xid}, got {focus}"
    return pane, xid


def submit(window, node, text: str, *, paste: bool = False) -> None:
    pane, xid = focused(window, node)
    if paste:
        QtWidgets.QApplication.clipboard().setText(text)
        pane.focus_native()
        keys("shift+Insert")
        QtTest.QTest.qWait(700)
    else:
        typed(text)
    QtTest.QTest.qWait(400)
    keys("Return")


def first_text(record) -> str:
    return record.user_messages[0].text if record.user_messages else ""


def turn(window, node, text: str, *, paste: bool = False, seconds: int = 150):
    submit(window, node, text, paste=paste)
    record = await_record(window, node, lambda o, r: first_text(r) == text.rstrip() and r.lifecycle == "completed",
                          f"No completed turn recorded for {node.title}: {text[:40]}", seconds)
    emit("s1-turn", node=node.title, ordinal=record.ordinal, kind=record.kind, lifecycle=record.lifecycle,
         text_sha=sha(first_text(record)), fixture_keystrokes=True, pasted=paste)
    return record


def select(window, node) -> None:
    window.select_node(node.id)
    window.center.setCurrentWidget(window.node_panel)
    QtTest.QTest.qWait(200)


def close_terminal(window, node) -> None:
    select(window, node)
    window.close_active()
    wait(lambda: not window.live(node.id), f"Terminal of {node.title} did not close", 15)


def fork_from_card(window, node, record, title: str, description: str = ""):
    select(window, node)
    window.select_tab("Timeline")
    card = wait(lambda: window.timeline.card(record.id), f"No card for turn {record.ordinal}", 20)
    assert card.fork_button is not None and card.fork_button.isEnabled(), "Fork is not offered on this turn"
    card.fork_button.click()
    card.form_title.setText(title)
    card.form_description.setPlainText(description)
    card.form_submit.click()


def save_from_card(window, node, record, title: str, description: str = ""):
    select(window, node)
    window.select_tab("Timeline")
    card = wait(lambda: window.timeline.card(record.id), f"No card for turn {record.ordinal}", 20)
    assert card.save_button is not None and card.save_button.isEnabled(), "Save is not offered on this turn"
    card.save_button.click()
    card.form_title.setText(title)
    card.form_description.setPlainText(description)
    card.form_submit.click()
    return wait(lambda: next((i for i in window.project.backlog if i.title == title), None), "Item not saved", 10)


def quick_capture_now(window, node, title: str):
    """Quick Capture through the node-level control (fixture input standing in for a person)."""
    select(window, node)
    assert window.capture_box.isEnabled(), "Quick capture is not offered on this node"
    window.capture_title.setText(title)
    window.capture_button.click()
    return wait(lambda: next((i for i in window.project.backlog if i.title == title), None), "Nothing captured", 10)


def checkpoint_from_card(window, node, record, title: str):
    select(window, node)
    window.select_tab("Timeline")
    card = wait(lambda: (c := window.timeline.card(record.id)) is not None and c.checkpoint_button is not None
                and c.checkpoint_button.isEnabled() and c, f"No checkpoint action on turn {record.ordinal}", 20)
    card.checkpoint_button.click()
    assert not card.form_description.isVisibleTo(card), "a checkpoint marker takes a title only"
    card.form_title.setText(title)
    card.form_submit.click()
    return wait(lambda: next((c for c in node.checkpoints if c.title == title), None), "No checkpoint stored", 10)


def provider_turns(window, session: str) -> list[tuple[str, tuple[str, ...]]]:
    """Turn and item anchors from a separate complete provider read."""
    with AppServer(window.runtime) as reader:
        rows, cursor = [], None
        while True:
            params = {"threadId": session, "itemsView": "full", "sortDirection": "asc", "limit": 10}
            if cursor:
                params["cursor"] = cursor
            response = reader.call("thread/turns/list", params)
            rows += response["data"]
            cursor = response.get("nextCursor")
            if not cursor:
                return [(t["id"], tuple(i["id"] for i in t["items"])) for t in rows]


def in_background(work, reason: str, seconds: int):
    """Run a long harness step off the GUI thread so the application keeps processing events."""
    box = {}

    def run():
        try:
            box["value"] = work()
        except BaseException as error:
            box["error"] = error

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    wait(lambda: not thread.is_alive(), reason, seconds)
    if "error" in box:
        raise box["error"]
    return box.get("value")


def drive_turns(window, cwd: str, prompts: list[str], *, archive: bool = False) -> tuple[str, list[str]]:
    """Create a synthetic test session through the App Server (restricted: no shell tool, never escalate)."""
    turns = []
    with AppServer(window.runtime, restricted=True) as server:
        thread = server.call("thread/start", {"cwd": cwd, "sandbox": "read-only", "approvalPolicy": "never"})[
            "thread"]["id"]
        for prompt in prompts:
            reply = server.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}]})
            turn_id = reply["turn"]["id"]
            deadline = time.monotonic() + 120
            while True:
                message = server.events.popleft() if server.events else server.receive(deadline)
                params = message.get("params", {})
                if message.get("method") == "turn/completed" and params.get("turn", {}).get("id") == turn_id:
                    break
            turns.append(turn_id)
        if archive:
            server.call("thread/archive", {"threadId": thread})
        else:
            server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
    return thread, turns


def snapshot(window) -> dict:
    """The state that must survive a full restart unchanged."""
    project, ledger = window.project, window.ledger
    nodes = {n.id: [n.title, n.parent, n.thread, n.session.cwd if n.session else None, n.origin.kind]
             for n in project.nodes.values()}
    final = ("completed", "interrupted", "failed", "did_not_finish")
    records = {r.id: [r.session, r.anchor, r.kind, r.lifecycle if r.lifecycle in final else "open-or-unknown",
                      [sha(m.text) for m in r.user_messages], sha(r.agent_result.text) if r.agent_result else None]
               for r in ledger.records.values()}
    markers = sorted([key, anchor, kind, text, target] for key in ledger.sessions
                     for anchor, rows in window.markers_for(key).items() for kind, text, target in rows)
    backlog = {i.id: [i.title, i.state, i.boundary["anchor"], i.boundary.get("ordinal"), i.node]
               for i in project.backlog}
    return {"nodes": nodes, "records": records, "markers": markers, "backlog": backlog}


def compare(before: dict, after: dict, *, changed=()) -> None:
    """Every node, binding, record, marker and saved task is the same, except ids listed in ``changed``."""
    after = json.loads(json.dumps(after))
    keep = lambda mapping: {k: v for k, v in mapping.items() if k not in changed}
    assert keep(before["nodes"]) == keep(after["nodes"]), "nodes or bindings changed across the restart"
    assert before["records"] == {k: v for k, v in after["records"].items() if k in before["records"]}, \
        "Turn Records changed across the restart"
    rows = lambda markers: [m for m in markers if m[4] not in changed]
    assert rows(before["markers"]) == rows(after["markers"]), "markers changed across the restart"
    assert keep(before["backlog"]) == keep(after["backlog"]), "saved tasks changed across the restart"


def focus_pane(window, node):
    pane = window.terminals[node.id]
    select(window, node)
    pane.focus_native()
    QtTest.QTest.qWait(300)
    return pane


def record_fork_conditions(observed: dict):
    """Harness instrumentation: note the source's last turn state when the provider fork is called."""
    real = codex.fork_at

    def fork_at(server, source, anchor, cwd):
        history = codex.read_history(server, source)
        observed["boundary_state"] = next((t.state for t in history.turns if t.anchor == anchor), None)
        observed["last_turn_state"] = history.turns[-1].state if history.turns else None
        try:
            forked = real(server, source, anchor, cwd)
        except Exception as error:
            observed["result"] = "refused: " + codex.explain(error)[0]
            raise
        observed["result"] = "forked"
        return forked

    codex.fork_at = fork_at
    return lambda: setattr(codex, "fork_at", real)


def s1_root(window) -> dict:
    project = window.project
    root = window.create_node("Root", None)
    open_node(window, root)
    one = turn(window, root, "CT_S1_ONE Reply with exactly: one. No tools.")
    window.select_tab("Timeline")
    wait(lambda: len(window.timeline.cards) == 1, "One question and answer did not give exactly one card", 20)
    emit("single-question-one-card", node="Root", cards=len(window.timeline.cards), intelligence=project.intelligence,
         jobs=len(project.jobs), other_user_actions=0)
    two = turn(window, root, "CT_S1_TWO Reply with exactly: two. No tools.")

    counts = (len(project.operations), len(project.nodes))
    item2 = save_from_card(window, root, two, "Revisit turn two", "Check whether two is still the answer.")
    assert (item2.state, item2.boundary["ordinal"], item2.boundary["precision"]) == ("saved", 2, "exact")
    assert (len(project.operations), len(project.nodes)) == counts, "Save created more than a saved task"
    crash_item = save_from_card(window, root, one, "Crash test task", "Used by the partial-failure phase.")
    emit("saved-for-later", item=item2.id, ordinal=2, operations=0, nodes_created=0, inference=False)

    three = turn(window, root, MULTILINE, paste=True)
    assert first_text(three) == MULTILINE, "Multi-line text was not recorded as sent"
    submit(window, root, "!ls -a")
    four = await_record(window, root, lambda o, r: r.kind == "user_command" and r.lifecycle == "completed",
                        "No user command turn was recorded")
    command = four.commands[0]
    assert (command.short, command.origin, command.exit_code, four.user_messages) == ("ls -a", "user", 0, [])
    emit("user-command-turn", ordinal=four.ordinal, short=command.short, exit_code=command.exit_code,
         origin=command.origin)

    submit(window, root, ESSAY)
    five = await_record(window, root, lambda o, r: first_text(r) == ESSAY and r.lifecycle == "open",
                        "A running turn was not shown as working", 90)
    window.refresh_timeline()
    labels = [w.text() for w in window.timeline.card(five.id).findChildren(QtWidgets.QLabel)]
    assert "Working…" in labels, labels
    capture(int(window.winId()), "s1-working")
    counts = (len(project.operations), len(project.nodes), len(project.jobs))
    assert five.lifecycle == "open", "the agent must still be working at the capture"
    quick = quick_capture_now(window, root, "CT_S1 Quick idea while the agent works")
    assert (quick.origin, quick.boundary["precision"], quick.boundary["anchor"], quick.state) == (
        "node_level", "approximate", three.anchor, "saved"), "Quick Capture is not at the last finished turn"
    assert (len(project.operations), len(project.nodes), len(project.jobs)) == counts
    assert five.lifecycle == "open", "the turn ended during the capture; the capture was not shown while working"
    assert any(m[2] == quick.id and "(approximate)" in m[1] for m in window.markers_for(root.session.key)[three.anchor])
    emit("quick-capture-while-working", ordinal=quick.boundary["ordinal"], last_finished_turn=True,
         precision="approximate", origin="node_level", agent_working=True, inference=False, nodes_created=0,
         operations=0, fixture_input=True)
    focus_pane(window, root)
    keys("Escape")
    await_record(window, root, lambda o, r: r.id == five.id and r.lifecycle == "interrupted",
                 "Esc did not lead to a recorded interrupted turn", 90)
    emit("running-then-interrupted", ordinal=five.ordinal, working_seen=True, lifecycle=five.lifecycle,
         agent_result=five.agent_result is not None, fixture_keystrokes=True)

    observed = {}
    restore = record_fork_conditions(observed)
    try:
        submit(window, root, BUSY)
        six = await_record(window, root, lambda o, r: first_text(r) == BUSY and r.lifecycle == "open",
                           "The busy turn was not observed running", 90)
        busy = window.start_fork(root, one, "Busy fork", "Forked while a later turn was running.")
        assert busy is not None, "Fork was not offered on a closed turn while a later turn ran"
        wait(lambda: busy.state != "pending", "Fork while busy did not finish", 120)
    finally:
        restore()
    emit("wp6-check1-fork-while-busy", outcome=busy.state, reason=busy.reason, detail=busy.detail,
         later_turn_state_at_call=observed.get("last_turn_state"), boundary_state=observed.get("boundary_state"),
         provider=observed.get("result"))
    await_record(window, root, lambda o, r: r.id == six.id and r.lifecycle in FINISHED,
                 "The busy turn did not finish", 180)
    emit("unselected-live-node-reconciled", node="Root", completed_while_selected=window.active().title,
         lifecycle=six.lifecycle)
    if busy.state == "completed":
        child = project.nodes[busy.child]
        wait(lambda: (h := window.ledger.history(child.session.key)) is not None and h.lineage is not None
             and h.lineage.inherited == 1, "Busy fork inheritance not established", 60)
        wait(lambda: window.live(child.id), "Busy fork terminal did not open", 30)
        close_terminal(window, child)

    root_before = provider_turns(window, root.thread)
    ledger_before = [(o.anchor, r.id) for o, r in entries(window, root)]
    fork_from_card(window, root, three, "Alternative", "Explore the three-line message separately.")
    alt = wait(lambda: next((n for n in project.nodes.values() if n.title == "Alternative" and n.thread), None),
               f"Fork child was not created: {[o.detail for o in project.operations]}", 90)
    assert (alt.parent, alt.origin.kind) == (root.id, "fork") and alt.thread != root.thread
    wait(lambda: window.active() is alt and window.live(alt.id), "Fork child terminal did not open", 30)
    wait(lambda: (h := window.ledger.history(alt.session.key)) is not None and h.lineage is not None
         and h.lineage.inherited == 3, "Child inheritance was not established", 60)
    model = window.timeline_model(alt)
    inherited = [r for r in model.rows if r.inherited]
    assert len(inherited) == 3 and model.inherited_label.endswith("turns 1–3"), model.inherited_label
    assert all(r.record.session == root.session.key for r in inherited)
    assert window.strip.isVisible(), "The ready-to-send strip is not shown"
    receipt = window.ready_receipt(alt)
    assert receipt and "Work only on this task here." in receipt.text
    capture(int(window.winId()), "s1-fork-child-ready")
    pane, _ = focused(window, alt)
    QtWidgets.QApplication.clipboard().setText("unchanged")
    window.strip_copy.click()
    assert QtWidgets.QApplication.clipboard().text() == receipt.text
    pane.focus_native()
    keys("shift+Insert")
    QtTest.QTest.qWait(800)
    keys("Return")
    wait(lambda: receipt.state == "Observed", "The prepared instruction was not observed", 180)
    assert receipt.session == alt.thread
    own = await_record(window, alt, lambda o, r: not o.inherited and r.lifecycle in FINISHED,
                       "The child's own turn was not recorded", 60)
    wait(lambda: not window.strip.isVisible(), "The strip stayed after the instruction was observed", 15)
    model = window.timeline_model(alt)
    assert [r.inherited for r in model.rows] == [True, True, True, False]
    assert provider_turns(window, root.thread) == root_before, "The parent conversation changed"
    assert [(o.anchor, r.id) for o, r in entries(window, root)] == ledger_before
    assert any(m[2] == alt.id for m in window.markers_for(root.session.key).get(three.anchor, []))
    window.select_tab("Timeline")
    capture(int(window.winId()), "s1-fork-child-observed")
    emit("fork-at-turn-3", child=alt.thread, inherited=3, own=1, own_lifecycle=own.lifecycle, receipt="Observed",
         parent_unchanged=True, marker=True, fixture_keystrokes=True)
    close_terminal(window, alt)
    return {"root": root, "one": one, "two": two, "three": three, "four": four, "five": five, "six": six,
            "item2": item2, "crash_item": crash_item, "alt": alt}


def unbound_session_in_folder(window, node, prompt: str) -> str:
    """Stand-in for `/new` plus a first prompt inside the node's terminal.

    On this runtime `/new` in a Git workspace opens a native "Where should the new conversation run?" dialog,
    which the harness does not answer. Instead a second, unbound test session appears in the node's folder
    while the node's terminal is live: the condition ContextTree observes after a real `/new`.
    """
    thread, _ = in_background(lambda: drive_turns(window, node.cwd, [prompt]),
                              "The stand-in session was not created", 300)
    emit("harness-unbound-session-in-folder", node=node.title, session=thread, stands_in_for="/new + first prompt",
         fixture=True)
    return thread


def s1_second_and_mismatch(window, root) -> dict:
    project = window.project
    select(window, root)
    submit(window, root, "CT_S1_SEVEN Count from one to twenty in words.")
    seven = await_record(window, root, lambda o, r: first_text(r).startswith("CT_S1_SEVEN"),
                         "Root's turn was not recorded", 90)
    second = window.create_node("Second", None)
    open_node(window, second)
    assert window.live(root.id), "Root's terminal should stay live while Second is used"
    turn(window, second, "CT_S1_SECOND Reply with exactly: second. No tools.")
    wait(lambda: seven.lifecycle in FINISHED, "Root's turn did not finish while it was unselected", 180)
    emit("unselected-live-node-reconciled", node="Root", selected="Second", lifecycle=seven.lifecycle)
    for node in (root, second):
        window.observe(node)
    wait(lambda: all(window.ledger.history(n.session.key).read_state == "complete" and n.id not in window.inflight
                     for n in (root, second)), "Both timelines were not completely read", 60)
    window.select_tab("Timeline")
    wait(lambda: len(window.timeline.cards) == 1, "Second should show exactly one card", 20)
    emit("two-nodes-complete", root_turns=len(entries(window, root)), second_turns=len(entries(window, second)))

    second.intent = "CT_S1_PREPARED Prepared text that must not be copied during a mismatch."
    window.paint()
    window.assemble_manually()
    before = [(o.anchor, r.id, r.revision) for o, r in entries(window, second)]
    bound = second.thread
    unbound_session_in_folder(window, second, "CT_S1_NEW_ONE Reply with exactly: new one. No tools.")
    wait(lambda: window.identity_state(second) == "mismatch", "No possible-mismatch notice after /new", 120)
    assert window.identity.isVisible() and window.identity_text.text() == MISMATCH_TEXT
    assert second.thread == bound, "the node was rebound"
    assert not window.copy_prompt_button.isEnabled() and not window.mark_sent_button.isEnabled()
    first = active_candidates(second)[0]
    wait(lambda: first.turns and not first.open_turn, "The new conversation's turn did not finish", 150)
    capture(int(window.winId()), "s1-mismatch")
    assert [(o.anchor, r.id, r.revision) for o, r in entries(window, second)] == before
    emit("possible-mismatch", candidates=len(active_candidates(second)), rebound=False, copy_paused=True,
         records_unchanged=True, terminal_live=window.live(second.id))
    window.reopen_original()
    wait(lambda: window.live(second.id) and window.identity_state(second) in (None, "kept"),
         "Reopen did not restore the bound conversation", 60)
    assert second.thread == bound and first.state == "kept"
    emit("mismatch-reopen", bound=second.thread == bound, candidate_state=first.state)

    unbound_session_in_folder(window, second, "CT_S1_NEW_TWO Reply with exactly: new two. No tools.")
    wait(lambda: window.identity_state(second) == "mismatch", "No notice after the second /new", 120)
    fresh = next(c for c in active_candidates(second) if c.state == "new")
    wait(lambda: fresh.turns and not fresh.open_turn, "The second new conversation did not finish", 150)
    for index in range(window.candidate_list.count()):
        if window.candidate_list.item(index).data(0x0100) == fresh.session:
            window.candidate_list.setCurrentRow(index)
    window.adopt_selected()
    adopted = wait(lambda: project.node_for_session(fresh.session), "The candidate was not adopted", 30)
    assert adopted.origin.kind == "adopted" and adopted.parent == second.parent and adopted.cwd == second.cwd
    wait(lambda: window.active() is adopted and window.live(adopted.id), "The adopted node did not open", 60)
    assert second.thread == bound and [(o.anchor, r.id, r.revision) for o, r in entries(window, second)] == before
    assert any(c.session == first.session and c.state == "kept" for c in second.candidates)
    capture(int(window.winId()), "s1-adopted")
    emit("mismatch-adopt", adopted=adopted.thread, placement="sibling", original_bound=True, kept_candidates=1)
    close_terminal(window, adopted)
    return {"second": second, "adopted": adopted}


def s1_kill(window) -> dict:
    kill = window.create_node("Kill test", None)
    open_node(window, kill)
    turn(window, kill, "CT_S1_KILL_ONE Reply with exactly: ready. No tools.")
    submit(window, kill, "CT_S1_KILL_TWO Write a long story about a lighthouse keeper.")
    running = await_record(window, kill, lambda o, r: first_text(r).startswith("CT_S1_KILL_TWO")
                           and r.lifecycle == "open", "The turn was not observed running", 90)
    pane = window.terminals[kill.id]
    os.kill(pane.process.pid, signal.SIGKILL)
    wait(lambda: not pane.running(), "The owned terminal did not end", 15)
    QtTest.QTest.qWait(1500)
    window.observe(kill)
    wait(lambda: kill.id not in window.inflight and running.lifecycle != "open", "No read after the kill", 60)
    assert running.lifecycle not in ("completed", "interrupted"), running.lifecycle
    emit("owner-killed-mid-turn", lifecycle=running.lifecycle, provider_status=running.native.get("status"),
         completed=running.completed)
    window.close_active()
    return {"kill": kill, "killed": running}


def s1_long(window) -> dict:
    node = window.create_node("Long session", None)
    window.runtime.prepare(node.id)
    prompts = [f"CT_S1_LONG {i}: reply with exactly the number {i}." for i in range(1, 43)]
    thread, turns = in_background(lambda: drive_turns(window, node_folder(node.id), prompts),
                                  "The 42-turn test session was not created", 900)
    reads = []
    for _ in range(2):
        def read():
            calls = []
            with AppServer(window.runtime) as server:
                real = server.call
                server.call = lambda method, params, timeout=12: (calls.append(method), real(method, params, timeout))[1]
                return codex.read_history(server, thread, page=10), calls
        history, calls = in_background(read, "A complete paged read failed", 120)
        assert history.complete and len(history.turns) == 42, (history.complete, len(history.turns))
        reads.append((history, calls))
    texts = [[(t.anchor, [m[1] for m in t.user_messages], t.agent_result[1] if t.agent_result else None)
              for t in history.turns] for history, _ in reads]
    assert texts[0] == texts[1], "two complete reads differ"
    assert all(t[1] == [p] for t, p in zip(texts[0], prompts)), "user text differs from what was sent"
    agents = sum(1 for t in texts[0] if t[2])
    select(window, node)
    window.refresh_active()
    wait(lambda: node.thread == thread, "The long session was not bound by discovery", 60)
    wait(lambda: window.ledger.history(node.session.key) and window.ledger.history(node.session.key).read_state
         == "complete" and len(entries(window, node)) == 42, "The ledger did not read all 42 turns", 120)
    window.select_tab("Timeline")
    wait(lambda: len(window.timeline.cards) == 42, "The Timeline does not show all turns", 30)
    emit("content-across-pages", turns=42, page_size=10, history_calls=[c.count("thread/turns/list") for _, c in reads],
         identical=True, agent_texts=agents, digest=sha(json.dumps(texts[0])), timeline_cards=42)
    if window.live(node.id):
        window.close_active()
    return {"long": node}


def s1_refusals(window, root) -> dict:
    project = window.project
    missing = window.create_node("Missing source test", None)
    project.bind(missing, new_id())
    archived = window.create_node("Archived source test", None)
    window.runtime.prepare(archived.id)
    thread, turns = in_background(lambda: drive_turns(window, node_folder(archived.id),
                                                      ["CT_S1_ARCHIVED Reply with exactly: archived."], archive=True),
                                  "The archived test session was not created", 300)
    project.bind(archived, thread)
    emit("harness-archived-unbound-session", session=thread, bound_after_archive=True, fixture=True)
    items = []
    for node, title, anchor in ((missing, "Start from a missing source", new_id()),
                                (root, "Start at an unknown turn", new_id()),
                                (archived, "Start from an archived source", turns[0])):
        item = BacklogItem(new_id(), title, "", "from_turn", node.id, node.session.key,
                           {"session": node.session.key, "anchor": anchor, "ordinal": 1, "precision": "exact"},
                           None, [], timestamp())
        project.backlog.append(item)
        items.append(item)
    window.persist()
    nodes_before = set(project.nodes)
    window.show_backlog()
    for item in items:
        window.backlog_start(item.id)
        wait(lambda: item.state == "saved" and item.refusal, f"No explicit refusal for {item.title}", 90)
    codes = [i.refusal["code"] for i in items]
    assert codes == ["source_missing", "boundary_not_found", "source_archived"], codes
    assert set(project.nodes) == nodes_before, "a refused Start created something"
    window.refresh_backlog(items[2].id)
    views = window.backlog_page.views
    assert all(views[i.id].can_fresh and "Nothing was substituted" in (views[i.id].notice or "") for i in items)
    capture(int(window.winId()), "s1-backlog-refusals")
    window.backlog_fresh(items[0].id)
    fresh = wait(lambda: project.nodes.get(items[0].node), "Start fresh did not create a child", 20)
    assert fresh.origin.kind == "fresh_child" and fresh.session is None
    assert "No earlier conversation history is available" in fresh.intent and "is not available" in fresh.intent
    emit("start-refusals", codes=codes, substituted=False, fresh_child=fresh.kind)
    return {"missing": missing, "archived": archived}


def s1(window):
    project = window.project
    assert not project.nodes, "Test requires a fresh dedicated state"
    assert not project.intelligence and not project.additional_usage, "optional intelligence must stay off"
    answer_confirmations_yes(window)
    parts = s1_root(window)
    parts.update(s1_second_and_mismatch(window, parts["root"]))
    parts.update(s1_kill(window))
    parts.update(s1_long(window))
    parts.update(s1_refusals(window, parts["root"]))
    root = parts["root"]
    jobs = len(project.jobs)
    marker = checkpoint_from_card(window, root, parts["three"], "CT_S1 Checkpoint after the multi-line turn")
    assert (marker.summary, marker.findings, marker.review, marker.origin, marker.source.turn) == (
        "", "", "Draft", "Timeline marker", parts["three"].anchor) and len(project.jobs) == jobs
    QtTest.QTest.qWait(300)
    group = window.timeline.outline.topLevelItem(0)
    assert group.text(0) == "Checkpoint · CT_S1 Checkpoint after the multi-line turn · turns 1–3", group.text(0)
    assert not group.isExpanded() and group.child(0).text(0).startswith("#1"), "turns 1–3 are not collapsed"
    after = window.timeline.outline.topLevelItem(1)
    assert after.isExpanded() and after.child(0).text(0).startswith("#4"), "turns after it do not show normally"
    emit("checkpoint-marker", ordinal=3, brief=False, inference=False, outline_group=group.text(0), collapsed=True,
         later_turns_shown=True, fixture_input=True)
    select(window, root)
    window.select_tab("Timeline")
    capture(int(window.winId()), "s1-root-cards")
    window.timeline.select(parts["four"].id)
    window.timeline.set_mode("outline")
    QtTest.QTest.qWait(500)
    capture(int(window.winId()), "s1-root-outline")
    window.timeline.set_mode("cards")
    window.show_turn_details(root.id, parts["four"].id)
    window.fetch_turn_details(root.id, parts["four"].id)
    wait(lambda: "output (fetched from the provider, not stored)" in window.timeline.details_text.toPlainText(),
         "Command output was not fetched on demand", 30)
    capture(int(window.winId()), "s1-turn-details")
    kinds = [r.kind for _, r in entries(window, root)]
    lifecycles = [r.lifecycle for _, r in entries(window, root)]
    emit("root-timeline", kinds=kinds, lifecycles=lifecycles)
    assert kinds[:6] == ["conversation", "conversation", "conversation", "user_command", "conversation", "conversation"]
    assert lifecycles[:5] == ["completed", "completed", "completed", "completed", "interrupted"] and \
        lifecycles[5] in FINISHED, lifecycles
    assert not project.jobs, "no inference job may run in S1"
    VERIFY.write_text(json.dumps({"snapshot": snapshot(window), "root": root.id, "item2": parts["item2"].id,
                                  "crash_item": parts["crash_item"].id, "two": parts["two"].anchor}, indent=1))
    emit("s1-built", nodes=len(project.nodes), records=len(window.ledger.records), backlog=len(project.backlog))


def s1_crash(window):
    """Partial failure: the provider creates the fork, then the application stops before saving the child."""
    saved = json.loads(VERIFY.read_text())
    compare(saved["snapshot"], snapshot(window))
    emit("restart-state-identical", phase="crash", nodes=len(saved["snapshot"]["nodes"]),
         records=len(saved["snapshot"]["records"]), backlog=len(saved["snapshot"]["backlog"]))
    item = window.project.item(saved["crash_item"])
    assert item.state == "saved"

    def stop(operation, fork):
        (STATE / "s1-crash.json").write_text(json.dumps({"operation": operation.id, "fork": fork,
                                                          "cwd": operation.cwd, "item": item.id}))
        emit("crash-injected", operation=operation.id, after="provider fork returned", fixture=True)
        os._exit(70)

    window.after_fork_hook = stop
    window.show_backlog(item.id)
    window.backlog_start(item.id)
    wait(lambda: False, "The application did not stop after the provider fork", 120)


def s1_restart(window):
    saved = json.loads(VERIFY.read_text())
    crash = json.loads((STATE / "s1-crash.json").read_text())
    project = window.project
    op = project.operation(crash["operation"])
    assert op is not None, "the pending operation was not persisted before the provider call"
    wait(lambda: op.state != "pending", "The pending operation was not reconciled", 120)
    assert (op.state, op.session) == ("completed", crash["fork"]), (op.state, op.session, op.detail)
    child = project.nodes[op.child]
    item = project.item(crash["item"])
    assert (item.state, item.node, child.thread) == ("started", child.id, crash["fork"])
    with AppServer(window.runtime) as reader:
        found = []
        for archived in (False, True):
            found += reader.call("thread/list", {"cwd": op.cwd, "archived": archived, "limit": 10,
                                                 "sourceKinds": codex.SOURCE_KINDS})["data"]
    assert [row["id"] for row in found] == [crash["fork"]], "a second session was created"
    operations = len(project.operations)
    window.backlog_start(item.id)
    assert window.active() is child and len(project.operations) == operations, "Start did not open the same node"
    emit("partial-failure-reconciled", outcome=op.state, sessions_in_folder=len(found), second_start_opened=True)

    compare(saved["snapshot"], snapshot(window), changed={item.id, child.id})
    emit("restart-state-identical", phase="restart", changed=["crash test task started", "its child node"])

    later = project.item(saved["item2"])
    assert later.state == "saved"
    window.show_backlog(later.id)
    window.backlog_start(later.id)
    started = wait(lambda: project.operation(later.operation) if later.state == "started" else None,
                   f"Start did not complete: {later.refusal}", 120)
    node = project.nodes[later.node]
    wait(lambda: (h := window.ledger.history(node.session.key)) is not None and h.lineage is not None
         and h.lineage.inherited == 2, "The started child does not hold exactly two inherited turns", 60)
    model = window.timeline_model(node)
    assert [r.inherited for r in model.rows] == [True, True] and model.inherited_label.endswith("turns 1–2")
    assert [r.record.anchor for r in model.rows][-1] == saved["two"]
    receipt = window.ready_receipt(node)
    assert receipt and "saved for later on" in receipt.text and "Workspace files may have changed" in receipt.text
    assert window.strip.isVisible()
    capture(int(window.winId()), "s1-started-saved-task")
    window.show_backlog(later.id)
    operations = len(project.operations)
    window.backlog_start(later.id)
    assert window.active() is node and len(project.operations) == operations
    emit("start-after-restart", inherited=2, second_start_opened_same_node=True, operation=started.state)
    window.show_backlog(later.id)
    capture(int(window.winId()), "s1-backlog-after-restart")


WP6_PROMPTS = ("Run the shell command `ls -a` in the current folder with your exec_command tool and say how many "
               "entries it printed.", "Use exec_command to run: ls -a",
               'Call the exec_command tool with cmd set to "ls -a". Do not answer before running it.')
WRITE_PROBE = "ct-sandbox-write-probe"


def in_node_namespace(window, cwd: str, program: list[str]) -> subprocess.CompletedProcess:
    """Run a program in the nested namespace a native terminal gets, with the same mounts (no model)."""
    command = window.runtime.sandboxed(cwd, [], native=True, resources=True)
    start = command.index(CODEX, command.index("--chdir"))
    return subprocess.run(command[:start] + program, capture_output=True, text=True, timeout=60)


def wp6(window):
    """The five sandbox results of S1.5 (handoff Section 2.9) inside the namespace that run.sh creates.

    Results 1-3 concern the mechanism and use no model. Results 4-5 need the local model to issue a valid command;
    it gets up to ten prompts in an App Server test session (read-only sandbox, on-request approvals). Nothing is
    ever answered: a request is refused by the observer and its turn interrupted.
    """
    node = window.create_node("Sandbox check", None)
    window.runtime.prepare(node.id)
    cwd = node_folder(node.id)
    sandbox = [CODEX, "sandbox", "--"]
    results = {}
    started = in_node_namespace(window, cwd, [*sandbox, "true"])
    results["1_launcher_starts"] = {"exit_code": started.returncode, "stderr": started.stderr[-300:],
                                    "bubblewrap_unavailable": "bubblewrap is unavailable" in started.stderr}
    listed = in_node_namespace(window, cwd, [*sandbox, "ls", "-a"])
    results["2_read_only_command"] = {"exit_code": listed.returncode, "stdout": listed.stdout.split(),
                                      "stderr": listed.stderr[-300:]}
    target = WORKSPACE / ".sessions" / node.id / WRITE_PROBE
    control = in_node_namespace(window, cwd, ["/usr/bin/sh", "-c", f"echo x > {WRITE_PROBE}.control && "
                                              f"rm {WRITE_PROBE}.control && echo writable"])
    denied = in_node_namespace(window, cwd, [*sandbox, "/usr/bin/sh", "-c", f"echo x > {WRITE_PROBE}"])
    results["3_write_denied"] = {"exit_code": denied.returncode, "stderr": denied.stderr[-300:],
                                 "file_created": target.exists(),
                                 "mount_writable_without_sandbox": control.stdout.strip() == "writable"}
    emit("wp6-mechanism", **results)
    assert results["1_launcher_starts"]["exit_code"] == 0, results["1_launcher_starts"]
    assert results["2_read_only_command"]["exit_code"] == 0 and "." in results["2_read_only_command"]["stdout"]
    assert results["3_write_denied"]["exit_code"] != 0 and not results["3_write_denied"]["file_created"]
    assert results["3_write_denied"]["mount_writable_without_sandbox"], "the denial must come from the policy"

    attempts, thread = [], None

    def run():
        nonlocal thread
        with AppServer(window.runtime) as server:
            thread = server.call("thread/start", {"cwd": cwd, "sandbox": "read-only", "approvalPolicy": "on-request"})[
                "thread"]["id"]
            for number in range(1, 11):
                prompt = WP6_PROMPTS[(number - 1) % 3]
                turn_id = server.call("turn/start", {"threadId": thread, "input": [{"type": "text", "text": prompt}]})[
                    "turn"]["id"]
                live, request, deadline = [], False, time.monotonic() + 150
                while True:
                    try:
                        message = server.events.popleft() if server.events else server.receive(deadline)
                    except RuntimeFailure:
                        request = True
                        server.call("turn/interrupt", {"threadId": thread, "turnId": turn_id}, timeout=10)
                        continue
                    except TimeoutError:
                        server.call("turn/interrupt", {"threadId": thread, "turnId": turn_id}, timeout=10)
                        break
                    params = message.get("params", {})
                    item = params.get("item") or {}
                    if message.get("method") == "item/completed" and item.get("type") == "commandExecution" \
                            and params.get("turnId") == turn_id:
                        live.append({"command": item.get("command"), "source": item.get("source"),
                                     "status": item.get("status"), "exit_code": item.get("exitCode")})
                    if message.get("method") == "turn/completed" and params.get("turn", {}).get("id") == turn_id:
                        break
                attempts.append({"attempt": number, "turn": turn_id, "approval_requested_unanswered": request,
                                 "commands": live})
                emit("wp6-attempt", **attempts[-1])
                if any(c["status"] == "completed" and c["exit_code"] == 0 for c in live):
                    break
            server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)

    in_background(run, "The model command attempts did not finish", 1700)
    succeeded = next((a for a in attempts if any(c["status"] == "completed" and c["exit_code"] == 0
                                                 for c in a["commands"])), None)
    results["4_model_command"] = {"verified": succeeded is not None, "prompts": len(attempts),
                                  "attempt": succeeded["attempt"] if succeeded else None,
                                  "reason": None if succeeded else "not verified because of the model: no prompt "
                                                                   "led to a successful command"}
    result5 = {"verified": False}
    if succeeded:
        project = window.project
        project.bind(node, thread, cwd)
        window.persist()
        select(window, node)
        record = await_record(window, node, lambda o, r: r.anchor == succeeded["turn"],
                              "The turn with the command was not recorded", 60)
        recorded = [c for c in record.commands if c.state == "completed" and c.exit_code == 0]
        window.select_tab("Timeline")
        window.show_turn_details(node.id, record.id)
        shown = window.timeline.details_text.toPlainText()
        window.fetch_turn_details(node.id, record.id)
        wait(lambda: any(mark in window.timeline.details_text.toPlainText()
                         for mark in ("output (fetched from the provider", "output: none recorded")),
             "The command output was not fetched", 30)
        fetched = window.timeline.details_text.toPlainText()
        (STATE / "wp6-turn-details.txt").write_text(fetched, encoding="utf-8")
        capture(int(window.winId()), "wp6-turn-details")
        result5 = {"verified": bool(recorded) and all(c.command in shown for c in recorded),
                   "recorded_commands": [{"command": c.command, "exit_code": c.exit_code, "origin": c.origin}
                                         for c in record.commands],
                   "turn_details_lists_it": bool(recorded) and all(c.command in shown for c in recorded),
                   "output_fetched": "output (fetched from the provider" in fetched}
        assert result5["verified"], result5
    else:
        result5["reason"] = "not verified because of the model (result 4)"
    results["5_recorded_and_shown"] = result5
    (STATE / "wp6.json").write_text(json.dumps({"results": results, "attempts": attempts}, indent=1))
    emit("wp6-model", model_command=results["4_model_command"], recorded=result5)


FOREIGN_MODEL = "gpt-6-luna"
PIN_PROMPT = "CT_PIN Reply with exactly: pinned. No tools."


def persisted_turn_models(thread: str) -> dict:
    """Turn ID -> (model, collaboration-mode model) as saved in the conversation's rollout."""
    [path] = (SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*-{thread}.jsonl")
    models = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        entry = json.loads(line)
        if entry.get("type") == "turn_context":
            payload = entry.get("payload") or {}
            settings = (payload.get("collaboration_mode") or {}).get("settings") or {}
            models[payload.get("turn_id")] = (payload.get("model"), settings.get("model"))
    return models


def model_pin(window):
    """The reported 400: a conversation set to a model this offline lab does not run, reopened from ContextTree.

    The App Server stands in for choosing that model with /model in the TUI (labelled fixture). Nothing is approved.
    """
    project = window.project
    assert not project.nodes, "Test requires a fresh dedicated state"
    node = window.create_node("Model pin", None)
    window.runtime.prepare(node.id)
    cwd = node_folder(node.id)
    outcome = {}

    def foreign_turn():
        with AppServer(window.runtime) as server:
            thread = server.call("thread/start", {"cwd": cwd, "model": FOREIGN_MODEL, "sandbox": "read-only",
                                                  "approvalPolicy": "on-request"})["thread"]["id"]
            turn_id = server.call("turn/start", {"threadId": thread, "effort": "medium", "input": [
                {"type": "text", "text": "CT_PIN_FOREIGN Reply with exactly: hello. No tools."}]})["turn"]["id"]
            deadline = time.monotonic() + 120
            while True:
                message = server.events.popleft() if server.events else server.receive(deadline)
                params = message.get("params", {})
                if message.get("method") == "turn/completed" and params.get("turn", {}).get("id") == turn_id:
                    outcome["turn"] = params["turn"]
                    break
            server.call("thread/unsubscribe", {"threadId": thread}, timeout=5)
        return thread

    thread = in_background(foreign_turn, "The turn on the foreign model did not finish", 180)
    error = str((outcome["turn"].get("error") or {}).get("message") or "")
    emit("foreign-model-turn", model=FOREIGN_MODEL, status=outcome["turn"].get("status"), error=error[:400],
         saved_model=persisted_turn_models(thread).get(outcome["turn"]["id"]), stands_in_for="/model in the TUI",
         fixture=True)
    assert outcome["turn"].get("status") == "failed", outcome["turn"].get("status")

    project.bind(node, thread, cwd)
    window.persist()
    select(window, node)
    window.open_active(explicit=True)
    pane, xid = terminal(window, node)
    text, end = "", time.monotonic() + 40
    while time.monotonic() < end:
        text = ocr(capture(xid, "model-pin-terminal"))
        if any(hint in text for hint in ("ask codex", "for shortcuts")) and ("qwen" in text or "luna" in text):
            break
        QtTest.QTest.qWait(800)
    capture(int(window.winId()), "model-pin-reopened")
    emit("reopened-terminal-footer", local_model_shown=MODEL in text, foreign_model_shown="luna" in text,
         effort_medium_shown="medium" in text)

    submit(window, node, PIN_PROMPT)
    record = await_record(window, node, lambda o, r: first_text(r) == PIN_PROMPT and r.lifecycle in FINISHED,
                          "The prompt typed after reopening did not finish", 150)
    saved = persisted_turn_models(thread).get(record.anchor)
    emit("turn-after-reopen", lifecycle=record.lifecycle, saved_model=saved, error=record.native.get("error"),
         agent_result=record.agent_result is not None, fixture_keystrokes=True)
    assert saved and saved[0] == MODEL, f"the reopened conversation ran on {saved}"
    capture(int(window.winId()), "model-pin-answered")
    assert record.lifecycle == "completed" or "Cannot determine type" not in str(record.native.get("error")), \
        record.native
    assert MODEL in error and FOREIGN_MODEL in error and "Cannot determine type" not in error, \
        f"the refusal does not explain the model: {error}"
    close_terminal(window, node)

