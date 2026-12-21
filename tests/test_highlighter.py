"""Tests for CLIPS syntax highlighting and construct background tints."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from clips_gui.widgets.editor import CodeEditor
from clips_gui.widgets.highlighter import construct_spans

_app: QApplication | None = None

SOURCE = """(defrule greet
   (person (name ?n))
   =>
   (printout t "Hi ) " ?n crlf))

(deffunction double (?x)
   (* ?x 2))

(defrule other (a) =>)
(defclass point (is-a USER) (slot x))
(definstances people (p1 of point (x 1)))
(defmodule AUX (export deftemplate item))
(deftemplate person (slot name))
"""


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


class ConstructSpansTest(unittest.TestCase):
    def test_construct_spans(self) -> None:
        spans = construct_spans(SOURCE)
        self.assertEqual(
            [kind for _, _, kind in spans],
            [
                "defrule",
                "deffunction",
                "defrule",
                "defclass",
                "definstances",
                "defmodule",
            ],
        )
        greet, double, other, point, people, module = spans
        self.assertTrue(SOURCE[greet[0] : greet[1]].startswith("(defrule greet"))
        self.assertTrue(SOURCE[greet[0] : greet[1]].endswith("crlf))"))
        self.assertTrue(SOURCE[double[0] : double[1]].startswith("(deffunction double"))
        self.assertTrue(SOURCE[double[0] : double[1]].endswith("2))"))
        self.assertEqual(SOURCE[other[0] : other[1]], "(defrule other (a) =>)")
        self.assertEqual(
            SOURCE[point[0] : point[1]], "(defclass point (is-a USER) (slot x))"
        )
        self.assertEqual(
            SOURCE[people[0] : people[1]], "(definstances people (p1 of point (x 1)))"
        )
        self.assertEqual(
            SOURCE[module[0] : module[1]],
            "(defmodule AUX (export deftemplate item))",
        )

    def test_untinted_constructs_are_skipped(self) -> None:
        text = "(deftemplate item (slot name))\n(defglobal ?*x* = 1)\n"
        self.assertEqual(construct_spans(text), [])

    def test_constructs_in_strings_and_comments_are_ignored(self) -> None:
        text = (
            "; (defrule commented (a) =>)\n"
            '(printout t "(defrule in-string (a) =>)")\n'
        )
        self.assertEqual(construct_spans(text), [])

    def test_unbalanced_construct_reaches_end(self) -> None:
        text = "(defrule broken (a) =>\n"
        self.assertEqual(construct_spans(text), [(0, len(text), "defrule")])


class ConstructTintTest(unittest.TestCase):
    def setUp(self) -> None:
        self.editor = CodeEditor()
        self.source = (
            "(defrule r1 (a) =>)\n"
            "\n"
            "(deffunction f () 1)\n"
            "(defclass point (is-a USER))\n"
            "(definstances people)\n"
            "(defmodule AUX)\n"
            '(printout t "(defrule not-real)")\n'
        )
        self.editor.setPlainText(self.source)
        self.editor.show()
        # No explicit rehighlight: the tints must appear on first layout.
        _app.processEvents()

    def tearDown(self) -> None:
        self.editor.deleteLater()

    def _background_at(self, position: int) -> str | None:
        block = self.editor.document().findBlock(position)
        offset = position - block.position()
        formats = [
            fmt
            for fmt in block.layout().formats()
            if fmt.start <= offset < fmt.start + fmt.length
        ]
        for fmt in reversed(formats):
            background = fmt.format.background()
            if background.style() != Qt.BrushStyle.NoBrush:
                return background.color().name()
        return None

    def test_construct_tints(self) -> None:
        expected = {
            "r1": "#eef3fc",
            "f ()": "#eef8ee",
            "point": "#fdf0f4",
            "people": "#fdf6e3",
            "AUX": "#f3eefc",
        }
        for needle, color in expected.items():
            with self.subTest(construct=needle):
                self.assertEqual(self._background_at(self.source.index(needle)), color)

    def test_no_tint_outside_constructs(self) -> None:
        self.assertIsNone(self._background_at(self.source.index("not-real")))

    def test_dark_tints(self) -> None:
        self.editor.set_dark(True)
        _app.processEvents()
        expected = {
            "r1": "#26313f",
            "f ()": "#26332a",
            "point": "#352a31",
            "people": "#353024",
            "AUX": "#2f2a3a",
        }
        for needle, color in expected.items():
            with self.subTest(construct=needle):
                self.assertEqual(self._background_at(self.source.index(needle)), color)


if __name__ == "__main__":
    unittest.main()
