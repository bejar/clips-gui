"""Find and replace dialog for the CLIPS editor."""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..i18n import trn
from .editor import CodeEditor


class FindReplaceDialog(QDialog):
    """Non-modal find/replace dialog acting on the current editor."""

    def __init__(
        self,
        editor_provider: Callable[[], CodeEditor | None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.tr("Find and Replace"))
        self.setModal(False)
        self._editor_provider = editor_provider

        self._find_edit = QLineEdit(self)
        self._replace_edit = QLineEdit(self)
        self._case_box = QCheckBox(self.tr("Match &case"), self)
        self._status = QLabel("", self)

        find_next = QPushButton(self.tr("Find &Next"), self)
        find_previous = QPushButton(self.tr("Find &Previous"), self)
        replace = QPushButton(self.tr("&Replace"), self)
        replace_all = QPushButton(self.tr("Replace &All"), self)
        close = QPushButton(self.tr("&Close"), self)

        self._find_edit.returnPressed.connect(lambda: self._find(backward=False))
        self._replace_edit.returnPressed.connect(self._replace)
        find_next.clicked.connect(lambda: self._find(backward=False))
        find_previous.clicked.connect(lambda: self._find(backward=True))
        replace.clicked.connect(self._replace)
        replace_all.clicked.connect(self._replace_all)
        close.clicked.connect(self.close)

        fields = QGridLayout()
        fields.addWidget(QLabel(self.tr("Find:"), self), 0, 0)
        fields.addWidget(self._find_edit, 0, 1)
        fields.addWidget(self._case_box, 0, 2)
        fields.addWidget(QLabel(self.tr("Replace with:"), self), 1, 0)
        fields.addWidget(self._replace_edit, 1, 1, 1, 2)

        buttons = QHBoxLayout()
        for button in (find_previous, find_next, replace, replace_all):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(close)

        layout = QVBoxLayout(self)
        layout.addLayout(fields)
        layout.addLayout(buttons)
        layout.addWidget(self._status)
        self.resize(460, self.sizeHint().height())

    def show_for(self, replace: bool = False) -> None:
        """Show the dialog, prefilling the search text from the selection."""
        editor = self._editor_provider()
        if editor is not None:
            selected = editor.textCursor().selectedText().replace("\u2029", "\n")
            if selected and "\n" not in selected:
                self._find_edit.setText(selected)
        self._status.clear()
        self.show()
        self.raise_()
        self.activateWindow()
        target = self._replace_edit if replace else self._find_edit
        target.setFocus()
        target.selectAll()

    def _find(self, backward: bool) -> None:
        editor = self._editor_provider()
        text = self._find_edit.text()
        if editor is None or not text:
            return
        found = editor.find_next(
            text, case_sensitive=self._case_box.isChecked(), backward=backward
        )
        self._status.setText("" if found else self.tr("No matches"))

    def _replace(self) -> None:
        editor = self._editor_provider()
        text = self._find_edit.text()
        if editor is None or not text:
            return
        replaced = editor.replace_current(
            text,
            self._replace_edit.text(),
            case_sensitive=self._case_box.isChecked(),
        )
        if replaced:
            self._status.clear()

    def _replace_all(self) -> None:
        editor = self._editor_provider()
        text = self._find_edit.text()
        if editor is None or not text:
            return
        count = editor.replace_all(
            text,
            self._replace_edit.text(),
            case_sensitive=self._case_box.isChecked(),
        )
        if count:
            self._status.setText(trn(self, "%1 replacement", "%1 replacements", count))
        else:
            self._status.setText(self.tr("No matches"))
