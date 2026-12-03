"""Hosted inference actions show their destination and retain explicit checkpoint permissions."""
import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5 import QtWidgets

from contexttree import ui
from contexttree.project import Project, Source, new_id


APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class HostedUiTest(unittest.TestCase):
    def test_hosted_actions_and_checkpoint_permissions(self):
        description = SimpleNamespace(kind="hosted", provider="Codex", summary="Hosted model",
                                      quality_note="", job_output_tokens=None, job_seconds=180)
        runtime = SimpleNamespace(description=description, closed=Event(), close=lambda: None)
        project = Project()
        with tempfile.TemporaryDirectory() as work, mock.patch.object(ui, "STATE", Path(work)), \
                mock.patch.object(ui, "X11"):
            window = ui.Workspace(runtime, project)
            try:
                self.assertIn("hosted", window.build_prompt_button.text())
                self.assertIn("hosted", window.suggest_fields_button.text())
                self.assertIn("hosted", window.on_completion.text())
                self.assertFalse(window.enable_intelligence.isChecked())
                self.assertFalse(window.allow_usage.isChecked())
                labels = " ".join(w.text() for w in window.findChildren(QtWidgets.QLabel))
                self.assertIn("conversation history through the selected turn", labels)
                self.assertIn("Account usage applies", labels)
                self.assertNotIn("no automatic retries or hosted fees", labels)

                node = project.create("Design review")
                thread = new_id()
                project.bind(node, thread)
                source = Source(thread, new_id(), new_id(), "assistant", "A checkpoint source")
                window.composer_pending = (node.id, "build")
                self.assertIn("hosted model", window.job_status(node))
                self.assertIsNone(window.job_limits().output_tokens)
                window.composer_pending = None
                window.enable_intelligence.setChecked(True)
                with mock.patch.object(window, "submit") as submit:
                    self.assertIsNone(window.start_checkpoint_job(node, source))
                    submit.assert_not_called()
                    self.assertIn("allow account usage", window.statusBar().currentMessage())
                    window.allow_usage.setChecked(True)
                    self.assertIsNotNone(window.start_checkpoint_job(node, source))
                    submit.assert_called_once()
            finally:
                window.close()


if __name__ == "__main__":
    unittest.main()
