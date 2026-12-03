"""The "Signals and discovery" panel: one panel for this one purpose (S2, S2R).

It is the one place that quotes the native agent's own review screen and shows the hook commands verbatim, because
the person has to recognize them there. Install and Remove change only ContextTree's own entries; the person
trusts the hooks in the agent's own screen. A separate, optional consent allows task discovery with the exact task
guidance text shown here; consent is for that text's version and does not need the hooks.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

STATUS_TEXT = {
    "not_installed": "Not installed. ContextTree reads the agent's saved history on a timer, as before.",
    "waiting": "Installed, waiting for your review in a terminal. The agent asks each time a terminal starts, a "
               "few seconds after its prompt appears. Until you trust the hooks, nothing runs and ContextTree works "
               "as before. The agent keeps no record of a review you did not accept, so it asks again each time a "
               "terminal starts. Remove stops the question.",
    "active": "Active. The agent reports when a conversation starts, when you send a prompt and when a turn ends.",
    "changed": "Changed since you trusted them. The agent will ask you to review them again in a terminal; until "
               "then nothing runs. If ContextTree's own entries are out of date, Install updates them first.",
    "switched_off": "Switched off in the agent. Switch them on again in the agent's own hook list (/hooks) if you "
                    "want them; until then nothing runs.",
    "unknown": "Checking with the agent…",
}
SHORT = {"not_installed": "not installed", "waiting": "waiting for your review", "active": "active",
         "changed": "review needed again", "switched_off": "switched off in the agent", "unknown": "checking…"}


def text(value: str) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(value)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def heading(value: str) -> QtWidgets.QLabel:
    widget = text(value)
    font = widget.font()
    font.setBold(True)
    widget.setFont(font)
    return widget


class SignalsPanel(QtWidgets.QDialog):
    install_requested = QtCore.pyqtSignal()
    remove_requested = QtCore.pyqtSignal()
    consent_changed = QtCore.pyqtSignal(bool)

    def __init__(self, parent, provider: str, commands: tuple[str, ...], timeout: int, guidance_text: str,
                 reporter_version: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Signals and discovery")
        self.setMinimumWidth(620)
        outer = QtWidgets.QVBoxLayout(self)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        body = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        layout.addWidget(heading("Signals and discovery"))
        self.status = text("")
        self.status.setObjectName("signal-status")
        layout.addWidget(self.status)
        layout.addWidget(text(
            f"ContextTree can ask the {provider} agent to tell it when a conversation starts, when you send a prompt, "
            "and when a turn ends. This keeps the Timeline up to date and lets ContextTree know which conversation "
            "each terminal is showing."))
        layout.addWidget(heading("What gets installed"))
        layout.addWidget(text(f"Three hooks, in ContextTree's own {provider} profile only:"))
        self.commands = QtWidgets.QPlainTextEdit("\n".join(commands))
        self.commands.setReadOnly(True)
        self.commands.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.commands.setFixedHeight(self.commands.fontMetrics().lineSpacing() * 4 + 14)
        layout.addWidget(self.commands)
        layout.addWidget(text(
            "They report an event name, the conversation and turn identifiers, the folder, and the time. They do not "
            "record your prompts or the agent's answers, do not approve anything, and do not send anything to the "
            f"agent on their own. Each may run for at most {timeout} seconds; \"|| true\" makes sure that a failure "
            "never stops a turn."))
        self.reporter = text(f"Reporter version: {reporter_version}.")
        self.reporter.setObjectName("reporter-version")
        layout.addWidget(self.reporter)
        layout.addWidget(text(
            "When ContextTree is updated: if a new version changes what the hooks can do (what they read, where they "
            "write, what they print, or which events they handle), their command changes too, and the agent asks you "
            "to review them again; nothing new runs until you do. If the task guidance text changes, you are asked "
            "here again, not by the agent. Any other change asks nothing; the reporter version above tells them "
            "apart."))
        layout.addWidget(heading("What you will see next"))
        layout.addWidget(text(
            f"The next time a terminal starts, {provider} shows its own \"Hooks need review\" screen, a few seconds "
            "after its prompt appears. It says there that hooks can run outside the sandbox once trusted. Review the "
            "three hooks and decide there: \"Trust all and continue\", or \"Continue without trusting\" (it then "
            "asks again at the next start). ContextTree cannot trust them for you. Until you do, nothing runs and "
            "ContextTree works as before."))
        layout.addWidget(heading("Task discovery (optional)"))
        layout.addWidget(text(
            "In nodes where task discovery is on, ContextTree adds the short text below to your first prompt in a "
            "conversation, and again after a compaction. It asks the agent to answer normally when a request is "
            "clear, and to propose a few tasks first when a request is broad."))
        self.guidance = QtWidgets.QPlainTextEdit(guidance_text)
        self.guidance.setReadOnly(True)
        self.guidance.setObjectName("guidance-text")
        self.guidance.setFixedHeight(self.guidance.fontMetrics().lineSpacing() * 11 + 14)
        layout.addWidget(self.guidance)
        layout.addWidget(text(
            "It is added to prompts you prepare here, where you see it and can remove it. For prompts you type in the "
            "terminal, the hooks add it once signals are active. Tasks the agent proposes appear as cards. Nothing is "
            "forked, saved, or started unless you choose it. You do not need the hooks for this, and you can always "
            "read tasks from an answer yourself."))
        self.consent = QtWidgets.QCheckBox("Allow task discovery with this text")
        self.consent.setStyleSheet("QCheckBox { spacing: 8px; }")
        layout.addWidget(self.consent)
        self.consent_note = text("")
        self.consent_note.setObjectName("consent-note")
        layout.addWidget(self.consent_note)
        layout.addWidget(text("After you allow it, task discovery is on for new nodes; you can switch it off for any "
                              "node. If this text ever changes, you are asked again before the new text is used."))
        layout.addStretch(1)
        buttons = QtWidgets.QHBoxLayout()
        self.install_button = QtWidgets.QPushButton("Install")
        self.remove_button = QtWidgets.QPushButton("Remove")
        self.close_button = QtWidgets.QPushButton("Not now")
        self.install_button.clicked.connect(self.install_requested.emit)
        self.remove_button.clicked.connect(self.remove_requested.emit)
        self.close_button.clicked.connect(self.reject)
        self.consent.toggled.connect(self.consent_changed.emit)
        buttons.addWidget(self.install_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        buttons.addWidget(self.close_button)
        outer.addLayout(buttons)

    def show_state(self, state: str, installed: str, consent: str, detail: str = "") -> None:
        """``consent`` is "given" (for the text shown), "changed" (given for an earlier text) or "none"."""
        self.status.setText("Status: " + STATUS_TEXT.get(state, STATUS_TEXT["unknown"]) + (f" {detail}" if detail else ""))
        self.install_button.setEnabled(installed != "current")
        self.install_button.setText("Update" if installed == "other" else "Install")
        self.remove_button.setEnabled(installed != "none")
        self.close_button.setText("Close" if installed == "current" else "Not now")
        self.consent.blockSignals(True)
        self.consent.setChecked(consent == "given")
        self.consent.blockSignals(False)
        self.consent_note.setText("You allowed an earlier text. It is no longer added anywhere, and no automatic task "
                                  "cards are created, until you allow the text above." if consent == "changed" else "")
        self.consent_note.setVisible(consent == "changed")
