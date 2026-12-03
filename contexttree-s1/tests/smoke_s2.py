"""S2 native smoke (handoff Section 9.2) on the pinned runtime, in disposable state, on a private Xvfb display.

Fixture keystrokes stand in for a person and are labelled in every event: prompts typed into terminals this test
started, and decisions on the agent's own hook review screen, made only after the agent's own hook listing showed
exactly ContextTree's three hooks, by count and command, in this disposable profile. No other native dialog is
answered; terminals run with the shell tool switched off, so no approval is requested.
Phases: --smoke-s2 (setup, trust, binding, schedule, compaction, cards, jobs, failing reporter), --smoke-s2-restart
(twice); --smoke-s2-nav (navigation); --smoke-s2-update and --smoke-s2-update-restart (Update parent, priority 2).
"""
from __future__ import annotations

import json
import subprocess
import time

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets

from contexttree import codex, discovery, guidance, runtime as runtime_module
from contexttree.runtime import AppServer, SAVED_PROFILE, SIGNALS, STATE, WORKSPACE
from smoke import capture, emit, ocr, ready, terminal, wait
from smoke_s1 import (FINISHED, answer_confirmations_yes, await_record, close_terminal, find, first_text, keys,
                      select, submit, typed)

VERIFY = STATE / "s2-verification.json"
# S2R: a broad request in a fresh conversation, whose first prompt gets the task guidance from the hook. The S2
# suggestion block is no longer asked for: new turns are read by the task-section rule of the guidance version.
PLAN = ("I want to build a rental car website with user accounts, a booking backend, and a frontend. Before "
        "implementing anything, divide the project into a few tasks.")
REVIEW = "hooks need review"


def screen_text(window, node, name="s2-terminal") -> str:
    _, xid = terminal(window, node)
    return ocr(capture(xid, name))


def ocr_red(image) -> str:
    """Text read from the red channel alone. The agent draws its errors in red, which the grey conversion of
    ``smoke.ocr`` loses on the dark terminal background."""
    pixels = QtGui.QImage(str(image)).convertToFormat(QtGui.QImage.Format_RGB32)
    width, height = pixels.width(), pixels.height()
    data = pixels.constBits()
    data.setsize(pixels.byteCount())
    red = bytes(data)[2::4]  # 32-bit pixels 0xAARRGGBB, stored little-endian: B, G, R, A
    grey = QtGui.QImage(red, width, height, width, QtGui.QImage.Format_Grayscale8).copy()
    grey.invertPixels()
    grey = grey.scaled(width * 2, height * 2, transformMode=QtCore.Qt.SmoothTransformation)
    png = QtCore.QBuffer()
    png.open(QtCore.QIODevice.WriteOnly)
    if not grey.save(png, "PNG"):
        raise RuntimeError("Could not prepare the native screen for text verification.")
    return subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"], input=bytes(png.data()),
                          capture_output=True, check=True, timeout=6).stdout.decode().lower()


def own_listing(window) -> list[dict]:
    """The provider's complete listing, every source included: "Trust all and continue" would trust anything in it."""
    with AppServer(window.runtime, hook_listing=True) as server:
        return codex.list_hooks(server)


def exactly_ours(rows: list[dict]) -> bool:
    return len(rows) == 3 and sorted(h.get("command") for h in rows) == sorted(codex.HOOK_COMMANDS) and \
        all(h.get("sourcePath") == codex.HOOK_SOURCE for h in rows)


def status(window, wanted: str, seconds: int = 40) -> str:
    def check():
        window.check_signal_status()
        QtTest.QTest.qWait(1500)
        return window.signal_state == wanted
    wait(check, f"The status did not become {wanted} (it is {window.signal_state})", seconds)
    return window.signal_state


def open_terminal(window, node) -> None:
    select(window, node)
    window.open_active(explicit=True)
    terminal(window, node)


def review(window, node, choice: str) -> None:
    """The agent's own review screen appears a few seconds after its prompt. Decide there, after its listing."""
    wait(lambda: REVIEW in screen_text(window, node, "s2-review"), "The agent's review screen did not appear", 60)
    rows = own_listing(window)
    assert exactly_ours(rows) and {h["trustStatus"] for h in rows} <= {"untrusted", "modified"}, rows
    pane, _ = terminal(window, node)
    pane.focus_native()
    QtTest.QTest.qWait(300)
    keys(*(["Down", "Down"] if choice == "decline" else ["Down"]))
    QtTest.QTest.qWait(400)
    keys("Return")
    emit("provider-review-answered", node=node.title, choice=choice, fixture_keystrokes=True, listed=len(rows),
         commands_exactly_contexttree=True, screen="the agent's own hook review screen")
    QtTest.QTest.qWait(1500)


def prompt_turn(window, node, text: str, *, paste: bool = False, seconds: int = 240):
    submit(window, node, text, paste=paste)
    key = text.split()[0]
    return await_record(window, node, lambda o, r: first_text(r).startswith(key) and r.lifecycle in FINISHED,
                        f"No finished turn for {key}", seconds)


def applied_for(window, node, record):
    return next((a for a in window.project.applied if a.session == node.session.key and a.turn == record.anchor), None)


def rollout_after(session: str, marker: str) -> list[tuple[str, str]]:
    """(role, text) of the user message that starts with ``marker`` and the two messages after it, as persisted."""
    path = next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"))
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        payload = json.loads(line).get("payload", {})
        if payload.get("type") == "message":
            rows.append((payload.get("role"), "".join(p.get("text", "") for p in payload.get("content") or [])))
    start = max(i for i, (role, text) in enumerate(rows) if role == "user" and text.startswith(marker))
    return rows[start:start + 3]


def signal_count(window) -> int:
    return len(window.signals.processed)


def s2(window):
    answer_confirmations_yes(window)
    project = window.project
    reasons: list[tuple[float, str, list]] = []
    real_signal = window.reconciler.signal

    def logged(nodes, reason):
        reasons.append((time.monotonic(), reason, list(nodes)))
        real_signal(nodes, reason)
    window.reconciler.signal = logged

    # 0. Without signals, everything works as in S1.5 (check 12) -----------------------------------------------
    root = window.create_node("S2 Root", None)
    open_terminal(window, root)
    ready(window, root)
    one = prompt_turn(window, root, "CT_S2_ONE Reply with exactly: one. No tools.")
    assert window.signal_state == "not_installed" and signal_count(window) == 0
    emit("s2-without-signals", status=window.signal_state, recorded_from_history=one.lifecycle, signals=0)

    # 1. Install: exactly ContextTree's three hooks, untrusted (check 1) ---------------------------------------
    window.open_signals_panel()
    panel = window.signals_panel
    capture(int(panel.winId()), "s2-panel-before-install")
    panel.install_button.click()
    status(window, "waiting")
    rows = own_listing(window)
    assert exactly_ours(rows) and all(h["trustStatus"] == "untrusted" for h in rows), rows
    capture(int(panel.winId()), "s2-panel-waiting")
    panel.close()
    emit("s2-installed", listed=len(rows), untrusted=True, status=window.signal_state)

    # 2. Declined: no reporter runs; S1.5 behaviour; status waiting (check 1) ------------------------------------
    close_terminal(window, root)
    open_terminal(window, root)
    review(window, root, "decline")
    ready(window, root)
    before = signal_count(window)
    two = prompt_turn(window, root, "CT_S2_TWO Reply with exactly: two. No tools.")
    QtTest.QTest.qWait(3000)
    window.ingest_signals()
    assert signal_count(window) == before and not window.signals.pending(), "a reporter ran without trust"
    assert window.signal_state == "waiting"
    emit("s2-declined", reporter_runs=0, recorded_from_history=two.lifecycle, status=window.signal_state)

    # 3. Trusted on the agent's own screen: active (check 2) -----------------------------------------------------
    close_terminal(window, root)
    open_terminal(window, root)
    review(window, root, "trust")
    ready(window, root)
    status(window, "active")
    config = (SAVED_PROFILE / "codex" / "config.toml").read_text(encoding="utf-8")
    trust_lines = [line for line in config.splitlines() if "hooks.state" in line or "trusted_hash" in line]
    assert len([line for line in trust_lines if line.startswith("trusted_hash")]) == 3
    capture(int(window.winId()), "s2-active")
    emit("s2-trusted", status=window.signal_state, trust_records=3, capability=codex.capabilities(True))

    # 4. Consent; a new node binds from its first prompt; the Timeline follows signals (checks 4, 5) -------------
    window.open_signals_panel()
    window.signals_panel.consent.click()
    window.signals_panel.close()
    assert project.discovery_consent
    node = window.create_node("S2 Discovery", None)
    assert node.discovery and node.discovery_epoch == 1
    open_terminal(window, node)
    ready(window, node)
    window.timer.stop()
    sent = time.monotonic()
    submit(window, node, "CT_S2_FIRST Reply with exactly: first. No tools.")
    wait(lambda: node.thread is not None, "The new node was not bound from its signal", 120)
    bound_after = round(time.monotonic() - sent, 1)
    # No refresh here: with the timer stopped, only signals can bring the turn into the Timeline.
    first = wait(lambda: (lambda found: found[1] if found else None)(find(
        window, node, lambda o, r: first_text(r).startswith("CT_S2_FIRST") and r.lifecycle in FINISHED)),
        "The first turn did not reach the Timeline from signals", 240)
    hook_rounds = [r for r in reasons if r[0] >= sent and r[1] == "hook"]
    tick_rounds = [r for r in reasons if r[0] >= sent and r[1] == "tick"]
    assert hook_rounds and not tick_rounds, (len(hook_rounds), len(tick_rounds))
    window.timer.start()
    state = applied_for(window, node, first)
    assert state and state.applied and state.added == "full" and state.version == guidance.VERSION, state
    following = rollout_after(node.thread, "CT_S2_FIRST")
    assert following[0] == ("user", "CT_S2_FIRST Reply with exactly: first. No tools."), following[0]
    assert following[1] == ("developer", guidance.TEXT), following[1][:1]
    assert window.terminal_state(node) == "established"
    emit("s2-bound-from-signal", seconds=bound_after, hook_rounds=len(hook_rounds), tick_rounds=0,
         applied=state.added, context_after_user_message=True, user_message_unchanged=True, identity="established")

    # S2R: no reminder; in effect, and nothing added, once the conversation has the guidance.
    second = prompt_turn(window, node, "CT_S2_SECOND Reply with exactly: second. No tools.")
    state = applied_for(window, node, second)
    assert (state.effect, state.added, state.reason) == (True, "none", "no_text"), state
    assert rollout_after(node.thread, "CT_S2_SECOND")[1][0] != "developer", "nothing is added to a later prompt"
    select(window, node)
    window.discovery_check.setChecked(False)
    third = prompt_turn(window, node, "CT_S2_THIRD Reply with exactly: third. No tools.")
    assert (applied_for(window, node, third).added, applied_for(window, node, third).reason) == ("none", "off")
    assert rollout_after(node.thread, "CT_S2_THIRD")[1][0] != "developer", "nothing is added when off"
    window.discovery_check.setChecked(True)
    fourth = prompt_turn(window, node, "CT_S2_FOURTH Reply with exactly: fourth. No tools.")
    state = applied_for(window, node, fourth)
    assert (state.effect, state.added) == (True, "none"), "switched on again: this conversation already has it"
    assert rollout_after(node.thread, "CT_S2_FOURTH")[1][0] != "developer"
    emit("s2-schedule", first="guidance", second="nothing (in effect)", off="nothing (off)",
         on_again="nothing (the conversation has it)")

    # Compaction (check 5): /compact typed in this test terminal; the next prompt gets the full text again ---------
    fifth = prompt_turn(window, node, "CT_S2_FIFTH Reply with exactly: fifth. No tools.")
    assert applied_for(window, node, fifth).added == "none"
    settled(node.thread, "CT_S2_FIFTH")
    command(window, node, "/compact")
    compacted = await_record(window, node, lambda o, r: r.kind == "compaction" and r.lifecycle in FINISHED,
                             "No finished compaction turn in history", 300)
    mark = wait(lambda: next((m for m in project.compactions if m.session == node.session.key), None),
                "The compaction was not marked", 60)
    policy_file = window.signals.policy_dir(window.terminal_ids[node.id]) / "policy.json"
    wait(lambda: json.loads(policy_file.read_text())["next"].get(node.thread) == "full",
         "The terminal's policy does not schedule the guidance after compaction", 30)
    ready(window, node)
    after_compaction = prompt_turn(window, node, "CT_S2_COMPACTED Reply with exactly: compacted. No tools.")
    assert applied_for(window, node, after_compaction).added == "full"
    assert rollout_after(node.thread, "CT_S2_COMPACTED")[1] == ("developer", guidance.TEXT)
    sources = sorted({m.source for m in project.compactions if m.session == node.session.key})
    emit("s2-compaction", history_turn=compacted.anchor, first_mark=mark.source, marks=sources, before="nothing",
         after_compaction="guidance", context_after_user_message=True)

    # 5. A setting changed while the agent works affects only the next prompt (check 6) -------------------------
    known = {a.turn for a in project.applied}
    submit(window, node, "CT_S2_BUSY List twelve fruits, one per line, with one sentence about each.")
    busy = wait(lambda: next((a for a in project.applied if a.node == node.id and a.turn not in known), None),
                "No applied state for the busy prompt", 60)
    window.discovery_check.setChecked(False)
    record = await_record(window, node, lambda o, r: r.anchor == busy.turn and r.lifecycle in FINISHED,
                          "The busy turn did not finish", 300)
    assert (busy.effect, busy.added) == (True, "none"), busy
    after = prompt_turn(window, node, "CT_S2_AFTER Reply with exactly: after. No tools.")
    assert applied_for(window, node, after).added == "none"
    window.discovery_check.setChecked(True)
    emit("s2-setting-during-turn", during=busy.added, unchanged=True, next=applied_for(window, node, after).added,
         busy_lifecycle=record.lifecycle)

    # 6. Real task cards from the model's own task section (S2R checks 6 and 8, with hooks) ---------------------
    # Each attempt is a fresh conversation in its own node (the lab model repeats earlier answers in a long one); up
    # to ten attempts, until two answers end with a valid block: Fork from the card of one, Save from the other.
    attempts, found = [], []
    for attempt in range(1, 11):
        holder = window.create_node(f"S2 Cards {attempt}", None)
        open_terminal(window, holder)
        ready(window, holder)
        submit(window, holder, PLAN)
        record = await_record(window, holder, lambda o, r: r.kind == "conversation" and r.lifecycle in FINISHED,
                              "The attempt did not finish", 300)
        state = wait(lambda: applied_for(window, holder, record) if applied_for(window, holder, record) and
                     applied_for(window, holder, record).evaluated else None, "The turn was not evaluated", 60)
        attempts.append({"attempt": attempt, "added": state.added, "evaluated": state.evaluated,
                         "lifecycle": record.lifecycle, "cards": len(discovery.for_record(project, record.id)),
                         "tail": (record.agent_result.text if record.agent_result else "")[-100:]})
        emit("s2-block-attempt", **attempts[-1])
        close_terminal(window, holder)
        if state.evaluated == "valid" and len(discovery.for_record(project, record.id)) >= 1:
            found.append((holder, record))
            if len(found) == 2:
                break
    results = {"attempts": attempts, "valid": len(found), "cards_nodes": [h.id for h, _ in found]}
    if found:
        holder, record = found[0]
        made = discovery.for_record(project, record.id)
        parent_thread = holder.thread
        select(window, holder)
        window.select_tab("Timeline")
        window.refresh_timeline()
        card = wait(lambda: window.timeline.card(record.id), "No card for the turn with tasks", 20)
        capture(int(window.winId()), "s2-real-cards")
        assert card.original_toggle is None and card.row.body is None, "S2R: a task section is shown in full"
        card.suggestion_cards[made[0].id].fork_button.click()
        assert card.form_title.text() == made[0].title and card.form_description.toPlainText() == made[0].description
        card.form_submit.click()
        child = wait(lambda: project.nodes.get(made[0].node) if made[0].node else None, "No child from the card", 120)
        assert child.thread and made[0].state == "forked" and holder.thread == parent_thread
        results.update({"suggestion_ids": [made[0].id], "child": child.id})
        emit("s2-real-fork", forked=child.title, child_bound=True, form_prefilled=True, parent_unchanged=True,
             source="the model's persisted final answer", attempt=attempts.index(next(
                 a for a in attempts if a["evaluated"] == "valid")) + 1)
    if len(found) == 2:
        holder, record = found[1]
        made = discovery.for_record(project, record.id)
        select(window, holder)
        window.select_tab("Timeline")
        window.refresh_timeline()
        card = wait(lambda: window.timeline.card(record.id), "No card for the second turn with tasks", 20)
        card.suggestion_cards[made[0].id].save_button.click()
        card.form_submit.click()
        item = project.item(made[0].item)
        assert item is not None and item.origin == "task" and made[0].state == "saved"
        results["suggestion_ids"].append(made[0].id)
        results["item"] = item.id
        emit("s2-real-save", saved=item.title, origin=item.origin, source="the model's persisted final answer")
    emit("s2-real-cards", attempts=len(attempts), valid_answers=len(found),
         note=None if len(found) == 2 else "Fewer than two valid task sections in ten attempts; the rest relies on "
                                           "the unit tests and the s2r smoke.")

    # 7. A child with discovery off gets nothing added and no cards, whatever it inherited (check 7) ------------
    select(window, node)
    window.select_tab("Timeline")
    fork_record = fourth
    card = wait(lambda: window.timeline.card(fork_record.id), "No card to fork from", 20)
    card.fork_button.click()
    card.form_title.setText("S2 Child off")
    card.form_submit.click()
    off_child = wait(lambda: next((n for n in project.nodes.values() if n.title == "S2 Child off" and n.thread), None),
                     "The child was not created", 120)
    select(window, off_child)
    window.discovery_check.setChecked(False)
    assert not off_child.discovery
    open_terminal(window, off_child)
    ready(window, off_child)
    child_turn = prompt_turn(window, off_child, "CT_S2_CHILD " + PLAN)
    state = wait(lambda: applied_for(window, off_child, child_turn), "No applied state in the child", 60)
    assert (state.applied, state.added, state.reason) == (False, "none", "off")
    assert discovery.for_record(project, child_turn.id) == []
    emit("s2-child-off", added="none", cards=0, inherited_guidance=True,
         child_answer_has_heading="proposed tasks" in (child_turn.agent_result.text.lower()
                                                       if child_turn.agent_result else ""))
    close_terminal(window, off_child)

    # 8. Drafting jobs run no reporter (check 8) ------------------------------------------------------------------
    select(window, node)
    node.intent = "Write a short greeting function."
    window.paint()
    for job, start in (("Suggest fields", window.start_suggest_fields), ("Build prompt", window.start_build)):
        before = signal_count(window)
        start()
        assert window.job_cancel is not None, f"{job} did not start"
        wait(lambda: window.job_cancel is None, f"{job} did not finish", 220)
        QtTest.QTest.qWait(2500)
        window.ingest_signals()
        assert signal_count(window) == before, f"{job} ran a reporter"
        emit("s2-jobs", reporter_runs=0, job=job, outcome=window.last_outcome[node.id].result)

    # 9. A reporter that fails, or times out, blocks nothing; Timeline, Fork and Save work (check 9) -------------
    real = runtime_module.REPORTER_SOURCE
    timings = {}
    for label, body in (("fails", "import sys\nsys.exit(2)\n"), ("times_out", "import time\ntime.sleep(10)\n")):
        script = SIGNALS / f"smoke-{label}.py"
        script.write_text(body)
        runtime_module.REPORTER_SOURCE = script
        try:
            close_terminal(window, node)
            open_terminal(window, node)
            ready(window, node)
            started = time.monotonic()
            record = prompt_turn(window, node, f"CT_S2_{label.upper()} Reply with exactly: {label}. No tools.")
            timings[label] = {"seconds": round(time.monotonic() - started, 1), "lifecycle": record.lifecycle}
        finally:
            runtime_module.REPORTER_SOURCE = real
        item = window.save_for_later(node, record, f"S2 save after {label}")
        assert item is not None and record.lifecycle in FINISHED
        select(window, node)
        window.select_tab("Timeline")
        window.refresh_timeline()
        card = wait(lambda: window.timeline.card(record.id), f"No card for the {label} turn", 20)
        card.fork_button.click()
        card.form_title.setText(f"S2 Fork after {label}")
        card.form_submit.click()
        wait(lambda: next((n for n in project.nodes.values() if n.title == f"S2 Fork after {label}" and n.thread),
                          None), f"The fork after the {label} turn was not created", 120)
    close_terminal(window, node)
    emit("s2-failing-reporter", timings=timings, timeline=True, fork=True, save_for_later=True)

    VERIFY.write_text(json.dumps({"node": node.id, "root": root.id, "trust_lines": trust_lines,
                                  "applied": len(project.applied), "suggestions": len(project.task_suggestions),
                                  "backlog": len(project.backlog), "nodes": len(project.nodes), **results}))
    capture(int(window.winId()), "s2-end")


def s2_restart(window):
    """After a restart: trust kept, still active, everything intact, repeated reconciliation creates nothing new."""
    project = window.project
    saved = json.loads(VERIFY.read_text())
    config = (SAVED_PROFILE / "codex" / "config.toml").read_text(encoding="utf-8")
    assert [line for line in config.splitlines() if "hooks.state" in line or "trusted_hash" in line] == saved["trust_lines"]
    status(window, "active")
    node = project.nodes[saved["node"]]
    counts = (len(project.applied), len(project.task_suggestions), len(project.backlog), len(project.nodes))
    assert counts == (saved["applied"], saved["suggestions"], saved["backlog"], saved["nodes"]), counts
    checked = [node] + [project.nodes[n] for n in saved.get("cards_nodes", [])]
    if saved.get("child"):
        assert project.nodes[saved["child"]].thread
        states = {s.id: s.state for s in project.task_suggestions if s.id in saved["suggestion_ids"]}
        assert sorted(states.values()) == (["forked", "saved"] if saved.get("item") else ["forked"]), states
    if saved.get("item"):
        assert project.item(saved["item"]) is not None
    for _ in range(3):
        for each in checked:
            window.observe(each)
            wait(lambda: each.id not in window.inflight, "No reconciliation round", 60)
    assert len(project.task_suggestions) == saved["suggestions"], "repeated reconciliation created a duplicate"
    open_terminal(window, node)
    for _ in range(16):
        assert REVIEW not in screen_text(window, node, "s2-restart-terminal"), "the review screen came back"
        QtTest.QTest.qWait(500)
    ready(window, node)
    restart = int(saved.get("restarts", 0)) + 1
    record = prompt_turn(window, node, f"CT_S2_RESTART{restart} Reply with exactly: again. No tools.")
    assert applied_for(window, node, record) is not None and window.terminal_state(node) == "established"
    close_terminal(window, node)
    saved.update({"restarts": restart, "applied": len(project.applied)})
    VERIFY.write_text(json.dumps(saved))
    emit("s2-restart", restart=restart, status=window.signal_state, trust_records_kept=True, review_again=False,
         suggestions=len(project.task_suggestions), duplicates=0, signal_after_restart=True)


NEW_DIALOG = "where should the new conversation run"


def command(window, node, text: str) -> None:
    """A TUI command typed into a terminal this test started (fixture keystrokes)."""
    pane, _ = terminal(window, node)
    pane.focus_native()
    QtTest.QTest.qWait(300)
    typed(text)
    QtTest.QTest.qWait(500)
    keys("Return")
    emit("tui-command", node=node.title, command=text, fixture_keystrokes=True)


def confirmed(window, node, session=None, seconds=180):
    def ready_view():
        window.ingest_signals()
        view = window.terminal_view(node)
        if view and view.confirmed and (session is None or view.session == session) and \
                window.terminal_state(node) == "confirmed_mismatch":
            return view
        window.observe(node)
        QtTest.QTest.qWait(800)
        return None
    return wait(ready_view, f"No confirmed mismatch in {node.title}", seconds)


def first_answer(window, node, marker: str) -> None:
    submit(window, node, f"{marker} Reply with exactly: {marker.lower()}. No tools.")


def settled(session: str, marker: str, seconds: int = 240) -> None:
    """Wait until the turn that began with ``marker`` has ended in the agent's own session file. The agent refuses
    a TUI command while a turn runs, and closing a terminal would end that turn."""
    def ended():
        path = next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"), None)
        seen = False
        for line in path.read_text(encoding="utf-8").splitlines() if path else ():
            try:
                payload = json.loads(line).get("payload", {})
            except ValueError:
                continue
            if payload.get("type") == "message" and payload.get("role") == "user" and \
                    "".join(p.get("text", "") for p in payload.get("content") or []).startswith(marker):
                seen = True
            elif seen and payload.get("type") in ("task_complete", "turn_aborted"):
                return True
        return False
    wait(ended, f"The turn {marker} did not end", seconds)


def s2_nav(window):
    """The navigation cases of handoff Section 2.5 on the real runtime, and every resolution of a mismatch."""
    answer_confirmations_yes(window)
    project = window.project
    a = window.create_node("S2 Nav A", None)
    open_terminal(window, a)
    window.open_signals_panel()
    window.signals_panel.install_button.click()
    window.signals_panel.close()
    status(window, "waiting")
    close_terminal(window, a)
    open_terminal(window, a)
    review(window, a, "trust")
    ready(window, a)
    status(window, "active")
    first_answer(window, a, "CT_NAV_A")
    wait(lambda: a.thread is not None, "A was not bound from its first prompt", 180)
    await_record(window, a, lambda o, r: first_text(r).startswith("CT_NAV_A") and r.lifecycle in FINISHED,
                 "A's first turn was not recorded", 240)
    wait(lambda: window.terminal_state(a) == "established", "A's identity was not established", 60)
    a_session = a.thread

    # 1. /new, same folder; resolved by Adopt keeping the live terminal ---------------------------------------
    command(window, a, "/new")
    wait(lambda: NEW_DIALOG in screen_text(window, a, "nav-new-dialog"), "The agent did not ask where to run", 30)
    keys("Return")  # "1. Use current Git worktree", preselected
    emit("provider-dialog-answered", dialog="Where should the new conversation run?",
         choice="Use current Git worktree", fixture_keystrokes=True)
    ready(window, a)
    first_answer(window, a, "CT_NAV_NEW")
    view = confirmed(window, a)
    new_session = view.session
    settled(new_session, "CT_NAV_NEW")
    assert new_session != a_session and view.facts["cwd"] == a.cwd and a.thread == a_session
    assert project.node_for_session(new_session) is None and window.mismatch(a)
    select(window, a)
    window.refresh_identity()
    assert "belongs to no node" in window.identity_text.text(), window.identity_text.text()
    window.write_policy(a.id)
    policy = json.loads((window.signals.policy_dir(window.terminal_ids[a.id]) / "policy.json").read_text())
    assert (policy["add"], policy["reason"]) in ((False, "mismatch"), (False, "no_consent")), policy
    capture(int(window.winId()), "s2-nav-new-mismatch")
    emit("nav-new-same-folder", names=new_session, confirmed=True, rebound=False, copy_paused=window.mismatch(a))
    window.keep_terminal.setChecked(True)
    window.adopt_shown()
    adopted = wait(lambda: project.node_for_session(new_session), "Not adopted", 30)
    assert window.live(adopted.id) and not window.live(a.id) and a.thread == a_session
    wait(lambda: window.terminal_state(adopted) == "established", "The adopted node is not established", 120)
    emit("nav-adopt-keep-terminal", adopted=adopted.title, terminal_moved=True, original_kept=a.thread == a_session)

    # 2. /new into a new Git worktree: the agent refuses in this layout ------------------------------------------
    command(window, adopted, "/new")
    wait(lambda: NEW_DIALOG in screen_text(window, adopted, "nav-new-dialog-2"), "No dialog", 30)
    keys("Down")
    QtTest.QTest.qWait(400)
    keys("Return")
    emit("provider-dialog-answered", dialog="Where should the new conversation run?",
         choice="Create new Git worktree", fixture_keystrokes=True)
    # The agent refuses here: "git command failed" while the disposable repository has no commit, and "requested base
    # does not contain a safe working directory" once it has one (nav probe). Either way no worktree may exist.
    _, xid = terminal(window, adopted)
    refusal = wait(lambda: next((t for t in ("git command failed", "safe working directory")
                                 if t in ocr_red(capture(xid, "nav-worktree"))), None),
                   "The agent showed no refusal for the new worktree", 20)
    listed = subprocess.run(["git", "-C", str(WORKSPACE), "worktree", "list", "--porcelain"], capture_output=True,
                            text=True, check=True).stdout
    assert listed.count("worktree ") == 1, listed
    ready(window, adopted)
    first_answer(window, adopted, "CT_NAV_TREE")
    record = await_record(window, adopted, lambda o, r: first_text(r).startswith("CT_NAV_TREE") and
                          r.lifecycle in FINISHED, "The worktree-case prompt was not recorded", 240)
    settled(new_session, "CT_NAV_TREE")
    window.ingest_signals()
    assert adopted.thread == new_session and window.terminal_state(adopted) == "established"
    emit("nav-new-worktree", agent_refused=refusal, worktrees_created=0, stayed_on=adopted.thread == new_session,
         recorded=record.lifecycle)

    # 3. /resume of another node's conversation from the agent's own list; Go to, then Reopen -----------------
    command(window, adopted, "/resume")
    wait(lambda: "resume a previous session" in screen_text(window, adopted, "nav-resume"), "No resume list", 30)
    typed("CT_NAV_A")
    QtTest.QTest.qWait(1200)
    keys("Return")
    emit("provider-list-answered", list="Resume a previous session", search="CT_NAV_A", fixture_keystrokes=True)
    ready(window, adopted)
    first_answer(window, adopted, "CT_NAV_BACK")
    view = confirmed(window, adopted, a_session)
    settled(a_session, "CT_NAV_BACK")
    select(window, adopted)
    window.refresh_identity()
    assert "“S2 Nav A”" in window.identity_text.text() and window.goto_button.isVisible()
    capture(int(window.winId()), "s2-nav-resume-mismatch")
    emit("nav-resume", names=view.session == a_session, bound_to="S2 Nav A", rebound=False)
    window.goto_shown()
    assert window.current_id == a.id
    select(window, adopted)
    window.reopen_original()
    wait(lambda: window.live(adopted.id) and window.terminal_state(adopted) == "assumed", "Not reopened", 60)
    ready(window, adopted)
    first_answer(window, adopted, "CT_NAV_OWN")
    wait(lambda: window.terminal_state(adopted) == "established", "Not established after reopening", 180)
    settled(new_session, "CT_NAV_OWN")
    assert adopted.thread == new_session and a.thread == a_session
    emit("nav-go-to-and-reopen", reopened_by_exact_id=True, established=True)

    # 4. /new again, resolved by Adopt without keeping the terminal (it closes after the confirmation) -----------
    command(window, adopted, "/new")
    wait(lambda: NEW_DIALOG in screen_text(window, adopted, "nav-new-dialog-3"), "No dialog", 30)
    keys("Return")
    emit("provider-dialog-answered", dialog="Where should the new conversation run?",
         choice="Use current Git worktree", fixture_keystrokes=True)
    ready(window, adopted)
    first_answer(window, adopted, "CT_NAV_THIRD")
    view = confirmed(window, adopted)
    settled(view.session, "CT_NAV_THIRD")
    select(window, adopted)
    window.keep_terminal.setChecked(False)
    window.adopt_shown()
    second = wait(lambda: project.node_for_session(view.session), "Not adopted", 30)
    assert not window.live(adopted.id) and adopted.thread == new_session
    count = len(project.nodes)
    select(window, adopted)
    window.adopt_shown()
    assert len(project.nodes) == count and project.node_for_session(view.session) is second, "adopted twice"
    emit("nav-adopt-closing-terminal", adopted=second.title, terminal_closed=True, duplicates=0,
         confirmation_asked="Close the terminal?")
    if window.live(second.id):
        close_terminal(window, second)
    capture(int(window.winId()), "s2-nav-end")


# Update parent (handoff Section 9.5, priority 2): one native check -------------------------------------------------
VERIFY_UPDATE = STATE / "s2-update-verification.json"


def native_turns(window, node) -> list[str]:
    with AppServer(window.runtime) as server:
        return [t.anchor for t in codex.read_history(server, node.thread).turns]


def rollout_size(session: str) -> int:
    path = next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"))
    return path.stat().st_size


def observed(window, node, receipt, seconds: int = 120) -> None:
    """Wait until the receipt is observed, asking for a read now and then (moved here from the retired s15 smoke)."""
    last = [0.0]

    def probe():
        if time.monotonic() - last[0] > 1.5:
            window.observe(node)
            last[0] = time.monotonic()
        return receipt.state == "Observed"

    wait(probe, "The submitted prompt was not observed as a receipt", seconds)


def s2_update(window):
    """Publishing an update starts nothing in the parent's conversation. Used in the parent's next prompt, it goes
    out only in the prompt the person sends (here fixture keystrokes in this test's own terminal); the observed
    receipt records it as sent, and a replacement then says it was superseded after it was sent."""
    from contexttree import updates as updates_module
    answer_confirmations_yes(window)
    project = window.project
    parent = window.create_node("S2 Parent", None, "Plan the launch of a small clothes website.")
    open_terminal(window, parent)
    ready(window, parent)
    first = prompt_turn(window, parent, "CT_UP_PARENT Reply with exactly: parent. No tools.")
    select(window, parent)
    window.select_tab("Timeline")
    window.refresh_timeline()
    card = wait(lambda: window.timeline.card(first.id), "No card to fork from", 20)
    card.fork_button.click()
    card.form_title.setText("S2 Update child")
    card.form_submit.click()
    child = wait(lambda: next((n for n in project.nodes.values() if n.title == "S2 Update child" and n.thread), None),
                 "The child was not created", 120)

    turns_before, size_before = native_turns(window, parent), rollout_size(parent.thread)
    select(window, child)
    update = window.publish_update(child, "CT_UPDATE_1 The log format is settled: JSON lines.", [], None)
    assert update is not None and update.parent == parent.id and child.parent == parent.id
    QtTest.QTest.qWait(4000)
    window.observe(parent)
    wait(lambda: parent.id not in window.inflight, "No reconciliation round for the parent", 60)
    assert native_turns(window, parent) == turns_before and rollout_size(parent.thread) == size_before, \
        "publishing changed the parent's native conversation"
    groups = window.update_groups(parent)
    assert [v.id for g in groups for v in g.updates] == [update.id]
    emit("s2-update-published", parent_turns_unchanged=True, parent_session_file_unchanged=True,
         in_parent_timeline=True, child_keeps_working=True)

    select(window, parent)
    window.update_action("use", update.id)
    assert parent.update_context == [update.id]
    # CW: the parent's conversation has a turn of its own, so the next prompt needs an intent.
    parent.intent = "CT_UP_SEND Continue the launch plan with this in mind."
    window.paint()
    window.select_tab("Prompt")
    window.manual_prompt_button.click()
    receipt = window.prepared(parent)
    assert receipt is not None and update.text in receipt.text, "the update is not in the prepared instruction"
    clipboard = QtWidgets.QApplication.clipboard()
    window.copy_prompt_button.click()
    assert clipboard.text() == receipt.text

    def facts():
        view = next(v for g in window.update_groups(parent) for v in g.updates if v.id == update.id)
        return view.delivery, view.currency
    # S2R priority 2 (WP9): copying puts the update in a prepared prompt; that is not evidence that it was sent.
    assert facts() == ("included", "current"), facts()
    pane, _ = ready(window, parent)
    pane.focus_native()
    keys("shift+Insert")
    QtTest.QTest.qWait(700)
    keys("Return")
    emit("prompt-sent", node=parent.title, fixture_keystrokes=True, contains_update=True)
    await_record(window, parent, lambda o, r: first_text(r) == receipt.text.rstrip() and r.lifecycle in FINISHED,
                 "The prompt with the update did not finish", 240)
    observed(window, parent, receipt)
    wait(lambda: receipt.version in update.sent_in, "The update was not recorded as sent", 60)
    assert facts() == ("observed", "current"), facts()
    assert parent.update_context == [] and parent.intent == "", "CW: the sent draft is cleared, the update deselected"
    emit("s2-update-sent", receipt=receipt.state, sent_in=update.sent_in, delivery="observed unchanged")

    select(window, child)
    replacement = window.publish_update(child, "CT_UPDATE_2 Correction: JSON lines with ISO timestamps.", [],
                                        update.id)
    assert replacement is not None and update.superseded_by == replacement.id
    assert updates_module.status(update) == "superseded after it was sent"
    assert facts() == ("observed", "superseded"), facts()
    select(window, parent)
    window.select_tab("Timeline")
    window.refresh_timeline()
    capture(int(window.winId()), "s2-update-superseded")
    close_terminal(window, parent)
    VERIFY_UPDATE.write_text(json.dumps({"update": update.id, "replacement": replacement.id,
                                         "sent_in": update.sent_in, "parent": parent.id}))
    emit("s2-update-replaced", status=updates_module.status(update), kept=True, provenance=update.child == child.id,
         delivery="observed unchanged", currency="superseded")


def s2_update_restart(window):
    from contexttree import updates as updates_module
    saved = json.loads(VERIFY_UPDATE.read_text())
    project = window.project
    update = next(u for u in project.updates if u.id == saved["update"])
    assert update.superseded_by == saved["replacement"] and update.sent_in == saved["sent_in"]
    assert updates_module.status(update) == "superseded after it was sent" and len(project.updates) == 2
    assert project.nodes[saved["parent"]].update_context == [], "CW: delivered knowledge is no longer selected"
    parent = project.nodes[saved["parent"]]
    view = next(v for g in window.update_groups(parent) for v in g.updates if v.id == update.id)
    assert (view.delivery, view.currency) == ("observed", "superseded"), (view.delivery, view.currency)
    emit("s2-update-restart", intact=True, status=updates_module.status(update), delivery=view.delivery,
         currency=view.currency)
