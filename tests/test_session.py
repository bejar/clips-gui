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
from clips_gui.session import load_session, save_session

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
        save_session(self.settings, ["/a/b.clp", "/c/d.clp"], "/c/d.clp")
        self.assertEqual(
            load_session(self.settings), (["/a/b.clp", "/c/d.clp"], "/c/d.clp")
        )

    def test_empty_settings(self) -> None:
        self.assertEqual(load_session(self.settings), ([], None))

    def test_malformed_payload(self) -> None:
        self.settings.setValue("session/tabs", "not json")
        self.assertEqual(load_session(self.settings), ([], None))
        self.settings.setValue("session/tabs", '{"not": "a list"}')
        self.assertEqual(load_session(self.settings), ([], None))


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
        save_session(self.settings, [str(self.first), str(self.second)], str(self.second))
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 2)
        self.assertEqual(window._tabs.tabText(0), "first.clp")
        self.assertEqual(window._tabs.current_document().path, self.second)

    def test_missing_files_are_skipped(self) -> None:
        save_session(self.settings, [str(self.first), str(self.tmp / "gone.clp")], None)
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 1)
        self.assertEqual(window._tabs.current_document().path, self.first)

    def test_empty_session_gets_untitled_tab(self) -> None:
        window = self._make_window()
        self.assertEqual(window._tabs.count(), 1)
        self.assertIsNone(window._tabs.current_document().path)

    def test_save_session_snapshots_open_tabs(self) -> None:
        window = self._make_window()
        first_tab = window._tabs.add_document(path=self.first)
        window._tabs.add_document(path=self.second)
        window._tabs.setCurrentIndex(window._tabs.index_of(first_tab))
        window._save_session()
        paths, current = load_session(self.settings)
        self.assertEqual(paths, [str(self.first), str(self.second)])
        self.assertEqual(current, str(self.first))


if __name__ == "__main__":
    unittest.main()
