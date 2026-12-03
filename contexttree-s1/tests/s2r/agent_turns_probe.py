"""S2R WP8 native check (priority 2): the Timeline of a real conversation whose turns the agent started by itself.

Runs inside tests/s2r/ns-run.sh on the WP1 diagnosis state (.smoke-s2r-goals), Qt offscreen, without a terminal and
without the model. The conversation in which the diagnosis set a goal with /goal (eight turns the provider started on
its own, seven with an answer, the last interrupted) is bound to a new node, and ContextTree's own reconciliation reads
it through the provider's turn listing (read-only). The Timeline is then rendered and inspected. Nothing is sent, no
terminal is opened, nothing reads or changes a goal.
Usage (inside the namespace): agent_turns_probe.py <session id> <folder of the session>
"""
from __future__ import annotations

import json
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, "/app")

from PyQt5 import QtWidgets  # noqa: E402

from contexttree import ui  # noqa: E402
from contexttree.ledger import Ledger  # noqa: E402
from contexttree.project import Project  # noqa: E402
from contexttree.runtime import STATE, Runtime  # noqa: E402
from contexttree.timeline import AGENT_INITIATED  # noqa: E402

OUT = STATE / "probe"


class NoX11:
    def child(self, parent):
        return None

    def resize(self, *args):
        pass

    def focus(self, *args):
        pass

    def close(self):
        pass


def main() -> int:
    session, cwd = sys.argv[1], sys.argv[2]
    app = QtWidgets.QApplication(["agent-turns-probe"])
    ui.X11 = NoX11
    runtime = Runtime()  # not started: reading persisted history needs no model
    project = Project()
    node = project.create("Goal conversation from the diagnosis")
    project.bind(node, session, cwd)
    project.selected = None  # never open a terminal on it
    window = ui.Workspace(runtime, project, Ledger())
    end = time.monotonic() + 120
    while time.monotonic() < end:
        app.processEvents()
        history = window.ledger.history(node.session.key)
        if history is not None and history.read_state == "complete" and not window.inflight:
            break
        time.sleep(0.05)
    model = window.timeline_model(node)
    window.timeline.resize(700, 2400)
    window.timeline.show_model(model)
    app.processEvents()
    timeline = window.timeline
    rows = []
    for row in model.rows:
        card = timeline.card(row.record.id)
        labels = [w.text() for w in card.findChildren(QtWidgets.QLabel)] if card else []
        rows.append({"ordinal": row.occurrence.ordinal, "kind": row.record.kind, "lifecycle": row.record.lifecycle,
                     "user_message": bool(row.record.user_messages), "answer": bool(row.record.agent_result),
                     "card": card is not None, "caption": AGENT_INITIATED in labels,
                     "answer_shown": bool(row.record.agent_result) and row.record.agent_result.text in labels,
                     "grouped": row.record.id in timeline.quiet_members,
                     "outline": timeline.outline_text(row)})
    toggles = [t.text() for t in timeline.quiet_toggles.values()]
    OUT.mkdir(parents=True, exist_ok=True)
    timeline.container.grab().save(str(OUT / "agent-initiated-timeline.png"))
    result = {"session": session, "rows": rows, "group_toggles": toggles,
              "other_activity_shown": any("Other activity" in str(r) for r in rows),
              "read": window.ledger.history(node.session.key).read_state}
    (OUT / "agent-turns.json").write_text(json.dumps(result, indent=1))
    print(json.dumps({"event": "agent-turns", "turns": len(rows), "answers_shown": sum(r["answer_shown"] for r in rows),
                      "captions": sum(r["caption"] for r in rows), "grouped": sum(r["grouped"] for r in rows),
                      "toggles": toggles}), flush=True)
    window.closing = True
    window.timer.stop()
    window.signal_timer.stop()
    window.reconciler.close()
    window.executor.shutdown(wait=True)
    window.reader.shutdown(wait=True)
    ok = rows and all(r["answer_shown"] and r["caption"] for r in rows if r["answer"] and not r["user_message"]) \
        and all(r["grouped"] for r in rows if not r["answer"] and not r["user_message"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
