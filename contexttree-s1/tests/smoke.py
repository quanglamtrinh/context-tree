from __future__ import annotations

import json
import os
import subprocess
import time
import traceback

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets

from threading import Event

from contexttree.composer import COMPOSER_SOURCE_KINDS, composer_directory, run_job
from contexttree.project import Checkpoint, Field, new_id
from contexttree.prompting import BUILD_SCHEMA, JOB_RESULTS, build_request, classify_build
from contexttree.runtime import AppServer, STATE


PARENT = "CT_R4_PARENT"
RESEARCH = "CT_R4_RESEARCH"
RESEARCH_LATER = "CT_R4_LATER"
IMPLEMENTATION = "CT_R4_BUILD"
ALTERNATIVE = "CT_R4_FORK"
RETURN = "CT_R4_RETURN"


def emit(event: str, **fields) -> None:
    print(json.dumps({"event": event, **fields}, sort_keys=True), flush=True)


def wait(predicate, reason: str, seconds: int = 70):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        QtTest.QTest.qWait(120)
    raise AssertionError(reason)


def capture(window_id: int, name: str):
    image = STATE / f"{name}.png"
    if not QtWidgets.QApplication.primaryScreen().grabWindow(window_id).save(str(image)):
        raise RuntimeError(f"Could not capture visible test window {window_id}.")
    return image


def ocr(image) -> str:
    pixels = QtGui.QImage(str(image)).convertToFormat(QtGui.QImage.Format_Grayscale8)
    pixels.invertPixels()
    pixels = pixels.scaled(pixels.width() * 2, pixels.height() * 2, transformMode=QtCore.Qt.SmoothTransformation)
    png = QtCore.QBuffer()
    png.open(QtCore.QIODevice.WriteOnly)
    if not pixels.save(png, "PNG"):
        raise RuntimeError("Could not prepare the native screen for text verification.")
    return subprocess.run(["tesseract", "stdin", "stdout", "--psm", "11"],
                          input=bytes(png.data()), capture_output=True, check=True, timeout=6).stdout.decode().lower()


def terminal(window, node):
    pane = wait(lambda: window.terminals.get(node.id), "No native terminal was launched", 12)
    xid = wait(lambda: window.x11.child(int(pane.winId())), "No native xterm was embedded", 12)
    assert pane.running() and window.deck.currentWidget() == pane
    return pane, xid


def ready(window, node):
    pane, xid = terminal(window, node)
    end = time.monotonic() + 38
    while time.monotonic() < end:
        text = ocr(capture(xid, "last-terminal"))
        prompt = "ct-qwen3" in text and any(hint in text for hint in ("ask codex", "for shortcuts"))
        if prompt and not any(gate in text for gate in ("loading", "folder access", "trust this folder",
                                                         "open restricted", "permission request",
                                                         "allow this command", "approve this", "sign in",
                                                         "would you like to run", "yes, proceed", "escalated")):
            pane.focus_native()
            return pane, xid
        QtTest.QTest.qWait(800)
    raise AssertionError("Native prompt was not visibly ready; no test input was sent")


def input_turn(window, node, text, *, prepared=False):
    pane, xid = ready(window, node)
    focus = subprocess.check_output(["xdotool", "getwindowfocus", "-f"], text=True, timeout=5).strip()
    if focus != str(xid):
        xinfo = subprocess.run(["xwininfo", "-id", hex(xid)], text=True, capture_output=True, timeout=4)
        emit("focus-mismatch", expected=xid, external_focus=focus, native_poll=pane.process.poll(),
             xwininfo=xinfo.returncode, xwininfo_error=xinfo.stderr.strip()[:240])
        raise AssertionError(f"Native terminal did not own keyboard focus: expected {xid}, got {focus}")
    if prepared:
        window.assemble_manually()
        window.copy_prepared()
        pane.focus_native()
        subprocess.run(["xdotool", "key", "--clearmodifiers", "shift+Insert"], check=True, timeout=5)
        QtTest.QTest.qWait(460)
    else:
        subprocess.run(["xdotool", "type", "--clearmodifiers", "--delay", "3", "--", text],
                       check=True, timeout=8)
    QtTest.QTest.qWait(500)
    capture(xid, "native-before-submit")
    subprocess.run(["xdotool", "key", "--clearmodifiers", "Return"], check=True, timeout=5)

    def completed():
        items = window.turns.get(node.id, [])
        result = next((s for s in items if s.role == "User" and s.excerpt == text), None)
        if result:
            answer = next((s for s in items if s.role == "Assistant" and s.turn == result.turn), None)
            if answer:
                return result, answer

    try:
        user, answer = wait(completed, f"No exact persisted completed turn for {node.title}")
    except AssertionError as error:
        capture(xid, "native-unconfirmed")
        raise AssertionError(f"{error}: {window.unavailable}") from error
    emit("native-typed-turn", node=node.title, thread=node.thread, turn=user.turn,
         user_item=user.item, assistant_item=answer.item, prepared=prepared)
    return user, answer


def open_node(window, node):
    iterator = QtWidgets.QTreeWidgetItemIterator(window.tree)
    while iterator.value():
        item = iterator.value()
        if item.data(0, QtCore.Qt.UserRole) == node.id:
            window.tree.setCurrentItem(item)
            break
        iterator += 1
    assert window.current_id == node.id, f"Tree did not select {node.title}"
    if not node.thread:
        window.open_active(explicit=True)
    QtTest.QTest.qWait(160)
    return terminal(window, node)


def resource_sample(window) -> None:
    scope = {os.getpid(), window.runtime.model.pid}
    for pane in window.terminals.values():
        scope.add(pane.process.pid)
    tasks = {}
    for status in sorted((STATE.parent / "proc").glob("[0-9]*/status")):
        try:
            data = dict(s.split(":", 1) for s in status.read_text().splitlines() if ":" in s)
            tasks[int(status.parent.name)] = (int(data["PPid"]), data.get("Name", "").strip(),
                                               int(data.get("VmRSS", "0").split()[0]))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    seen = set(scope)
    while True:
        children = {pid for pid, row in tasks.items() if row[0] in seen}
        if children <= seen:
            break
        seen |= children
    names = {"python3", "llama-server", "xterm", "codex"}
    usage = {}
    for pid in seen:
        if pid in tasks:
            _, name, rss = tasks[pid]
            if name in names:
                usage[name] = usage.get(name, 0) + rss
    emit("resource-sample", terminals=len(window.terminals), summed_rss_kib=usage,
         shared_memory_can_be_counted_multiple_times=True)


def parent_and_research(window):
    assert not window.project.nodes, "Test requires a fresh dedicated state"
    project = window.project
    project.name = "Token expiration | prototype verification"
    project.fields = [Field("Role", "Technical reviewer"), Field("Constraints", "No tools or edits.")]
    parent = window.create_node("Parent", None)
    open_node(window, parent)
    _, parent_reply = input_turn(window, parent, f"{PARENT} Plan token expiration at 60 seconds. No tools.")
    research = window.create_node("Research", parent)
    open_node(window, research)
    first, research_reply = input_turn(window, research,
        f"{RESEARCH} Accepted expiry is 45 seconds. Rejected alternative: 15 seconds. Summarize. No tools.")
    assert parent.thread != research.thread
    before = {key: pane.process.pid for key, pane in window.terminals.items()}
    for node in (parent, research, parent):
        pane, xid = open_node(window, node)
        capture(int(window.winId()), "native-" + node.title.lower())
        assert window.terminals[node.id].process.pid == before[node.id]
    pane, xid = terminal(window, parent)
    old_dimensions = pane.size()
    window.resize(window.width() + 110, window.height() - 70)
    QtTest.QTest.qWait(550)
    assert pane.size() != old_dimensions
    dimensions = subprocess.run(["xwininfo", "-id", str(xid)], check=True, capture_output=True, text=True).stdout
    assert f"Width: {pane.width()}" in dimensions and f"Height: {pane.height()}" in dimensions
    emit("native-switch-and-resize", same_processes=True, native_width=pane.width(), native_height=pane.height())
    return parent, research, first, research_reply, parent_reply


def full(window):
    parent, research, first, research_reply, parent_reply = parent_and_research(window)
    open_node(window, research)
    later, _ = input_turn(window, research, f"{RESEARCH_LATER} Tests have not run. Do not execute anything.")
    assert first.turn != later.turn
    old_thread = research.thread
    before = list(window.turns[research.id])
    assert window.start_checkpoint_job(research, first) is None
    window.enable_intelligence.setChecked(True)
    window.allow_usage.setChecked(True)
    job = window.start_checkpoint_job(research, first)
    assert job is not None
    wait(lambda: job.status not in ("Queued", "Running"), "Background job did not finish", 105)
    assert job.status == "Completed", job.error
    window.refresh_active()
    wait(lambda: research.id not in window.inflight, "Source history did not revalidate after drafting", 18)
    assert research.thread == old_thread and window.turns[research.id] == before
    cp = research.checkpoints[-1]
    assert cp.origin == "Native fork draft" and cp.review == "Draft" and cp.source == first
    assert len(cp.summary.strip()) >= 12, "Checkpoint is empty or non-substantive"
    assert window.start_checkpoint_job(research, first) is None
    emit("restricted-checkpoint-draft", source=first.turn, unchanged=True, usage=job.usage,
         draft_summary=cp.summary)
    window.select_tab("Checkpoints")
    QtTest.QTest.qWait(170)
    capture(int(window.winId()), "checkpoint-draft")
    cancelled = window.start_checkpoint_job(research, later)
    assert cancelled is not None
    window.cancel_job()
    wait(lambda: cancelled.status != "Running", "Cancelled job did not stop", 25)
    assert cancelled.status == "Cancelled" and len(research.checkpoints) == 1
    emit("checkpoint-cancelled", status=cancelled.status, no_draft=True)
    cp.title, cp.findings, cp.requirements, cp.outstanding = "Expiry", "45 seconds", "45 seconds", "Tests not run."
    cp.review = "Accepted"
    window.persist()

    window.prepare_handoff.setChecked(True)
    window.task_state.setCurrentText("Completed")
    assert research.handoffs
    draft = research.handoffs[-1]
    assert draft.value == "45 seconds" and draft.state == "Draft"
    parent_before = list(window.turns[parent.id])
    accepted = window.project.publish(research, draft)
    assert window.project.publish(research, draft) is accepted
    assert accepted.state == "Accepted"
    window.persist()
    open_node(window, parent)
    window.refresh_active()
    wait(lambda: parent.id not in window.inflight, "Parent history not refreshed", 18)
    assert window.turns[parent.id] == parent_before
    emit("local-publication", native_parent_unchanged=True, accepted=accepted.value)

    impl = window.create_node("Implementation", parent,
                              f"{IMPLEMENTATION} Draft an implementation note. Consider 30 seconds only as an alternative.", [accepted])
    # CW: the field is added to this prompt's draft; the objective text is the request until the first own turn.
    window.prompt_fields.populate([Field("Output format", "One short paragraph", origin="user")])
    window.capture_draft()
    version, prompt = window.project.compile(impl, window.work_started(impl))
    assert "Expiry: 45 seconds" in prompt and RESEARCH not in prompt and "15 seconds" not in prompt
    open_node(window, impl)
    _, output = input_turn(window, impl, prompt, prepared=True)
    artifact = window.add_captured_output(impl, output)
    assert impl.receipts[-1].version == version and impl.receipts[-1].state == "Observed"
    assert artifact.source == output
    impl_cp = Checkpoint(new_id(), "Expiry", "Alternative for comparison.", output, findings="30 seconds",
                         review="Accepted", artifact_ids=[artifact.id])
    impl.checkpoints.append(impl_cp)
    window.task_state.setCurrentText("Completed")
    conflict = window.project.publish(impl, window.project.handoff(impl, impl_cp, "Expiry", "30 seconds"))
    assert conflict.state == "Conflict" and accepted.state == "Accepted"
    window.persist()
    emit("artifact-and-conflict", artifact_hash=artifact.hash, retained=accepted.value, conflict=conflict.value)
    window.select_tab("Artifacts")
    QtTest.QTest.qWait(150)
    capture(int(window.winId()), "artifact")

    open_node(window, research)
    wait(lambda: research.id not in window.inflight, "Research history not ready", 15)
    window.fork_node(research, first, "Historical alternative")
    kid = wait(lambda: window.active() if window.active().id != research.id else None,
               f"Native fork child was not created: {window.unavailable}", 30)
    assert kid.id != research.id
    wait(lambda: kid.thread, f"Native fork unavailable: {window.unavailable}", 22)
    _, xid = terminal(window, kid)
    wait(lambda: kid.id in window.turns and window.turns[kid.id], "Fork history not observed", 15)
    assert kid.thread not in (parent.thread, research.thread, impl.thread)
    assert all(RESEARCH_LATER not in s.excerpt for s in window.turns[kid.id])
    input_turn(window, kid, f"{ALTERNATIVE} Explore another approach without changing any files. No tools.")
    assert not any(ALTERNATIVE in s.excerpt for s in window.turns[research.id])
    capture(int(window.winId()), "historical-fork")
    resource_sample(window)
    emit("historical-fork", original=research.thread, fork=kid.thread, cutoff=first.turn, later_excluded=True)

    open_node(window, parent)
    window.intent.setPlainText(f"{RETURN} State the accepted requirement and next check. No tools.")
    parent.context = [accepted]
    window.persist()
    _, delivery = window.project.compile(parent, window.work_started(parent))
    assert "45 seconds" in delivery and "30 seconds" not in delivery
    final_user, _ = input_turn(window, parent, delivery, prepared=True)
    assert final_user.thread == parent.thread and final_user.turn != parent_reply.turn
    window.select_tab("Progress")
    QtTest.QTest.qWait(180)
    capture(int(window.winId()), "parent-handoff")
    window.select_tab("Prompt")
    QtTest.QTest.qWait(180)
    capture(int(window.winId()), "prepared-prompt-observed")
    (STATE / "verification.json").write_text(json.dumps({
        "ids": {n.title: n.thread for n in window.project.nodes.values()}, "artifact": artifact.hash,
        "requirements": cp.requirements, "version": version,
    }, indent=2))


def restart(window):
    expected = json.loads((STATE / "verification.json").read_text())
    assert {n.title: n.thread for n in window.project.nodes.values()} == expected["ids"]
    for node in window.project.nodes.values():
        _, xid = open_node(window, node)
        wait(lambda: window.turns.get(node.id), f"Exact saved history unavailable: {node.title}", 22)
        assert node.thread == expected["ids"][node.title]
    assert any(a.hash == expected["artifact"] for n in window.project.nodes.values() for a in n.artifacts)
    assert any(cp.requirements == expected["requirements"] for n in window.project.nodes.values() for cp in n.checkpoints)
    assert any(r.version == expected["version"] for n in window.project.nodes.values() for r in n.receipts)
    parent = next(n for n in window.project.nodes.values() if n.title == "Parent")
    open_node(window, parent)
    window.select_tab("Progress")
    QtTest.QTest.qWait(180)
    capture(int(window.winId()), "after-restart")
    emit("restart-recovered", exact_mappings=len(expected["ids"]), artifact=True, checkpoints=True, governance=True)

    unavailable = window.create_node("Unavailable session test", None, "Saved even if the native ID disappears.")
    window.project.bind(unavailable, new_id())
    window.open_active(explicit=True)
    wait(lambda: unavailable.id in window.unavailable, "Unavailable state not shown", 18)
    assert unavailable.id not in window.terminals and unavailable.objective.startswith("Saved")
    emit("missing-exact-session", shown_unavailable=True, no_replacement_launched=True, draft_retained=True)


def job_outcome(window, node, start, step: str) -> str:
    """Run one drafting job from the Prompt tab and check that its result is one of the defined outcomes."""
    window.last_outcome.pop(node.id, None)
    start.click()
    wait(lambda: window.composer_pending is None and node.id in window.last_outcome, f"{step} did not finish", 220)
    outcome = window.last_outcome[node.id]
    assert outcome.result in JOB_RESULTS, outcome.result
    emit("composer-real-outcome", step=step, outcome=outcome.result, message=outcome.message[:200])
    return outcome.result


def listed(window, **options) -> list[str]:
    with AppServer(window.runtime, **options) as reader:
        return [row["id"] for archived in (False, True) for row in reader.call(
            "thread/list", {"limit": 50, "archived": archived, "sourceKinds": COMPOSER_SOURCE_KINDS})["data"]]


def fork_job(window, node) -> object:
    """The kept fork-based mechanism, run directly: it has no interface in S1.5 and is not used by default."""
    from smoke_s1 import in_background
    request = build_request(window.project.prompt_inputs(node, True))
    return in_background(lambda: run_job(window.runtime, node.id, request, BUILD_SCHEMA, Event(), window.job_limits(),
                                         fork_from=(node.thread, node.cwd)), "The fork-based job did not finish", 240)


def composer(window):
    """S1.5: Suggest fields and Build prompt through the real runtime, each in a fresh private session that leaves
    nothing behind; then the kept fork-based mechanism: a retained, archived fork, hidden from the ordinary list,
    with the native conversation unchanged. Model results are classified, never asserted."""
    project = window.project
    project.fields = [Field("Constraints", "No network or tools."), Field("Scope", "Two players on one browser.")]
    node = window.create_node("Chess website", None, "Plan the chess website as short subtasks. Do not write code.")
    native_processes = len(window.terminals)
    window.select_tab("Prompt")
    job_outcome(window, node, window.suggest_fields_button, "fresh-suggest-fields")
    job_outcome(window, node, window.build_prompt_button, "fresh-build-prompt")
    assert not node.thread and len(window.terminals) == native_processes
    assert [f.name for f in project.fields] == ["Constraints", "Scope"] and node.fields == [], "a job added a field"
    assert listed(window, private_profile=True) == [] and listed(window) == [], "a drafting job left a session"
    emit("fresh-jobs-leave-nothing", private_sessions=0, native_sessions=0, fields_added=0)

    open_node(window, node)
    user, _ = input_turn(window, node, "CT_COMPOSER_SOURCE. Reply OK. No tools.")
    # CW: after a turn of its own, the request is the intent (the objective is not sent again).
    node.intent = "List the subtasks for validating chess moves. Do not write code."
    window.persist()
    with AppServer(window.runtime) as reader:
        before = reader.turns(node.thread)
    output = fork_job(window, node)
    cwd = composer_directory(node.id, user.turn)
    query = {"cwd": cwd, "archived": True, "sourceKinds": COMPOSER_SOURCE_KINDS, "limit": 2}
    with AppServer(window.runtime, meta_dir=cwd) as reader:
        branches = reader.call("thread/list", query)["data"]
        assert [row["id"] for row in branches] == [output.session], "the fork was not retained once, archived"
        assert not reader.call("thread/list", {**query, "archived": False})["data"], "the fork leaked into the list"
        assert reader.turns(node.thread) == before, "the fork-based job changed the native conversation"
    again = fork_job(window, node)
    assert again.session == output.session, "the retained fork was not reused"
    verdict = classify_build(output.text, output.output_tokens, output.limit, project.prompt_inputs(node, True))
    (STATE / "composer-verification.json").write_text(json.dumps({
        "node": node.id, "native": node.thread, "fork": output.session, "cutoff": user.turn,
        "native_turns": [t["id"] for t in before]}))
    emit("retained-composer-fork", mechanism=output.mechanism, reused=True, hidden_from_list=True,
         native_unchanged=True, classified=verdict.result, output_tokens=output.output_tokens)


def composer_restart(window):
    saved = json.loads((STATE / "composer-verification.json").read_text())
    node = window.project.nodes[saved["node"]]
    assert node.thread == saved["native"]
    output = fork_job(window, node)
    assert output.session == saved["fork"], "the retained fork was not reused after a restart"
    cwd = composer_directory(node.id, saved["cutoff"])
    with AppServer(window.runtime, meta_dir=cwd) as reader:
        archived = reader.call("thread/list", {"cwd": cwd, "archived": True, "limit": 2,
                                               "sourceKinds": COMPOSER_SOURCE_KINDS})["data"]
        assert [row["id"] for row in archived] == [saved["fork"]]
        assert [t["id"] for t in reader.turns(node.thread)] == saved["native_turns"]
    assert len(window.project.nodes) == 1
    emit("composer-restart", same_archived_fork=True, native_unchanged=True)


def hosted_startup(window):
    """Open the embedded TUI and a real restricted App Server thread in a fresh, signed-out profile."""
    from contexttree.composer import RESTRICTIONS, job_directory
    from contexttree.runtime import check_drafting_session

    assert window.runtime.description.kind == "hosted" and not window.project.nodes
    node = window.project.create("Hosted startup")
    window.choose(node.id)
    window.open_active(explicit=True)
    pane, xid = terminal(window, node)
    QtTest.QTest.qWait(800)
    assert pane.running() and window.x11.child(int(pane.winId())) == xid
    cwd = job_directory(node.id, new_id())
    with AppServer(window.runtime, restricted=True, private_profile=True, meta_dir=cwd, drafting=True) as server:
        reply = server.call("thread/start", {"cwd": cwd, "ephemeral": True, **RESTRICTIONS})
        check_drafting_session(reply, cwd, ephemeral=True, hosted=True)
        emit("hosted-ephemeral-thread", provider=reply["modelProvider"], model=reply["model"])


def start_smoke(app, window, mode: str):
    def run():
        try:
            if os.environ.get("CT_OWNED_TEST_DISPLAY") != os.environ["DISPLAY"]:
                raise AssertionError("Native input automation requires a fresh private Xvfb display")
            if mode == "--smoke-hosted":
                hosted_startup(window)
            elif mode == "--smoke-native":
                parent_and_research(window)
            elif mode == "--smoke-full":
                full(window)
            elif mode == "--smoke-restart":
                restart(window)
            elif mode == "--smoke-composer":
                composer(window)
            elif mode == "--smoke-composer-restart":
                composer_restart(window)
            elif mode in ("--smoke-s2", "--smoke-s2-restart", "--smoke-s2-nav", "--smoke-s2-update",
                          "--smoke-s2-update-restart"):
                import smoke_s2
                {"--smoke-s2": smoke_s2.s2, "--smoke-s2-restart": smoke_s2.s2_restart,
                 "--smoke-s2-nav": smoke_s2.s2_nav, "--smoke-s2-update": smoke_s2.s2_update,
                 "--smoke-s2-update-restart": smoke_s2.s2_update_restart}[mode](window)
            elif mode in ("--smoke-s2r", "--smoke-s2r-restart", "--smoke-s2r-hooks", "--smoke-s2r-review"):
                import smoke_s2r
                {"--smoke-s2r": smoke_s2r.s2r, "--smoke-s2r-restart": smoke_s2r.s2r_restart,
                 "--smoke-s2r-hooks": smoke_s2r.s2r_hooks, "--smoke-s2r-review": smoke_s2r.s2r_review}[mode](window)
            elif mode in ("--smoke-cw", "--smoke-cw-restart"):
                import smoke_cw
                {"--smoke-cw": smoke_cw.cw, "--smoke-cw-restart": smoke_cw.cw_restart}[mode](window)
            elif mode in ("--smoke-s1", "--smoke-s1-crash", "--smoke-s1-restart", "--smoke-wp6", "--smoke-model-pin"):
                import smoke_s1
                {"--smoke-s1": smoke_s1.s1, "--smoke-s1-crash": smoke_s1.s1_crash,
                 "--smoke-s1-restart": smoke_s1.s1_restart, "--smoke-wp6": smoke_s1.wp6,
                 "--smoke-model-pin": smoke_s1.model_pin}[mode](window)
            else:
                raise ValueError(f"Unknown test mode {mode}")
        except (AssertionError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
            traceback.print_exc()
            code = 1
        else:
            emit("smoke-pass", mode=mode)
            code = 0
        window.close()
        app.exit(code)

    QtCore.QTimer.singleShot(200, run)
