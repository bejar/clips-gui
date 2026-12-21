"""Tests for session persistence and restoring tabs into the main window."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from clips_gui.engine import Engine
from clips_gui.main_window import MainWindow
from clips_gui.session import SessionTab, load_session, save_session

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class SessionHelpersTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.settings = QSettings(
            str(Path(self._tmp.name) / "settings.ini"), QSettings.Format.IniFormat
        )

    def tearDown(self) -> None:
        self.settings.clear()
        self._tmp.cleanup()

    def test_round_trip(self) -> None:
        tabs = [
            SessionTab("/a/b.clp"),
            SessionTab(None, text="(defrule draft (a) =>)", modified=True, cursor=3),
        ]
        save_session(self.settings, tabs, 1)
        self.assertEqual(load_session(self.settings), (tabs, 1))

    def test_empty_settings(self) -> None:
        self.assertEqual(load_session(self.settings), ([], -1))

    def test_malformed_payload(self) -> None:
        self.settings.setValue("session/tabs", "not json")
        self.assertEqual(load_session(self.settings), ([], -1))
        self.settings.setValue("session/tabs", '{"not": "a session"}')
        self.assertEqual(load_session(self.settings), ([], -1))
        self.settings.setValue("session/tabs", '{"tabs": [1, 2], "current": 9}')
        self.assertEqual(load_session(self.settings), ([], -1))

    def test_legacy_path_only_payload(self) -> None:
        self.settings.setValue("session/tabs", '["/a/b.clp", "/c/d.clp"]')
        self.settings.setValue("session/current-path", "/c/d.clp")
        self.assertEqual(
            load_session(self.settings),
            ([SessionTab("/a/b.clp"), SessionTab("/c/d.clp")], 1),
        )


class SessionRestoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = QSettings(str(self.tmp / "settings.ini"), QSettings.Format.IniFormat)
        self.first = self.tmp / "first.clp"
        self.first.write_text("(defrule first (a) =>)\n", encoding="utf-8")
        self.second = self.tmp / "second.clp"
        self.second.write_text("(defrule second (b) =>)\n", encoding="utf-8")
        self.engine = Engine()

    def tearDown(self) -> None:
        self.engine.shutdown()
        self._tmp.cleanup()

    def _make_window(self) -> MainWindow:
        return MainWindow(self.engine, settings=self.settings)

    def test_restores_saved_tabs(self) -> None:
        save_session(
            self.settings,
            [SessionTab(str(self.first)), SessionTab(str(self.second))],
            1,
        )
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 2)
        self.assertEqual(window._tabs.tabText(0), "first.clp")
        self.assertEqual(window._tabs.current_document().path, self.second)

    def test_missing_files_are_skipped(self) -> None:
        save_session(
            self.settings,
            [SessionTab(str(self.first)), SessionTab(str(self.tmp / "gone.clp"))],
            -1,
        )
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 1)
        self.assertEqual(window._tabs.current_document().path, self.first)

    def test_empty_session_has_no_tabs(self) -> None:
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 0)
        self.assertIsNone(window._tabs.current_document())

    def test_save_session_snapshots_open_tabs(self) -> None:
        window = self._make_window()
        first_tab = window._tabs.add_document(path=self.first)
        window._tabs.add_document(path=self.second)
        window._tabs.setCurrentIndex(window._tabs.index_of(first_tab))
        window._save_session()
        tabs, current = load_session(self.settings)
        self.assertEqual([tab.path for tab in tabs], [str(self.first), str(self.second)])
        self.assertEqual(current, 0)

    def test_restores_untitled_and_unsaved_tabs(self) -> None:
        window = self._make_window()
        untitled = window._tabs.add_document()
        untitled.editor.setPlainText("(defrule draft (a) =>)\n")
        untitled.editor.document().setModified(True)
        edited = window._tabs.add_document(path=self.first)
        edited.editor.setPlainText("(defrule edited (a) =>)\n")
        edited.editor.document().setModified(True)
        window._save_session()

        other = self._make_window()
        self.assertEqual(other._tabs.count(), 2)
        restored_untitled, restored_edited = other._tabs.documents()
        self.assertIsNone(restored_untitled.path)
        self.assertEqual(restored_untitled.editor.toPlainText(), "(defrule draft (a) =>)\n")
        self.assertTrue(restored_untitled.is_modified)
        self.assertEqual(restored_edited.path, self.first)
        self.assertEqual(restored_edited.editor.toPlainText(), "(defrule edited (a) =>)\n")
        self.assertTrue(restored_edited.is_modified)

    def test_cursor_position_is_restored(self) -> None:
        window = self._make_window()
        text = self.first.read_text(encoding="utf-8")
        document = window._tabs.add_document(text, path=self.first)
        cursor = document.editor.textCursor()
        cursor.setPosition(5)
        document.editor.setTextCursor(cursor)
        window._save_session()

        other = self._make_window()
        self.assertEqual(other._tabs.current_document().editor.textCursor().position(), 5)


if __name__ == "__main__":
    unittest.main()
