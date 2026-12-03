"""The Update parent dialog (S2 priority 2): text written by the person, optional references, optional "replaces".
Provider-neutral; no model is involved and nothing is sent anywhere."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from .updates import Reference

NOTE = ("The update appears in the parent's Timeline. It starts nothing there and is not sent to the parent's agent; "
        "in the parent you can choose to use it in the next prompt.")


class UpdateDialog(QtWidgets.QDialog):
    def __init__(self, parent, parent_title: str, choices: list[tuple[Reference, bool, bool]],
                 replaceable: list[tuple[str, str]]):
        """``choices``: (reference, checked, new since the previous update). ``replaceable``: (update id, label)."""
        super().__init__(parent)
        self.setWindowTitle(f"Update “{parent_title}”")
        self.setMinimumWidth(560)
        layout = QtWidgets.QVBoxLayout(self)
        note = QtWidgets.QLabel(NOTE)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.text = QtWidgets.QPlainTextEdit()
        self.text.setPlaceholderText("What should the parent know? Written by you; nothing is generated.")
        self.text.setMinimumHeight(110)
        layout.addWidget(self.text)
        layout.addWidget(QtWidgets.QLabel("Refer to (optional). Turns marked “new” came after your previous update:"))
        self.references = QtWidgets.QListWidget()
        for reference, checked, new in choices:
            item = QtWidgets.QListWidgetItem(reference.label + ("  · new" if new else ""))
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable)
            item.setCheckState(QtCore.Qt.Checked if checked else QtCore.Qt.Unchecked)
            item.setData(QtCore.Qt.UserRole, reference)
            self.references.addItem(item)
        self.references.setMaximumHeight(140)
        layout.addWidget(self.references)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Replaces:"))
        self.replaces = QtWidgets.QComboBox()
        self.replaces.addItem("Nothing (a new update)", None)
        for update_id, label in replaceable:
            self.replaces.addItem(label, update_id)
        row.addWidget(self.replaces, 1)
        layout.addLayout(row)
        buttons = QtWidgets.QHBoxLayout()
        self.publish_button = QtWidgets.QPushButton("Publish update")
        self.publish_button.clicked.connect(self.accept)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addStretch(1)
        buttons.addWidget(self.publish_button)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

    def chosen(self) -> list[Reference]:
        return [self.references.item(i).data(QtCore.Qt.UserRole) for i in range(self.references.count())
                if self.references.item(i).checkState() == QtCore.Qt.Checked]

    def replaced(self) -> str | None:
        return self.replaces.currentData()
