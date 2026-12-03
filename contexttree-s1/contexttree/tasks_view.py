"""The preview of "Read tasks from this answer" (S2R). It renders what the deterministic reader found and returns the
person's choice; nothing is created here, and nothing at all when the dialog is cancelled.

Titles and descriptions are shown as they will be recorded. They cannot be edited here: Fork task and Save task offer
them in their forms, where they can.
"""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from .tasks import MAX_TASKS, Choice, Item


def _label(text: str, *, bold: bool = False, muted: bool = False) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    if bold:
        font = widget.font()
        font.setBold(True)
        widget.setFont(font)
    if muted:
        widget.setStyleSheet("color: #5b6573;")
    return widget


class ReadTasksDialog(QtWidgets.QDialog):
    def __init__(self, parent, choices: list[Choice]):
        super().__init__(parent)
        self.setWindowTitle("Read tasks from this answer")
        self.setMinimumWidth(560)
        self.choices = choices
        self.checks: list[tuple[QtWidgets.QCheckBox, Item]] = []
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(_label("These are the tasks as they would appear on cards, in the agent's own words. Leave "
                                f"out any you do not want. At most {MAX_TASKS} task cards are created for an answer. "
                                "Nothing is created until you confirm."))
        self.list_choice = QtWidgets.QComboBox()
        if len(choices) > 1:
            layout.addWidget(_label("This answer has several lists. Choose the one that holds the tasks.", bold=True))
            self.list_choice.addItem("Choose a list…", None)
            for index, choice in enumerate(choices):
                self.list_choice.addItem(choice.label, index)
            layout.addWidget(self.list_choice)
        self.list_choice.currentIndexChanged.connect(self.show_choice)
        self.list_choice.setVisible(len(choices) > 1)
        self.note = _label("", muted=True)
        layout.addWidget(self.note)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setMinimumHeight(260)
        self.items = QtWidgets.QWidget()
        # A stretch, not an alignment, keeps the items at the top without squeezing their wrapped descriptions.
        outer = QtWidgets.QVBoxLayout(self.items)
        outer.setContentsMargins(0, 0, 0, 0)
        holder = QtWidgets.QWidget()
        self.items_layout = QtWidgets.QVBoxLayout(holder)
        outer.addWidget(holder)
        outer.addStretch(1)
        scroll.setWidget(self.items)
        layout.addWidget(scroll, 1)
        buttons = QtWidgets.QHBoxLayout()
        self.create_button = QtWidgets.QPushButton("Create task cards")
        self.cancel_button = QtWidgets.QPushButton("Cancel")
        self.create_button.clicked.connect(self.accept)
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.create_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        layout.addLayout(buttons)
        self.show_choice()

    def selected_choice(self) -> Choice | None:
        if len(self.choices) == 1:
            return self.choices[0]
        index = self.list_choice.currentData()
        return self.choices[index] if index is not None else None

    def show_choice(self, *_args) -> None:
        while self.items_layout.count():
            widget = self.items_layout.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.checks = []
        choice = self.selected_choice()
        self.note.setText(choice.note if choice else "")
        self.note.setVisible(bool(choice and choice.note))
        for position, item in enumerate(choice.items if choice else (), 1):
            box = QtWidgets.QFrame()
            box.setObjectName("preview-item")
            row = QtWidgets.QHBoxLayout(box)
            row.setContentsMargins(2, 2, 2, 2)
            check = QtWidgets.QCheckBox()
            check.setChecked(position <= MAX_TASKS)
            check.toggled.connect(self.update_button)
            row.addWidget(check, 0, QtCore.Qt.AlignTop)
            text = QtWidgets.QVBoxLayout()
            text.addWidget(_label(item.title or "(no title)", bold=True))
            text.addWidget(_label(item.description if item.description else "No description.",
                                  muted=not item.description))
            row.addLayout(text, 1)
            self.items_layout.addWidget(box)
            self.checks.append((check, item))
        self.update_button()

    def chosen(self) -> list[Item]:
        return [item for check, item in self.checks if check.isChecked()]

    def update_button(self, *_args) -> None:
        count = len(self.chosen())
        self.create_button.setText(f"Create {count} task card{'s' if count != 1 else ''}")
        self.create_button.setEnabled(1 <= count <= MAX_TASKS)
        if count > MAX_TASKS:
            self.create_button.setToolTip(f"Leave out tasks until at most {MAX_TASKS} are chosen.")
        else:
            self.create_button.setToolTip("")
