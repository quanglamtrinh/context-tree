import tempfile
import time
import unittest
from collections import deque
from pathlib import Path
from threading import Event
from types import SimpleNamespace

from contexttree.composer import composer_directory
from contexttree.project import Field, Project, load, new_id, save
from contexttree.prompting import SUGGEST_SCHEMA
from contexttree.runtime import AppServer, RuntimeFailure


THREAD, TURN = new_id(), new_id()
# Shape of the INV-1 composer run: pretty-printed JSON cut off at the generation limit.
TRUNCATED = ('{\n  "fields": [\n    {\n      "name": "Objective",\n      "value": "Create a free chess site."\n'
             '    },\n    {\n      "name": "Scope",\n      "value": "Outline the scope of the project, including the main')


class ScriptedServer(AppServer):
    """Replays App Server messages for one draft turn. Starts no process and no model."""

    def __init__(self, messages):
        self.runtime = SimpleNamespace(closed=Event())
        self.events = deque()
        self.script = deque(messages)
        self.calls = []

    def call(self, method, params, timeout=12):
        self.calls.append(method)
        return {"turn": {"id": TURN}} if method == "turn/start" else {}

    def receive(self, deadline, cancel=None):
        if not self.script:
            raise TimeoutError("No more scripted messages.")
        return self.script.popleft()


def agent_text(text):
    return {"method": "item/completed", "params": {"threadId": THREAD, "turnId": TURN,
                                                   "item": {"type": "agentMessage", "id": "msg_1", "text": text}}}


def turn_completed(status="completed"):
    return {"method": "turn/completed", "params": {"threadId": THREAD, "turn": {"id": TURN, "status": status}}}


def draft(server):
    return server.draft_json(THREAD, "Suggest fields.", SUGGEST_SCHEMA, time.monotonic() + 5, Event())


class ComposerTest(unittest.TestCase):
    def test_prepared_prompt_preserves_the_contract_and_survives_reload(self):
        # S1.5: the prepared text is Assemble's (handoff 2.4), not "Title:/Task:" plus a model paragraph under an
        # internal label; the AI path is covered by the Build tests. CW: no field is inherited, and a project default
        # is used only when it was added; the reload check is unchanged.
        project = Project(fields=[Field("Scope", "Local two-player chess"), Field("Tone", "Concise")])
        parent = project.create("Chess site")
        parent.fields.append(Field("Requirements", "Support promotion."))
        child = project.create("Move validation", parent.id, "Plan the legal move checks.")
        child.prompt_fields = [Field("Tone", "Technical"), Field("Format", "Numbered subtasks")]
        receipt = project.prepare_receipt(child, started=False)
        self.assertEqual(receipt.text, "Plan the legal move checks.\n\nRequirements:\n- Tone: Technical\n"
                                       "- Format: Numbered subtasks")
        for excluded in ("Support promotion", "Local two-player chess", "Concise", "Move validation"):
            self.assertNotIn(excluded, receipt.text, "CW: no ancestor field, no default not added, no title")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "project.json"
            save(path, project)
            restored = load(path)
        restored_child = restored.nodes[child.id]
        self.assertEqual(restored.prepared_receipt(restored_child, False), receipt)
        restored.fields.append(Field("Acceptance", "Include checks for invalid moves."))
        self.assertEqual(restored.prepared_receipt(restored_child, False), receipt, "a new default is not an input")
        restored_child.prompt_fields.append(Field("Acceptance", "Include checks for invalid moves."))
        self.assertIsNone(restored.prepared_receipt(restored_child, False))

    def test_paths_distinguish_node_and_completed_boundary(self):
        node, cutoff = new_id(), new_id()
        self.assertEqual(composer_directory(node, None), f"/meta/{node}/fresh")
        self.assertEqual(composer_directory(node, cutoff), f"/meta/{node}/{cutoff}")
        self.assertNotEqual(composer_directory(node, cutoff), composer_directory(new_id(), cutoff))


class ComposerContractTest(unittest.TestCase):
    """Deterministic contract for draft outcomes (S1 WP0). Model output here is fixture data."""

    def test_valid_draft_output_is_returned(self):
        server = ScriptedServer([agent_text('{"fields":[{"name":"Risks","value":"List two"}]}'), turn_completed()])
        record, _ = draft(server)
        self.assertEqual(record, {"fields": [{"name": "Risks", "value": "List two"}]})
        self.assertEqual(server.calls, ["turn/start"])

    def test_truncated_model_output_is_an_explicit_error(self):
        server = ScriptedServer([agent_text(TRUNCATED), turn_completed()])
        with self.assertRaisesRegex(RuntimeFailure, "stopped before the JSON was complete"):
            draft(server)
        self.assertEqual(server.calls, ["turn/start"], "A completed turn must not be interrupted")

    def test_invalid_model_output_is_an_explicit_error(self):
        for text, reason in (("Sure, here are fields: Objective and Goal.", "valid draft JSON"),
                             ('{"fields": [] } trailing words}', "valid draft JSON"),
                             ('["Objective", "Goal"]', "structured draft")):
            with self.subTest(text=text), self.assertRaisesRegex(RuntimeFailure, reason):
                draft(ScriptedServer([agent_text(text), turn_completed()]))
        # S1.5: the S1 decoder's cases are covered by classify_build and classify_suggest (test_build, test_suggest).

    def test_tool_attempt_is_refused_and_the_turn_interrupted(self):
        tool = {"method": "item/started", "params": {"threadId": THREAD, "turnId": TURN,
                                                     "item": {"type": "commandExecution", "id": "c1"}}}
        server = ScriptedServer([tool])
        with self.assertRaisesRegex(RuntimeFailure, "attempted a tool"):
            draft(server)
        self.assertEqual(server.calls, ["turn/start", "turn/interrupt"])


if __name__ == "__main__":
    unittest.main()
