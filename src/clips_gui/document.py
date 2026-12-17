"""Document model backing an editor tab."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .widgets.editor import CodeEditor


class EditorDocument(QObject):
    """An open editor tab: a code editor plus its file path.

    ``titleChanged`` is emitted whenever the tab label needs to be rebuilt
    (content modified, saved, or saved under a new path).
    """

    titleChanged = Signal()

    def __init__(
        self,
        editor: CodeEditor,
        path: Path | None = None,
        name: str = "untitled.clp",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._editor = editor
        self._path = path
        self._name = name
        self._editor.document().modificationChanged.connect(self._on_modification_changed)

    def _on_modification_changed(self, _modified: bool) -> None:
        self.titleChanged.emit()

    @property
    def editor(self) -> CodeEditor:
        return self._editor

    @property
    def path(self) -> Path | None:
        return self._path

    @property
    def name(self) -> str:
        return self._path.name if self._path is not None else self._name

    @property
    def display_name(self) -> str:
        """Tab label: the name, prefixed with '*' when modified."""
        return f"*{self.name}" if self.is_modified else self.name

    @property
    def is_modified(self) -> bool:
        return self._editor.document().isModified()

    def set_path(self, path: Path) -> None:
        self._path = path
        self.titleChanged.emit()
