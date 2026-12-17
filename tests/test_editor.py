"""Tests for the code editor's rule highlighting."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from clips_gui.widgets.editor import CodeEditor

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


SOURCE = """(deffacts start
   (person (name "Ana")))

(defrule greet
   (person (name ?n))
   =>
   (printout t "Hi " ?n crlf))   ; comment with a ) paren

(defrule other (a) =>)
"""


class CodeEditorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.editor = CodeEditor()
        self.editor.setPlainText(SOURCE)

    def tearDown(self) -> None:
        self.editor.deleteLater()

    def _place_cursor(self, position: int) -> None:
        cursor = self.editor.textCursor()
        cursor.setPosition(position)
        self.editor.setTextCursor(cursor)

    def test_find_rule_construct(self) -> None:
        span = self.editor.find_rule_construct("greet")
        self.assertIsNotNone(span)
        start, end = span
        construct = SOURCE[start:end]
        self.assertTrue(construct.startswith("(defrule greet"))
        self.assertTrue(construct.endswith("crlf))"))
        self.assertEqual(construct.count("("), construct.count(")"))

    def test_module_prefix_is_stripped(self) -> None:
        span = self.editor.find_rule_construct("MAIN::other")
        self.assertIsNotNone(span)
        start, end = span
        self.assertEqual(SOURCE[start:end], "(defrule other (a) =>)")

    def test_missing_rule(self) -> None:
        self.assertIsNone(self.editor.find_rule_construct("nope"))

    def test_highlight_and_clear(self) -> None:
        self._place_cursor(len(SOURCE))  # no adjacent parenthesis
        self.assertTrue(self.editor.highlight_rule("greet"))
        self.assertEqual(self.editor.highlighted_rule, "greet")
        # current line + rule construct
        self.assertEqual(len(self.editor.extraSelections()), 2)
        self.editor.clear_rule_highlight()
        self.assertIsNone(self.editor.highlighted_rule)
        self.assertEqual(len(self.editor.extraSelections()), 1)

    # -- parenthesis matching ---------------------------------------------

    def test_matching_paren_forward(self) -> None:
        self.editor.setPlainText("(a (b) c)")
        self.assertEqual(self.editor.find_matching_paren(0), (0, 8))
        self.assertEqual(self.editor.find_matching_paren(3), (3, 5))

    def test_matching_paren_backward(self) -> None:
        self.editor.setPlainText("(a (b) c)")
        # Cursor right after the inner ')' and after the outer one.
        self.assertEqual(self.editor.find_matching_paren(6), (3, 5))
        self.assertEqual(self.editor.find_matching_paren(9), (0, 8))

    def test_unmatched_parenthesis(self) -> None:
        self.editor.setPlainText("(a))")
        self.assertEqual(self.editor.find_matching_paren(3), (0, 2))
        self.assertIsNone(self.editor.find_matching_paren(4))

    def test_parens_in_strings_and_comments_ignored(self) -> None:
        text = '(x ")" ; )\n)'
        self.editor.setPlainText(text)
        self.assertEqual(self.editor.find_matching_paren(len(text)), (0, len(text) - 1))

    def test_no_adjacent_paren(self) -> None:
        self.editor.setPlainText("(abc)")
        self._place_cursor(2)
        self.assertIsNone(self.editor.find_matching_paren(2))

    def test_paren_extra_selections(self) -> None:
        self.editor.setPlainText("(a)")
        self._place_cursor(1)
        # current line + the two matched parentheses
        self.assertEqual(len(self.editor.extraSelections()), 3)

        self.editor.setPlainText(")")
        self._place_cursor(1)
        # current line + the unmatched parenthesis
        self.assertEqual(len(self.editor.extraSelections()), 2)


if __name__ == "__main__":
    unittest.main()
