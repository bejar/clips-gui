"""Tabbed container for editor documents."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QTabWidget, QWidget

from ..document import EditorDocument
from .editor import CodeEditor


class EditorTabs(QTabWidget):
    """One closable, movable tab per open document.

    The widget can be empty: closing the last tab leaves no documents.
    """

    currentDocumentChanged = Signal()
    closeRequested = Signal(int)
    documentStateChanged = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self._documents: list[EditorDocument] = []
        self._untitled_counter = 0
        self._autocomplete_enabled = True
        self.tabCloseRequested.connect(self.closeRequested)
        self.currentChanged.connect(self.currentDocumentChanged)

    # -- document management ----------------------------------------------

    def add_document(self, text: str = "", path: Path | None = None) -> EditorDocument:
        """Create a tab, optionally backed by a file, and make it current."""
        editor = CodeEditor(self)
        editor.set_autocomplete_enabled(self._autocomplete_enabled)
        if text:
            editor.setPlainText(text)
        editor.document().setModified(False)

        if path is not None:
            name = path.name
        else:
            self._untitled_counter += 1
            name = self.tr("untitled-%1.clp").replace("%1", str(self._untitled_counter))

        document = EditorDocument(editor, path=path, name=name, parent=self)
        document.titleChanged.connect(lambda d=document: self._update_tab_title(d))
        self._documents.append(document)

        index = self.addTab(editor, document.display_name)
        self.setTabToolTip(index, str(path) if path is not None else name)
        self.setCurrentIndex(index)
        return document

    def document_at(self, index: int) -> EditorDocument | None:
        widget = self.widget(index)
        if widget is None:
            return None
        for document in self._documents:
            if document.editor is widget:
                return document
        return None

    def documents(self) -> list[EditorDocument]:
        """Documents in current tab order."""
        result = []
        for index in range(self.count()):
            document = self.document_at(index)
            if document is not None:
                result.append(document)
        return result

    def current_document(self) -> EditorDocument | None:
        return self.document_at(self.currentIndex())

    def current_editor(self) -> CodeEditor | None:
        document = self.current_document()
        return document.editor if document is not None else None

    @property
    def autocomplete_enabled(self) -> bool:
        return self._autocomplete_enabled

    def set_autocomplete_enabled(self, enabled: bool) -> None:
        """Apply the completion setting to every open document."""
        self._autocomplete_enabled = enabled
        for document in self._documents:
            document.editor.set_autocomplete_enabled(enabled)

    def find_by_path(self, path: Path) -> EditorDocument | None:
        resolved = path.resolve()
        for document in self._documents:
            if document.path is not None and document.path.resolve() == resolved:
                return document
        return None

    def index_of(self, document: EditorDocument) -> int:
        return self.indexOf(document.editor)

    def remove_document(self, index: int) -> None:
        """Remove a tab (the widget may end up with no tabs)."""
        self._remove_at(index)

    def clear_documents(self) -> None:
        """Remove every tab."""
        while self.count():
            self._remove_at(0)

    def _remove_at(self, index: int) -> None:
        document = self.document_at(index)
        widget = self.widget(index)
        self.removeTab(index)
        if document is not None:
            self._documents.remove(document)
            document.deleteLater()
        if widget is not None:
            widget.deleteLater()

    def _update_tab_title(self, document: EditorDocument) -> None:
        index = self.indexOf(document.editor)
        if index < 0:
            return
        self.setTabText(index, document.display_name)
        self.setTabToolTip(
            index, str(document.path) if document.path is not None else document.name
        )
        self.documentStateChanged.emit()
