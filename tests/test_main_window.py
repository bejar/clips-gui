"""Tests for main-window file actions."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from clips_gui import __version__
from clips_gui.engine import Engine
from clips_gui.main_window import MainWindow

CLIPS = shutil.which("clips")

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

    def _wait_for_run(self) -> None:
        deadline = time.time() + 10
        while self.engine.is_running and time.time() < deadline:
            QApplication.processEvents()
            time.sleep(0.005)
        QApplication.processEvents()

    def _wait_for(self, predicate) -> None:
        deadline = time.time() + 10
        while not predicate() and time.time() < deadline:
            QApplication.processEvents()
            time.sleep(0.005)
        QApplication.processEvents()

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_run_echoes_command(self) -> None:
        self.window._run_clips()
        self._wait_for_run()
        self.assertIn("CLIPS> (run)", self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_step_echoes_command(self) -> None:
        editor = self.window._tabs.current_editor()
        editor.setPlainText("(defrule r1 (a) =>)")
        self.window._load_into_clips()
        self.engine.eval_text("(assert (a))")
        self.window._step_clips()
        self._wait_for_run()
        self.assertIn("CLIPS> (run 1)", self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_reset_echoes_command(self) -> None:
        self.window._reset_engine()
        self.assertIn("CLIPS> (reset)", self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_clear_engine_echoes_command(self) -> None:
        self.window._clear_engine()
        self.assertIn("CLIPS> (clear)", self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_batch_load_path_updates_views(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.clp"
            path.write_text("(defrule r1 (a) =>)\n(assert (a))\n", encoding="utf-8")
            self.window._batch_load_path(path)
            self._wait_for(lambda: not self.window._console_pending)
            self.assertEqual(self.window._agenda_dock.windowTitle(), "Agenda (1)")
            self.assertIn("(batch*", self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_readline_in_console(self) -> None:
        self.window._repl_submit("(readline)")
        self._wait_for(lambda: self.window._console._stdin_mode)
        self.assertEqual(self.window._console._prompt_prefix, "> ")
        QTest.keyClicks(self.window._console, "hello")
        QTest.keyClick(self.window._console, Qt.Key.Key_Return)
        self._wait_for(lambda: not self.window._console_pending)
        self.assertIn('"hello"', self.window._console.toPlainText())
        self.assertEqual(self.window._console._prompt_prefix, "CLIPS> ")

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

    def test_window_title_includes_version(self) -> None:
        self.assertIn(f"CLIPS GUI {__version__}", self.window.windowTitle())


if __name__ == "__main__":
    unittest.main()
