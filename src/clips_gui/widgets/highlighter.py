"""Syntax highlighting for CLIPS source code."""

from __future__ import annotations

import re

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import (
    QColor,
    QFont,
    QPalette,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)

CONSTRUCT_KEYWORDS = [
    "defrule",
    "deffacts",
    "deftemplate",
    "defglobal",
    "deffunction",
    "defgeneric",
    "defmethod",
    "defclass",
    "definstances",
    "defmodule",
    "defquery",
    "message-handler",
]

FUNCTION_KEYWORDS = [
    "assert",
    "retract",
    "modify",
    "duplicate",
    "bind",
    "if",
    "then",
    "else",
    "while",
    "progn",
    "and",
    "or",
    "not",
    "exists",
    "forall",
    "test",
    "printout",
    "println",
    "return",
    "break",
    "halt",
    "run",
    "reset",
    "clear",
    "load",
    "save",
    "watch",
    "unwatch",
    "matches",
    "set-break",
    "remove-break",
    "focus",
    "pop-focus",
    "agenda",
    "facts",
    "rules",
    "str-assert",
    "open",
    "close",
    "format",
    "eval",
    "build",
    "switch",
    "case",
    "do-while",
    "loop-for-count",
    "random",
    "seed",
]

CONSTANTS = ["TRUE", "FALSE", "nil", "crlf", "cr", "lf", "tab", "eof"]

_LIGHT_COLORS = {
    "comment": "#6a737d",
    "string": "#a31515",
    "construct": "#0000c0",
    "function": "#795e26",
    "number": "#098658",
    "variable": "#001080",
    "global": "#871094",
    "operator": "#af00db",
    "constant": "#0070c1",
}

_DARK_COLORS = {
    "comment": "#6a9955",
    "string": "#ce9178",
    "construct": "#569cd6",
    "function": "#dcdcaa",
    "number": "#b5cea8",
    "variable": "#9cdcfe",
    "global": "#c586c0",
    "operator": "#c586c0",
    "constant": "#4fc1ff",
}


def is_dark_palette(palette: QPalette) -> bool:
    """Return ``True`` when the palette is a dark colour scheme."""
    return palette.color(QPalette.ColorRole.Base).lightness() < 128


def _text_format(color: str, *, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        fmt.setFontItalic(True)
    return fmt


def _word_pattern(words: list[str]) -> QRegularExpression:
    """Match one of ``words`` as a whole token (CLIPS names may contain '-')."""
    alternation = "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))
    return QRegularExpression(rf"(?<![\w-])(?:{alternation})(?![\w-])")


class ClipsHighlighter(QSyntaxHighlighter):
    """Line-based CLIPS syntax highlighting."""

    def __init__(self, document: QTextDocument, dark: bool = False) -> None:
        super().__init__(document)
        self._dark = dark
        self._rules: list[tuple[QRegularExpression, QTextCharFormat]] = []
        self._rebuild_rules()

    @property
    def is_dark(self) -> bool:
        return self._dark

    def set_dark(self, dark: bool) -> None:
        """Switch the color scheme and refresh the document."""
        if dark == self._dark:
            return
        self._dark = dark
        self._rebuild_rules()
        self.rehighlight()

    def _rebuild_rules(self) -> None:
        colors = _DARK_COLORS if self._dark else _LIGHT_COLORS

        def fmt(key: str, **kwargs: bool) -> QTextCharFormat:
            return _text_format(colors[key], **kwargs)

        # Later rules win on overlap, so strings and comments come last.
        self._rules = [
            (QRegularExpression(r"(?<![\w-])-?\d+(?:\.\d+)?(?![\w-])"), fmt("number")),
            (QRegularExpression(r"\$\?[A-Za-z_][\w\-]*|\?[A-Za-z_][\w\-]*"), fmt("variable")),
            (QRegularExpression(r"\*[\w\-]+\*"), fmt("global")),
            (_word_pattern(CONSTRUCT_KEYWORDS), fmt("construct", bold=True)),
            (_word_pattern(FUNCTION_KEYWORDS), fmt("function")),
            (_word_pattern(CONSTANTS), fmt("constant")),
            (QRegularExpression(r"=>|<-"), fmt("operator", bold=True)),
            (QRegularExpression(r'"(?:\\.|[^"\\])*"'), fmt("string")),
            (QRegularExpression(r";.*"), fmt("comment", italic=True)),
        ]

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt override)
        for pattern, text_format in self._rules:
            iterator = pattern.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), text_format)
