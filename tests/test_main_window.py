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

    def test_no_untitled_tab_without_files(self) -> None:
        self.assertEqual(self.window._tabs.count(), 0)
        self.assertEqual(self.window.windowTitle(), f"CLIPS GUI {__version__}")

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_step_echoes_command(self) -> None:
        self.window._new_file()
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
    def test_load_buffer_echoes_command(self) -> None:
        self.window._new_file()
        self.window._tabs.current_editor().setPlainText("(defrule r1 (a) =>)")
        self.window._load_into_clips()
        self.assertIn(
            'CLIPS> (load "untitled-1.clp")', self.window._console.toPlainText()
        )

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_load_file_echoes_command(self) -> None:
        path = self.tmp / "rules.clp"
        path.write_text("(defrule r1 (a) =>)\n", encoding="utf-8")
        self.window._load_path_into_clips(path)
        self.assertIn('CLIPS> (load "rules.clp")', self.window._console.toPlainText())

    @unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
    def test_failed_load_still_echoes_command(self) -> None:
        path = self.tmp / "broken.clp"
        path.write_text("(defrule broken (a) =>\n", encoding="utf-8")
        self.window._load_path_into_clips(path)
        self.assertIn('CLIPS> (load "broken.clp")', self.window._console.toPlainText())
        self.assertEqual(self.window.statusBar().currentMessage(), "Load failed")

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

    def test_find_replace_in_edit_menu(self) -> None:
        edit_menu = self.window.menuBar().actions()[1].menu()
        self.assertIn(self.window._find_action, edit_menu.actions())
        self.assertIn(self.window._replace_action, edit_menu.actions())

    def test_find_dialog_searches_current_editor(self) -> None:
        self.window._new_file()
        editor = self.window._tabs.current_editor()
        editor.setPlainText("alpha beta alpha")
        self.window._show_find()
        dialog = self.window._find_dialog
        dialog._find_edit.setText("beta")
        dialog._find(backward=False)
        self.assertEqual(editor.textCursor().selectedText(), "beta")

    def test_replace_all_through_dialog(self) -> None:
        self.window._new_file()
        editor = self.window._tabs.current_editor()
        editor.setPlainText("a a")
        self.window._show_replace()
        dialog = self.window._find_dialog
        dialog._find_edit.setText("a")
        dialog._replace_edit.setText("b")
        dialog._replace_all()
        self.assertEqual(editor.toPlainText(), "b b")

    # -- window state and last directory -----------------------------------

    def _new_window(self) -> MainWindow:
        engine = Engine()
        self.addCleanup(engine.shutdown)
        return MainWindow(engine, settings=self.settings)

    def test_window_geometry_round_trip(self) -> None:
        self.window.resize(640, 480)
        self.window.move(100, 80)
        self.window._save_window_state()
        other = self._new_window()
        self.assertEqual((other.width(), other.height()), (640, 480))
        self.assertEqual((other.x(), other.y()), (100, 80))

    def test_last_directory_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.window._remember_directory(str(Path(tmp) / "rules.clp"))
            self.assertEqual(self.window._start_directory(), tmp)
            other = self._new_window()
            self.assertEqual(other._start_directory(), tmp)

    def test_start_directory_falls_back_to_current_document(self) -> None:
        self.window._new_file()
        document = self.window._tabs.current_document()
        document.set_path(self.tmp / "rules.clp")
        self.assertEqual(self.window._start_directory(), str(self.tmp))

    def test_start_directory_ignores_missing_directory(self) -> None:
        self.settings.setValue("files/last-directory", "/nonexistent/nowhere")
        self.assertEqual(self.window._start_directory(), "")


if __name__ == "__main__":
    unittest.main()
