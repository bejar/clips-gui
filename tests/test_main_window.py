"""Tests for main-window file actions."""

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

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class SaveOutputTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.settings = QSettings(
            str(self.tmp / "settings.ini"), QSettings.Format.IniFormat
        )
        self.engine = Engine()
        self.window = MainWindow(self.engine, settings=self.settings)

    def tearDown(self) -> None:
        self.engine.shutdown()
        self._tmp.cleanup()

    def test_write_output_saves_console_text(self) -> None:
        self.window._console.append_output("hello\n")
        self.window._console.append_output("world\n")
        target = self.tmp / "output.txt"
        self.assertTrue(self.window._write_output(target))
        self.assertEqual(
            target.read_text(encoding="utf-8"), self.window._console.toPlainText()
        )

    def test_save_output_action_exists(self) -> None:
        action = self.window._save_output_action
        self.assertIsNotNone(action)
        self.assertIn(action, self.window.menuBar().actions()[1].menu().actions())


if __name__ == "__main__":
    unittest.main()
