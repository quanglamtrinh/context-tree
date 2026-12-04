"""S2R native smoke (handoff S2R Section 10.2) on the pinned runtime, in disposable state, on a private Xvfb display.

Fixture keystrokes stand in for a person and are labelled in every event: prompts typed or pasted into terminals this
test started, the TUI command /compact, and decisions on the agent's own hook review screen, made only after the
agent's own complete hook listing showed exactly ContextTree's three hooks. No other native dialog is answered;
terminals run with the shell tool switched off, so no approval is requested. The lab model's answers are recorded,
not judged: when it gives no usable answer within the stated attempts, the check says so and does not fail.

Phases:
  --smoke-s2r          no hooks: the task guidance in a prepared prompt (check 2), an automatic task section from a
                       real answer (6), Read tasks on a real answer (7), Fork task and Save task from real cards (8),
                       whole-turn Fork, Save for later and Read tasks with task discovery off (9). CW: at most three
                       attempts per model-dependent check; fields on the parent node never reach a child's prepared
                       prompt; one look at the answer to a forked child's prepared first instruction.
  --smoke-s2r-restart  run twice: Start the saved task after a restart (CW: without the parent's fields); restarts and
                       reconciliation add nothing (8).
  --smoke-s2r-hooks    hooks installed and trusted: delivery through the hook (3); never both, including a change of
                       hook availability between preparing and sending (4).
  --smoke-s2r-review   on a state whose hooks were trusted at the starting commit: still active, no review (5).
"""
from __future__ import annotations

import copy
import json
import time

from PyQt5 import QtTest, QtWidgets

from contexttree import discovery, guidance, tasks
from contexttree.project import Field
from contexttree.runtime import SAVED_PROFILE, STATE
from smoke import capture, emit, ready, wait
from smoke_s1 import (FINISHED, answer_confirmations_yes, await_record, close_terminal, first_text, provider_turns,
                      save_from_card, fork_from_card, select, submit)
from smoke_s2 import REVIEW, applied_for, command, open_terminal, own_listing, exactly_ours, review, screen_text, \
    settled, status

VERIFY = STATE / "s2r-verification.json"
TEST1 = ("Create a modular web application for a rental car platform that includes user authentication, backend "
         "service integration, and frontend layout setup.")
TEST2 = ("I want to create a modular rental car website with user authentication, backend service integration, and a "
         "frontend layout.\n\nBefore implementation, help me understand how to divide this project into a few "
         "manageable tasks.\n\nBriefly explain each task and any important dependencies. Recommend which task to "
         "start with, then ask me how I would like to proceed.\n\nDo not implement anything yet. Keep your answer "
         "natural, concise, and directly related to the website.")
PLAN = ("I want to build a rental car website with user accounts, a booking backend, and a frontend. Before "
        "implementing anything, divide the project into a few tasks.")
# CW Section 7: a check that depends on what the lab model writes gets at most three attempts.
ATTEMPTS = 3
# CW Section 8.1, native check 2: fields on the parent node, none of which may reach a child's prepared prompt.
PARENT_FIELDS = (("CT_CW_PARENT_FIELD Parent requirement", "CT_CW_PARENT_VALUE Use the parent's own database only."),
                 ("CT_CW_PARENT_PROMPT_FIELD Format", "CT_CW_PARENT_PROMPT_VALUE Answer in a table."))


def grab(widget, name: str) -> None:
    """A picture of one widget as it is rendered (a dialog or a card), for the evidence."""
    QtTest.QTest.qWait(600)
    if not widget.grab().save(str(STATE / f"{name}.png")):
        raise RuntimeError(f"Could not save {name}.png")


def turn_messages(session: str, text: str) -> list[tuple[str, str]]:
    """(role, text) of the persisted messages of the last turn whose user message is exactly ``text``: that message
    and every message after it until the turn ended, from the agent's own session file."""
    path = next((SAVED_PROFILE / "codex" / "sessions").rglob(f"rollout-*{session}.jsonl"))
    rows, inside = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            payload = json.loads(line).get("payload") or {}
        except ValueError:
            continue
        if payload.get("type") == "message":
            body = "".join(p.get("text", "") for p in payload.get("content") or [])
            if payload.get("role") == "user" and body.rstrip() == text.rstrip():
                rows, inside = [], True
            if inside:
                rows.append((payload.get("role"), body))
        elif inside and payload.get("type") in ("task_complete", "turn_aborted"):
            inside = False
    return rows


def guidance_count(rows) -> int:
    return sum(body.count(guidance.TEXT) for _, body in rows)


def final_state(window, node, record, seconds: int = 90):
    """The turn's recorded state once it is final (an observed record becomes final after its grace period)."""
    def done():
        state = applied_for(window, node, record)
        return state if state is not None and not state.provisional else None
    return wait(done, f"No final recorded state for a turn of {node.title}", seconds)


def observed(window, node, predicate, reason: str, seconds: int = 90):
    """Wait for ``predicate``, asking for a read of the node's history now and then (not on every poll)."""
    last = [0.0]

    def probe():
        if time.monotonic() - last[0] > 2:
            window.observe(node)
            last[0] = time.monotonic()
        return predicate()
    return wait(probe, reason, seconds)


def evaluated(window, node, record, seconds: int = 90):
    final_state(window, node, record, seconds)
    return observed(window, node, lambda: (lambda s: s if s.evaluated is not None else None)(
        applied_for(window, node, record)), f"The turn of {node.title} was not evaluated", seconds)


def prepared_turn(window, node, description: str, seconds: int = 300):
    """Prepare a prompt in the Prompt tab, copy it (decided at the moment of copying), paste it into this node's
    terminal and send it. Returns the record, exactly what was copied, and the decision shown."""
    select(window, node)
    node.intent = description
    window.paint()
    window.assemble_manually()
    window.refresh_prompt()
    receipt = window.prepared(node)
    include, line = window.guidance_choice(node, receipt)
    assert window.guidance_line.text() == line
    window.copy_prepared()
    copied = QtWidgets.QApplication.clipboard().text()
    assert copied == receipt.copied == guidance.compose(receipt.text, include), "the preview is exactly what is copied"
    assert receipt.guidance == (guidance.VERSION if include else None)
    submit(window, node, copied, paste=True)
    record = await_record(window, node, lambda o, r: first_text(r).rstrip() == copied.rstrip() and
                          r.lifecycle in FINISHED, f"No finished turn for the prompt prepared in {node.title}", seconds)
    emit("s2r-prepared-turn", node=node.title, guidance_included=include, line=line, fixture_keystrokes=True,
         pasted=True)
    return record, copied, include, line


def typed_turn(window, node, text: str, seconds: int = 300):
    submit(window, node, text, paste="\n" in text)
    return await_record(window, node, lambda o, r: first_text(r).rstrip() == text.rstrip() and r.lifecycle in FINISHED,
                        f"No finished turn in {node.title}", seconds)


def new_node(window, title: str, *, discovery_on: bool):
    node = window.create_node(title, None)
    select(window, node)
    window.discovery_check.setChecked(discovery_on)
    assert node.discovery == discovery_on
    open_terminal(window, node)
    ready(window, node)
    return node


def task_card(window, node, record, position: int):
    select(window, node)
    window.select_tab("Timeline")
    window.refresh_timeline()
    card = wait(lambda: window.timeline.card(record.id), "No card for the turn with tasks", 20)
    return card, next(c for c in card.suggestion_cards.values() if c.suggestion.position == position)


def no_parent_field(text: str) -> bool:
    return not any(part in text for pair in PARENT_FIELDS for part in pair)


def child_look(window, child, task) -> dict:
    """CW Section 3.1, one look: the forked child's prepared first instruction, copied as the product prepares it and
    sent in the child's own terminal. The answer is recorded, not judged."""
    open_terminal(window, child)
    ready(window, child)
    select(window, child)
    window.refresh_prompt()
    receipt = window.prepared(child)
    include, line = window.guidance_choice(child, receipt)
    window.copy_prepared()
    copied = QtWidgets.QApplication.clipboard().text()
    assert copied == receipt.copied and no_parent_field(copied)
    submit(window, child, copied, paste=True)
    record = await_record(window, child, lambda o, r: first_text(r).rstrip() == copied.rstrip() and
                          r.lifecycle in FINISHED, f"No finished turn in {child.title}", 300)
    state = evaluated(window, child, record)
    close_terminal(window, child)
    look = {"task": task.title, "description": task.description, "guidance_included": include, "line": line,
            "sent": copied, "answer": record.agent_result.text if record.agent_result else "",
            "lifecycle": record.lifecycle, "cards": len(discovery.for_record(window.project, record.id)),
            "evaluated": state.evaluated}
    emit("cw-child-look", fixture_keystrokes=True, pasted=True, **look)
    return look


# --smoke-s2r: no hooks -------------------------------------------------------------------------------------------
def s2r(window):
    answer_confirmations_yes(window)
    project = window.project
    assert window.signal_state == "not_installed", "this phase runs without hooks"
    window.open_signals_panel()
    window.signals_panel.consent.click()
    grab(window.signals_panel, "s2r-consent")
    window.signals_panel.close()
    assert project.consent_state() == "given"
    results: dict = {}

    # Check 2: the task guidance in a prepared prompt, with hooks not installed -----------------------------------
    node = new_node(window, "S2R Prepared", discovery_on=True)
    record, copied, include, line = prepared_turn(window, node, "CT_S2R_PREPARED Explain in two sentences what a "
                                                                "rental car platform is.")
    assert include and line == "Task guidance is the last part of this prompt."
    rows = turn_messages(node.thread, copied)
    assert rows and rows[0] == ("user", copied) and copied.endswith(guidance.TEXT), rows[:1]
    assert guidance_count(rows) == 1, "the guidance reached the model once, inside the user's message"
    assert not [r for r in rows[1:] if r[0] == "developer" and guidance.TEXT in r[1]], "nothing was added beside it"
    state = final_state(window, node, record)
    assert (state.source, state.effect, state.prompt_delivered, state.hook_delivered) == \
        ("observed", True, guidance.VERSION, None), state
    receipt = project.current(node)
    observed(window, node, lambda: receipt.state == "Observed", "The copied prompt was not observed", 60)
    assert not discovery.needs_guidance(project, node.session.key)
    window.show_turn_details(node.id, record.id)
    details = window.timeline.details_text.toPlainText()
    assert "Task guidance: delivered as the final part of your prompt" in details, details
    emit("s2r-prepared-delivery", guidance_in_user_message=1, beside_it=0, in_effect=True, recorded_from="observed",
         delivered="prompt", receipt=receipt.state)
    second, copied2, include2, line2 = prepared_turn(window, node, "CT_S2R_PREPARED_TWO Reply with one short "
                                                                   "sentence about car insurance.")
    assert not include2 and line2 == "This conversation already has the task guidance."
    assert guidance_count(turn_messages(node.thread, copied2)) == 0
    emit("s2r-prepared-second", guidance_included=False, reason=line2)
    close_terminal(window, node)

    # Check 6: an automatic task section from a real answer (task discovery in effect, guidance in the prompt) -----
    attempts, found = [], None
    for attempt in range(1, ATTEMPTS + 1):
        holder = new_node(window, f"S2R Plan {attempt}", discovery_on=True)
        record, copied, include, _ = prepared_turn(window, holder, PLAN)
        state = evaluated(window, holder, record)
        made = discovery.for_record(project, record.id)
        attempts.append({"attempt": attempt, "guidance_included": include, "in_effect": state.effect,
                         "evaluated": state.evaluated, "detail": state.detail, "cards": len(made),
                         "lifecycle": record.lifecycle,
                         "answer": (record.agent_result.text if record.agent_result else "")[:1200]})
        emit("s2r-section-attempt", **{k: v for k, v in attempts[-1].items() if k != "answer"})
        close_terminal(window, holder)
        if state.evaluated == "valid" and made:
            found = (holder, record, made)
            break
    results["section_attempts"] = attempts
    if found:
        holder, record, made = found
        _, card = task_card(window, holder, record, 1)
        grab(window.timeline.card(record.id), "s2r-real-task-section")
        texts = [w.text() for w in window.timeline.card(record.id).findChildren(QtWidgets.QLabel)]
        assert record.agent_result.text in texts, "the answer is shown in full"
        assert card.caption.text() == f"Task 1 of {len(made)} · proposed by the agent"
        results["section"] = {"node": holder.id, "record": record.id, "tasks": [s.id for s in made]}
    emit("s2r-real-task-section", attempts=len(attempts), valid=bool(found), cards=len(found[2]) if found else 0,
         note=None if found else "No valid task section in ten attempts; Section 10.1 covers recognition.")

    # Check 7: Read tasks on a real answer, task discovery off and no hooks ----------------------------------------
    read_attempts, readable, chosen = [], [], None
    for attempt in range(1, ATTEMPTS + 1):
        holder = new_node(window, f"S2R Read {attempt}", discovery_on=False)
        record = typed_turn(window, holder, TEST2)
        answer = record.agent_result.text if record.agent_result else ""
        choices = tasks.lists(answer, shortened=bool(record.agent_result and record.agent_result.truncated))
        state = evaluated(window, holder, record)
        read_attempts.append({"attempt": attempt, "in_effect": state.effect, "lifecycle": record.lifecycle,
                              "lists": [len(c.items) for c in choices], "answer": answer[:1500]})
        emit("s2r-read-attempt", **{k: v for k, v in read_attempts[-1].items() if k != "answer"})
        close_terminal(window, holder)
        if choices:
            readable.append((holder, record, choices))
            if any(len(c.items) >= 3 for c in choices):
                chosen = readable[-1]
                break
    results["read_attempts"] = read_attempts
    if not readable:
        emit("s2r-read-tasks", attempts=len(read_attempts), read=False,
             note="No answer with a list in ten attempts; Section 10.1 covers Read tasks.")
    for holder, record, choices in ([chosen] if chosen else readable[-1:]):
        select(window, holder)
        window.select_tab("Timeline")
        window.refresh_timeline()
        card = wait(lambda: window.timeline.card(record.id), "No card for the read turn", 20)
        assert card.read_button is not None, "Read tasks is offered with discovery off and no hooks"
        card.read_button.click()
        dialog = wait(lambda: window.read_dialog, "The preview did not open", 10)
        if len(choices) > 1:
            index = next(i for i, c in enumerate(choices) if len(c.items) == max(len(c.items) for c in choices))
            dialog.list_choice.setCurrentIndex(index + 1)
        preview = [(item.title, item.description) for check, item in dialog.checks if check.isChecked()]
        grab(dialog, "s2r-read-preview")
        assert project.task_suggestions == [] or all(s.record != record.id for s in project.task_suggestions), \
            "nothing is created before confirming"
        dialog.create_button.click()
        made = wait(lambda: discovery.for_record(project, record.id), "No task cards were created", 10)
        assert [(s.title, s.description, s.origin) for s in made] == [(t, d, "read") for t, d in preview]
        results["read"] = {"node": holder.id, "record": record.id, "tasks": [s.id for s in made],
                           "attempt": read_attempts.index(next(a for a in read_attempts if a["lists"])) + 1}
        window.refresh_timeline()
        grab(wait(lambda: window.timeline.card(record.id), "No card for the read turn", 20), "s2r-read-cards")
        emit("s2r-read-tasks", attempts=len(read_attempts), read=True, cards=len(made),
             titles=[s.title for s in made], first_readable_attempt=results["read"]["attempt"])

    # Check 8: Fork task (the second) and Save task (the third) from real cards -----------------------------------
    source = results.get("read") if results.get("read") and len(results["read"]["tasks"]) >= 3 else None
    if source is None and results.get("section") and len(results["section"]["tasks"]) >= 3:
        source = results["section"]
    if source is None:
        emit("s2r-real-task-actions", done=False, note="No real answer gave three task cards; Section 10.1 covers "
                                                       "Fork task, Save task and Start.")
    else:
        holder, record = project.nodes[source["node"]], window.ledger.records[source["record"]]
        holder.fields = [Field(*PARENT_FIELDS[0])]
        holder.prompt_fields = [Field(*PARENT_FIELDS[1])]
        window.persist()
        parent_fields = copy.deepcopy((holder.fields, holder.prompt_fields))
        before = provider_turns(window, holder.thread)
        card, second = task_card(window, holder, record, 2)
        second.fork_button.click()
        task = window.suggestion(second.suggestion.id)
        assert (card.form_title.text(), card.form_description.toPlainText()) == (task.title[:100], task.description)
        card.form_submit.click()
        child = wait(lambda: project.nodes.get(task.node) if task.node else None, "No child from Fork task", 120)
        assert child.thread and child.title == task.title[:100] and child.origin.suggestion == task.id
        assert child.origin.boundary["anchor"] == record.anchor and child.parent == holder.id
        assert provider_turns(window, holder.thread) == before, "the parent's history is unchanged"
        inherited = provider_turns(window, child.thread)
        assert [t for t, _ in inherited] == [t for t, _ in before][:len(inherited)] and \
            inherited[-1][0] == record.anchor, "the child ends at the source turn: nothing was sent"
        assert child.ready.case == "fork" and project.current(child).state == "Prepared"
        assert child.intent.startswith(task.title) and child.objective == (task.description or child.title)
        assert no_parent_field(project.current(child).text), "a field of the parent reached the child's prompt"
        assert (holder.fields, holder.prompt_fields) == parent_fields, "the parent's fields are unchanged"
        card, third = task_card(window, holder, record, 3)
        third.save_button.click()
        card.form_submit.click()
        saved = window.suggestion(third.suggestion.id)
        item = wait(lambda: project.item(saved.item) if saved.item else None, "No saved task", 10)
        assert (item.origin, item.suggestion, item.boundary["anchor"], item.state) == \
            ("task", saved.id, record.anchor, "saved")
        results.update({"child": child.id, "forked": task.id, "item": item.id, "saved": saved.id,
                        "source": source})
        emit("s2r-real-task-actions", done=True, forked=task.title, child_bound=True, boundary="source turn",
             parent_unchanged=True, sent=False, saved=saved.title, fork_at_save=False,
             parent_fields_in_child_prompt=False)
        results["child_look"] = child_look(window, child, task)

    # Check 9: whole-turn Fork and Save for later, with task discovery off and no hooks ---------------------------
    holder = new_node(window, "S2R Manual", discovery_on=False)
    record = typed_turn(window, holder, "CT_S2R_MANUAL Reply with exactly: manual. No tools.")
    close_terminal(window, holder)
    fork_from_card(window, holder, record, "S2R Manual fork")
    fork = wait(lambda: next((n for n in project.nodes.values() if n.title == "S2R Manual fork" and n.thread), None),
                "The whole-turn fork was not created", 120)
    item = save_from_card(window, holder, record, "S2R Manual saved")
    assert fork.origin.suggestion is None and item.origin == "from_turn"
    emit("s2r-manual-actions", fork=True, save_for_later=True, read_tasks=bool(readable), discovery="off",
         hooks="not installed")
    results.update({"nodes": len(project.nodes), "tasks": len(project.task_suggestions),
                    "backlog": len(project.backlog), "applied": len(project.applied)})
    VERIFY.write_text(json.dumps(results))
    capture(int(window.winId()), "s2r-end")


# --smoke-s2r-restart ---------------------------------------------------------------------------------------------
def s2r_restart(window):
    answer_confirmations_yes(window)
    project = window.project
    saved = json.loads(VERIFY.read_text())
    restart = int(saved.get("restarts", 0)) + 1
    counts = (len(project.nodes), len(project.task_suggestions), len(project.backlog))
    expected = (saved["nodes"] + (1 if restart > 1 and saved.get("item") else 0), saved["tasks"], saved["backlog"])
    assert counts == expected, (counts, expected)
    for _ in range(3):
        for node in project.nodes.values():
            if node.session and not node.archived:
                window.observe(node)
                wait(lambda: node.id not in window.inflight, "No reconciliation round", 60)
    assert len(project.task_suggestions) == saved["tasks"], "repeated reconciliation created a duplicate"
    started = None
    if saved.get("item"):
        item = project.item(saved["item"])
        task = window.suggestion(saved["saved"])
        if restart == 1:
            assert item.state == "saved"
            window.show_backlog(item.id)
            window.backlog_start(item.id)
            started = wait(lambda: project.nodes.get(item.node) if item.node else None, "Start created no child", 120)
            assert started.thread and started.origin.suggestion == task.id and \
                started.origin.boundary["anchor"] == item.boundary["anchor"]
            assert started.intent.startswith(task.title) and "This task was saved for later on" in started.intent
            assert no_parent_field(project.current(started).text), "a field of the parent reached the child's prompt"
            assert task.state == "saved" and item.state == "started"
            saved["started"] = started.id
        else:
            assert item.state == "started" and project.nodes[saved["started"]].thread
            assert sum(1 for n in project.nodes.values() if n.origin.suggestion == task.id) == 1, "no duplicate child"
    saved["restarts"] = restart
    VERIFY.write_text(json.dumps(saved))
    emit("s2r-restart", restart=restart, tasks=len(project.task_suggestions), duplicates=0,
         started=started.title if started else None)


# --smoke-s2r-hooks: hooks installed and trusted on the agent's own screen ----------------------------------------
def s2r_hooks(window):
    answer_confirmations_yes(window)
    project = window.project
    window.open_signals_panel()
    panel = window.signals_panel
    panel.consent.click()
    panel.install_button.click()
    status(window, "waiting")
    panel.close()
    assert project.consent_state() == "given"
    first = window.create_node("S2R Hook first", None)
    assert first.discovery
    open_terminal(window, first)
    review(window, first, "trust")
    ready(window, first)
    status(window, "active")

    # Check 3: delivery through the hook --------------------------------------------------------------------------
    one = "CT_S2R_HOOK_ONE Reply with exactly: one. No tools."
    record = typed_turn(window, first, one)
    rows = turn_messages(first.thread, one)
    assert rows[0] == ("user", one) and rows[1] == ("developer", guidance.TEXT), rows[:2]
    assert guidance_count(rows) == 1
    state = final_state(window, first, record)
    assert (state.source, state.effect, state.hook_delivered) == ("signal", True, guidance.VERSION), state
    two = "CT_S2R_HOOK_TWO Reply with exactly: two. No tools."
    record = typed_turn(window, first, two)
    assert guidance_count(turn_messages(first.thread, two)) == 0, "a later prompt gets nothing"
    state = final_state(window, first, record)
    assert (state.effect, state.added, state.reason) == (True, "none", "no_text"), state
    settled(first.thread, "CT_S2R_HOOK_TWO")
    command(window, first, "/compact")
    await_record(window, first, lambda o, r: r.kind == "compaction" and r.lifecycle in FINISHED,
                 "No finished compaction turn", 300)
    policy_file = window.signals.policy_dir(window.terminal_ids[first.id]) / "policy.json"
    wait(lambda: json.loads(policy_file.read_text())["next"].get(first.thread) == "full",
         "The policy does not schedule the guidance after the compaction", 60)
    ready(window, first)
    after = "CT_S2R_HOOK_COMPACTED Reply with exactly: compacted. No tools."
    typed_turn(window, first, after)
    rows = turn_messages(first.thread, after)
    assert rows[1] == ("developer", guidance.TEXT) and guidance_count(rows) == 1, rows[:2]
    close_terminal(window, first)
    off = window.create_node("S2R Hook off", None)
    select(window, off)
    window.discovery_check.setChecked(False)
    open_terminal(window, off)
    ready(window, off)
    text = "CT_S2R_HOOK_OFF Reply with exactly: off. No tools."
    record = typed_turn(window, off, text)
    assert guidance_count(turn_messages(off.thread, text)) == 0
    state = final_state(window, off, record)
    assert (state.source, state.effect, state.reason) == ("signal", False, "off"), state
    close_terminal(window, off)
    emit("s2r-hook-delivery", first="separate message after the unchanged user message", later="nothing",
         after_compaction="again", discovery_off="nothing")

    # Check 4: never both ------------------------------------------------------------------------------------------
    hooked = window.create_node("S2R Never both hook", None)
    open_terminal(window, hooked)
    ready(window, hooked)
    record, copied, include, line = prepared_turn(window, hooked, "CT_S2R_BOTH_HOOK Reply with one short sentence "
                                                                  "about rental cars.")
    assert not include and line == "Task guidance will be added by the hook when you send this prompt."
    rows = turn_messages(hooked.thread, copied)
    assert rows[0] == ("user", copied) and rows[1] == ("developer", guidance.TEXT) and guidance_count(rows) == 1
    close_terminal(window, hooked)
    emit("s2r-never-both", case="the hook delivers; the prepared prompt carries nothing", guidance_count=1)
    # Hook availability changes between preparing and sending: removed while the prompt is prepared and copied
    # (so the prompt carries the guidance), installed again before it is sent (so the hook could add it).
    window.remove_signals()
    status(window, "not_installed")
    changed = window.create_node("S2R Never both change", None)
    select(window, changed)
    changed.intent = "CT_S2R_BOTH_CHANGE Reply with one short sentence about booking systems."
    window.paint()
    window.assemble_manually()
    window.refresh_prompt()
    receipt = window.prepared(changed)
    window.copy_prepared()
    copied = QtWidgets.QApplication.clipboard().text()
    assert copied == guidance.compose(receipt.text, True) and changed.guidance_copied is not None
    window.install_signals()
    status(window, "active")
    open_terminal(window, changed)
    for _ in range(10):
        if REVIEW in screen_text(window, changed, "s2r-reinstalled"):
            review(window, changed, "trust")
            break
        QtTest.QTest.qWait(600)
    ready(window, changed)
    submit(window, changed, copied, paste=True)
    record = await_record(window, changed, lambda o, r: first_text(r).rstrip() == copied.rstrip() and
                          r.lifecycle in FINISHED, "No finished turn for the copied prompt", 300)
    rows = turn_messages(changed.thread, copied)
    assert rows[0] == ("user", copied) and guidance_count(rows) == 1, "exactly once: in the prompt, not by the hook"
    assert not [r for r in rows[1:] if r[0] == "developer"], rows
    state = final_state(window, changed, record)
    assert (state.source, state.effect, state.added, state.reason, state.prompt_delivered) == \
        ("signal", True, "none", "no_text", guidance.VERSION), state
    assert changed.guidance_copied is None, "the hold ended with that prompt"
    close_terminal(window, changed)
    emit("s2r-never-both", case="hooks became available after the prompt was copied with the guidance",
         guidance_count=1, hook_added=False)
    capture(int(window.winId()), "s2r-hooks-end")


# --smoke-s2r-review: a state whose hooks were trusted at the starting commit ---------------------------------------
def s2r_review(window):
    answer_confirmations_yes(window)
    project = window.project
    rows = own_listing(window)
    assert exactly_ours(rows) and {h["trustStatus"] for h in rows} == {"trusted"}, rows
    status(window, "active")
    assert project.consent_state() == "changed", "consent for the S2 instruction does not carry over"
    node = next(n for n in project.nodes.values() if n.title == "S2 Discovery")
    signals = len(window.signals.processed)
    open_terminal(window, node)
    for _ in range(16):
        assert REVIEW not in screen_text(window, node, "s2r-review-terminal"), "the agent asked for review again"
        QtTest.QTest.qWait(500)
    ready(window, node)
    text = "CT_S2R_REVIEW Reply with exactly: reviewed. No tools."
    record = typed_turn(window, node, text)
    wait(lambda: len(window.signals.processed) > signals, "The reporter did not run", 30)
    state = final_state(window, node, record)
    assert (state.source, state.effect, state.reason) == ("signal", False, "consent_changed"), state
    assert guidance_count(turn_messages(node.thread, text)) == 0
    close_terminal(window, node)
    emit("s2r-no-new-review", status=window.signal_state, review_screen=False, reporter_ran=True,
         consent="needed again for the new text", added="nothing")
