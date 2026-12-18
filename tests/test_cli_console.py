"""Tests for the integrated CLI console."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from clips_gui.widgets.cli_console import MAX_FONT_SIZE, MIN_FONT_SIZE, CliConsole

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class CliConsoleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.console = CliConsole()
        self.commands: list[str] = []
        self.console.commandSubmitted.connect(self.commands.append)

    def tearDown(self) -> None:
        self.console.deleteLater()

    def type_text(self, text: str) -> None:
        QTest.keyClicks(self.console, text)

    def press(self, key, modifier=Qt.KeyboardModifier.NoModifier) -> None:
        QTest.keyClick(self.console, key, modifier)

    def lines(self) -> list[str]:
        return self.console.toPlainText().splitlines()

    def test_submit_keeps_line_and_opens_prompt(self) -> None:
        self.type_text("(assert (a))")
        self.press(Qt.Key.Key_Return)
        self.assertEqual(self.commands, ["(assert (a))"])
        lines = self.lines()
        self.assertEqual(lines[-2], "CLIPS> (assert (a))")
        self.assertEqual(lines[-1], "CLIPS> ")

    def test_echo_command_before_prompt(self) -> None:
        self.console.echo_command("(run)")
        self.assertEqual(self.lines()[-2], "CLIPS> (run)")
        self.assertEqual(self.lines()[-1], "CLIPS> ")

    def test_output_goes_before_prompt(self) -> None:
        self.console.append_output("hello\n")
        lines = self.lines()
        self.assertEqual(lines[-2], "hello")
        self.assertEqual(lines[-1], "CLIPS> ")

    def test_partial_output_waits_for_flush(self) -> None:
        self.console.append_output("partial")
        self.assertNotIn("partial", self.console.toPlainText())
        self.console.flush_pending()
        self.assertIn("partial", self.console.toPlainText())

    def test_carriage_return_overwrites_line(self) -> None:
        self.console.append_output("abc\rx\n")
        self.assertEqual(self.lines()[-2], "xbc")
        self.assertEqual(self.lines()[-1], "CLIPS> ")

    def test_carriage_return_chunks_from_engine(self) -> None:
        # Exactly how (printout t "abc" cr "x" crlf) reaches the console.
        for chunk in ("abc", "\r", "x", "\n"):
            self.console.append_output(chunk)
        self.assertEqual(self.lines()[-2], "xbc")

    def test_carriage_return_shorter_overwrite(self) -> None:
        self.console.append_output("12345\rXY\n")
        self.assertEqual(self.lines()[-2], "XY345")

    def test_carriage_return_longer_overwrite(self) -> None:
        self.console.append_output("a\rbc\n")
        self.assertEqual(self.lines()[-2], "bc")

    def test_crlf_is_one_newline(self) -> None:
        self.console.append_output("a\r\nb\n")
        self.assertEqual(self.lines()[-3:], ["a", "b", "CLIPS> "])

    def test_trailing_carriage_return_flushes_line(self) -> None:
        self.console.append_output("abc\r")
        self.console.flush_pending()
        self.assertEqual(self.lines()[-2], "abc")
        self.assertEqual(self.lines()[-1], "CLIPS> ")

    def test_history(self) -> None:
        for command in ("one", "two"):
            self.type_text(command)
            self.press(Qt.Key.Key_Return)
        self.press(Qt.Key.Key_Up)
        self.assertEqual(self.console.input_text, "two")
        self.press(Qt.Key.Key_Up)
        self.assertEqual(self.console.input_text, "one")
        self.press(Qt.Key.Key_Down)
        self.assertEqual(self.console.input_text, "two")
        self.press(Qt.Key.Key_Down)
        self.assertEqual(self.console.input_text, "")

    def test_line_editing(self) -> None:
        self.type_text("abc")
        self.press(Qt.Key.Key_Left)
        self.type_text("X")
        self.assertEqual(self.console.input_text, "abXc")
        self.press(Qt.Key.Key_Backspace)
        self.assertEqual(self.console.input_text, "abc")
        self.press(Qt.Key.Key_Home)
        self.press(Qt.Key.Key_Delete)
        self.assertEqual(self.console.input_text, "bc")

    def test_ctrl_c_clears_line(self) -> None:
        self.type_text("abc")
        self.press(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.console.input_text, "")

    def test_disabled_input_is_ignored(self) -> None:
        self.console.set_input_enabled(False)
        self.type_text("abc")
        self.assertEqual(self.console.input_text, "")
        self.console.set_input_enabled(True)
        self.type_text("ok")
        self.assertEqual(self.console.input_text, "ok")

    def test_clear_restores_prompt(self) -> None:
        self.console.append_output("hello\n")
        self.console.clear()
        self.assertEqual(self.console.toPlainText(), "CLIPS> ")

    # -- stdin mode ---------------------------------------------------------

    def test_stdin_mode_routes_line_and_waits(self) -> None:
        inputs: list[str] = []
        self.console.inputProvided.connect(inputs.append)
        self.console.begin_stdin()
        self.assertEqual(self.lines()[-1], "[stdin] ")
        self.type_text("hello")
        self.press(Qt.Key.Key_Return)
        self.assertEqual(inputs, ["hello"])
        self.assertEqual(self.lines()[-2], "[stdin] hello")
        self.assertEqual(self.lines()[-1], "[stdin] ")
        self.assertFalse(self.console._input_enabled)

    def test_stdin_mode_accepts_empty_line(self) -> None:
        inputs: list[str] = []
        self.console.inputProvided.connect(inputs.append)
        self.console.begin_stdin()
        self.press(Qt.Key.Key_Return)
        self.assertEqual(inputs, [""])

    def test_end_stdin_restores_prompt(self) -> None:
        self.console.begin_stdin()
        self.console.end_stdin()
        self.assertEqual(self.lines()[-1], "CLIPS> ")
        self.assertTrue(self.console._input_enabled)

    # -- font size ---------------------------------------------------------

    def test_font_size_actions(self) -> None:
        default = self.console.font_size()
        self.console.increase_font_size()
        self.assertEqual(self.console.font().pointSize(), default + 1)
        self.console.decrease_font_size()
        self.console.decrease_font_size()
        self.assertEqual(self.console.font_size(), default - 1)
        self.console.reset_font_size()
        self.assertEqual(self.console.font_size(), default)

    def test_font_size_is_clamped(self) -> None:
        self.console.set_font_size(1000)
        self.assertEqual(self.console.font_size(), MAX_FONT_SIZE)
        self.assertFalse(self.console._zoom_in_action.isEnabled())
        self.console.set_font_size(-5)
        self.assertEqual(self.console.font_size(), MIN_FONT_SIZE)
        self.assertFalse(self.console._zoom_out_action.isEnabled())

    def test_font_size_is_persisted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = QSettings(
                str(Path(tmp) / "settings.ini"), QSettings.Format.IniFormat
            )
            first = CliConsole(settings=settings)
            first.increase_font_size()
            expected = first.font_size()
            first.deleteLater()
            second = CliConsole(settings=settings)
            self.assertEqual(second.font_size(), expected)
            second.deleteLater()


if __name__ == "__main__":
    unittest.main()
