"""Tests for the tabbed editor container."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from clips_gui.widgets.editor_tabs import EditorTabs

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class EditorTabsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tabs = EditorTabs()

    def tearDown(self) -> None:
        self.tabs.deleteLater()

    def test_untitled_tabs_are_numbered(self) -> None:
        first = self.tabs.add_document()
        second = self.tabs.add_document()
        self.assertEqual(first.name, "untitled-1.clp")
        self.assertEqual(second.name, "untitled-2.clp")
        self.assertEqual(self.tabs.count(), 2)
        self.assertEqual(self.tabs.tabText(0), "untitled-1.clp")

    def test_modified_marker(self) -> None:
        document = self.tabs.add_document()
        document.editor.insertPlainText("(defrule r1)")
        self.assertEqual(self.tabs.tabText(0), "*untitled-1.clp")
        document.editor.document().setModified(False)
        self.assertEqual(self.tabs.tabText(0), "untitled-1.clp")

    def test_path_updates_title_and_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.clp"
            path.write_text("", encoding="utf-8")
            document = self.tabs.add_document(path=path)
            self.assertEqual(self.tabs.tabText(0), "rules.clp")
            self.assertIs(self.tabs.find_by_path(path), document)
            self.assertIs(self.tabs.find_by_path(Path(tmp) / "." / "rules.clp"), document)

    def test_remove_last_tab_keeps_one(self) -> None:
        self.tabs.add_document()
        self.tabs.remove_document(0)
        self.assertEqual(self.tabs.count(), 1)
        current = self.tabs.current_document()
        self.assertIsNotNone(current)
        self.assertFalse(current.is_modified)

    def test_clear_documents(self) -> None:
        self.tabs.add_document()
        self.tabs.add_document()
        self.tabs.clear_documents()
        self.assertEqual(self.tabs.count(), 1)

    def test_documents_follow_tab_order(self) -> None:
        first = self.tabs.add_document()
        second = self.tabs.add_document()
        self.assertEqual(self.tabs.documents(), [first, second])
        self.tabs.tabBar().moveTab(0, 1)
        self.assertEqual(self.tabs.documents(), [second, first])

    def test_current_editor_tracks_current_tab(self) -> None:
        first = self.tabs.add_document()
        second = self.tabs.add_document()
        self.assertIs(self.tabs.current_editor(), second.editor)
        self.tabs.setCurrentIndex(0)
        self.assertIs(self.tabs.current_editor(), first.editor)


if __name__ == "__main__":
    unittest.main()
