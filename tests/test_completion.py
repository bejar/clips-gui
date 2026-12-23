"""Tests for CLIPS vocabulary completion in the editor."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from clips_gui.engine import Engine
from clips_gui.main_window import MainWindow
from clips_gui.widgets.completion import completion_words, in_string_or_comment
from clips_gui.widgets.editor import CodeEditor

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class PureHelpersTest(unittest.TestCase):
    def test_completion_words_are_unique_and_include_keywords(self) -> None:
        words = completion_words()
        self.assertEqual(len(words), len(set(words)))
        for word in ("defrule", "deffunction", "assert", "printout", "readline"):
            self.assertIn(word, words)

    def test_in_string_or_comment(self) -> None:
        self.assertFalse(in_string_or_comment("(assert (a 1))"))
        self.assertTrue(in_string_or_comment('(printout t "abc'))
        self.assertFalse(in_string_or_comment('(printout t "abc" '))
        self.assertTrue(in_string_or_comment("; defrule"))
        self.assertFalse(in_string_or_comment('(printout t ";" '))
        self.assertTrue(in_string_or_comment('(printout t "\\"'))


class CompletionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.editor = CodeEditor()
        self.editor.show()
        _app.processEvents()

    def tearDown(self) -> None:
        self.editor.deleteLater()

    def _type(self, text: str) -> None:
        QTest.keyClicks(self.editor, text)
        _app.processEvents()

    def _key(self, key: Qt.Key) -> None:
        QTest.keyClick(self.editor, key)
        _app.processEvents()

    def _popup(self):
        return self.editor._completion.completer.popup()

    def test_prefix_opens_popup(self) -> None:
        self._type("defr")
        self.assertTrue(self._popup().isVisible())
        self.assertEqual(self.editor._completion.completer.completionPrefix(), "defr")
        self.assertGreater(self.editor._completion.completer.completionCount(), 0)

    def test_tab_accepts_completion(self) -> None:
        self._type("defr")
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "defrule")

    def test_enter_accepts_completion(self) -> None:
        self._type("defr")
        self._key(Qt.Key.Key_Return)
        self.assertEqual(self.editor.toPlainText(), "defrule")

    def test_replaces_only_the_typed_prefix(self) -> None:
        self.editor.setPlainText("foo ")
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        self._type("defr")
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "foo defrule")

    def test_matching_is_case_insensitive(self) -> None:
        self._type("Defr")
        self.assertTrue(self._popup().isVisible())
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "defrule")

    def test_no_popup_in_string(self) -> None:
        self._type('(printout t "defr')
        self.assertFalse(self._popup().isVisible())

    def test_no_popup_in_comment(self) -> None:
        self._type("; defr")
        self.assertFalse(self._popup().isVisible())

    def test_no_popup_for_unknown_prefix(self) -> None:
        self._type("zzz")
        self.assertFalse(self._popup().isVisible())

    def test_single_character_does_not_open_popup(self) -> None:
        self._type("d")
        self.assertFalse(self._popup().isVisible())

    def test_accepts_the_highlighted_item_not_the_first(self) -> None:
        self._type("de")
        popup = self._popup()
        self.assertTrue(popup.isVisible())
        self._key(Qt.Key.Key_Down)
        self._key(Qt.Key.Key_Down)
        highlighted = popup.currentIndex().data()
        self.assertNotEqual(highlighted, self.editor._completion.completer.currentCompletion())
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), highlighted)

    def test_arrow_keys_navigate_without_dismissing(self) -> None:
        self._type("de")
        popup = self._popup()
        self._key(Qt.Key.Key_Down)
        self.assertTrue(popup.isVisible())
        self.assertEqual(popup.currentIndex().row(), 0)
        self._key(Qt.Key.Key_Down)
        self.assertEqual(popup.currentIndex().row(), 1)
        self._key(Qt.Key.Key_Up)
        self.assertEqual(popup.currentIndex().row(), 0)
        self.assertTrue(popup.isVisible())

    def test_auto_closes_open_parenthesis(self) -> None:
        self._type("(defr")
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "(defrule)")
        self.assertEqual(self.editor.textCursor().position(), len("(defrule"))

    def test_auto_close_only_closes_innermost_parenthesis(self) -> None:
        self._type("(a (defr")
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "(a (defrule)")
        self.assertEqual(self.editor.textCursor().position(), len("(a (defrule"))

    def test_no_auto_close_when_parenthesis_already_follows(self) -> None:
        self.editor.setPlainText("(defr)")
        cursor = self.editor.textCursor()
        cursor.setPosition(len("(defr"))
        self.editor.setTextCursor(cursor)
        self.editor._completion.update()
        _app.processEvents()
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "(defrule)")
        self.assertEqual(self.editor.textCursor().position(), len("(defrule"))

    def test_no_auto_close_without_open_parenthesis(self) -> None:
        self._type("defr")
        self._key(Qt.Key.Key_Tab)
        self.assertEqual(self.editor.toPlainText(), "defrule")

    def test_typing_closing_paren_moves_over_existing_one(self) -> None:
        self._type("(defr")
        self._key(Qt.Key.Key_Tab)
        self._type(" x")
        self._type(")")
        self.assertEqual(self.editor.toPlainText(), "(defrule x)")
        self.assertEqual(self.editor.textCursor().position(), len("(defrule x)"))

    def test_disabled_assistant_shows_no_popup(self) -> None:
        self.editor._completion.set_enabled(False)
        self._type("defr")
        self.assertFalse(self._popup().isVisible())
        self._key(Qt.Key.Key_Tab)
        self.assertNotEqual(self.editor.toPlainText(), "defrule")

    def test_reenabling_restores_completion(self) -> None:
        self.editor._completion.set_enabled(False)
        self.editor._completion.set_enabled(True)
        self._type("defr")
        self.assertTrue(self._popup().isVisible())

    def test_escape_dismisses_popup(self) -> None:
        self._type("defr")
        self.assertTrue(self._popup().isVisible())
        self._key(Qt.Key.Key_Escape)
        self.assertFalse(self._popup().isVisible())

    def test_backspace_below_minimum_hides_popup(self) -> None:
        self._type("defr")
        self.assertTrue(self._popup().isVisible())
        self._key(Qt.Key.Key_Backspace)
        self._key(Qt.Key.Key_Backspace)
        self._key(Qt.Key.Key_Backspace)
        self.assertFalse(self._popup().isVisible())


class AutocompleteMenuTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.settings = QSettings(
            str(Path(self._tmp.name) / "settings.ini"), QSettings.Format.IniFormat
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _window(self) -> MainWindow:
        engine = Engine()
        self.addCleanup(engine.shutdown)
        window = MainWindow(engine, settings=self.settings)
        self.addCleanup(window.deleteLater)
        return window

    def test_action_toggles_completion_everywhere(self) -> None:
        window = self._window()
        action = window._autocomplete_action
        self.assertTrue(action.isChecked())
        editor = window._tabs.add_document("(defrule r1 (a) =>)\n").editor
        self.assertTrue(editor._completion.enabled)

        action.setChecked(False)
        self.assertFalse(editor._completion.enabled)
        self.assertFalse(window._tabs.add_document().editor._completion.enabled)
        self.assertFalse(self.settings.value("ui/autocomplete", True, type=bool))

        action.setChecked(True)
        self.assertTrue(editor._completion.enabled)
        self.assertTrue(self.settings.value("ui/autocomplete", False, type=bool))

    def test_stored_setting_is_applied_at_startup(self) -> None:
        self.settings.setValue("ui/autocomplete", False)
        window = self._window()
        self.assertFalse(window._autocomplete_action.isChecked())
        self.assertFalse(window._tabs.autocomplete_enabled)
        self.assertFalse(window._tabs.add_document().editor._completion.enabled)


if __name__ == "__main__":
    unittest.main()
