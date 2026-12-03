"""The suggestions area of the Prompt tab (CW Section 4.2). A suggestion is a proposal with a proposed value, filled in
and editable: it is never a field, and never part of a prompt, until the user adds it to the working draft.
Provider-neutral; no inference happens here."""
from __future__ import annotations

from PyQt5 import QtCore, QtWidgets

from .project import Suggestion
from .prompting import normalize_name

HEADING = "Suggestions · proposals only: nothing is used until you add it"
FROM_INPUT = "from your input"
PROPOSED = "proposed: not confirmed until you add it"


def muted(text: str) -> QtWidgets.QLabel:
    widget = QtWidgets.QLabel(text)
    widget.setTextFormat(QtCore.Qt.PlainText)
    widget.setWordWrap(True)
    widget.setStyleSheet("color: #5b6472;")
    return widget


def source_label(suggestion: Suggestion) -> str:
    return FROM_INPUT if suggestion.basis == "from_input" else PROPOSED


class SuggestionRow(QtWidgets.QFrame):
    def __init__(self, suggestion: Suggestion):
        super().__init__()
        self.suggestion = suggestion
        self.setObjectName("suggestion")
        self.setStyleSheet("QFrame#suggestion { border: 1px solid #d5dbe5; border-radius: 4px; }")
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        layout.setSpacing(3)
        top = QtWidgets.QHBoxLayout()
        self.pick = QtWidgets.QCheckBox()
        self.pick.setToolTip("Select it for Add selected.")
        self.name = QtWidgets.QLabel(suggestion.name)
        self.name.setTextFormat(QtCore.Qt.PlainText)
        self.name.setWordWrap(True)
        font = self.name.font()
        font.setBold(True)
        self.name.setFont(font)
        self.add_button = QtWidgets.QPushButton("Add")
        self.dismiss_button = QtWidgets.QPushButton("Dismiss")
        top.addWidget(self.pick)
        top.addWidget(self.name, 1)
        top.addWidget(self.add_button)
        top.addWidget(self.dismiss_button)
        layout.addLayout(top)
        if suggestion.reason:
            layout.addWidget(muted(suggestion.reason))
        self.value = QtWidgets.QLineEdit(suggestion.value)
        self.value.setPlaceholderText("No value: added empty, it is an open point")
        self.value.setToolTip("The value is yours to edit before you add it.")
        layout.addWidget(self.value)
        self.source = muted(source_label(suggestion))
        layout.addWidget(self.source)

    def text(self) -> str:
        return self.value.text()


class SuggestionsArea(QtWidgets.QWidget):
    add_requested = QtCore.pyqtSignal(list)
    dismiss_requested = QtCore.pyqtSignal(list)

    def __init__(self):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.heading = QtWidgets.QLabel(HEADING)
        self.heading.setWordWrap(True)
        layout.addWidget(self.heading)
        self.rows_box = QtWidgets.QVBoxLayout()
        layout.addLayout(self.rows_box)
        footer = QtWidgets.QHBoxLayout()
        self.add_selected_button = QtWidgets.QPushButton("Add selected")
        self.dismiss_all_button = QtWidgets.QPushButton("Dismiss all")
        self.add_selected_button.clicked.connect(self.add_selected)
        self.dismiss_all_button.clicked.connect(
            lambda: self.dismiss_requested.emit([row.suggestion.name for row in self.rows]))
        footer.addWidget(self.add_selected_button)
        footer.addWidget(self.dismiss_all_button)
        footer.addStretch(1)
        layout.addLayout(footer)
        self.rows: list[SuggestionRow] = []
        self.signature: tuple | None = None  # the first call always lays the area out, also when it is empty
        self.show_suggestions([])

    def show_suggestions(self, suggestions: list[Suggestion]) -> None:
        """Rebuild only when the set changes, so that an edited value or a selection survives other refreshes. An
        edit is kept only for the same proposal (same name and proposed value): a new run's values are shown as
        proposed."""
        signature = tuple((s.name, s.value, s.basis, s.source, s.reason, s.origin) for s in suggestions)
        if signature == self.signature:
            return
        typed = {(r.suggestion.name, r.suggestion.value): (r.text(), r.pick.isChecked()) for r in self.rows}
        for row in self.rows:
            self.rows_box.removeWidget(row)
            row.deleteLater()
        self.rows = []
        for suggestion in suggestions:
            row = SuggestionRow(suggestion)
            text, picked = typed.get((suggestion.name, suggestion.value), (None, False))
            if text is not None:
                row.value.setText(text)
            row.pick.setChecked(picked)
            row.add_button.clicked.connect(lambda _=False, r=row: self.add_requested.emit([(r.suggestion, r.text())]))
            row.dismiss_button.clicked.connect(lambda _=False, r=row: self.dismiss_requested.emit([r.suggestion.name]))
            self.rows_box.addWidget(row)
            self.rows.append(row)
        self.signature = signature
        for widget in (self.heading, self.add_selected_button, self.dismiss_all_button):
            widget.setVisible(bool(suggestions))

    def row(self, name: str) -> SuggestionRow | None:
        return next((r for r in self.rows if normalize_name(r.suggestion.name) == normalize_name(name)), None)

    def add_selected(self) -> None:
        picked = [(row.suggestion, row.text()) for row in self.rows if row.pick.isChecked()]
        if picked:
            self.add_requested.emit(picked)
