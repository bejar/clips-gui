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

# Subtle backgrounds marking whole constructs (readability first).
_LIGHT_BACKGROUNDS = {
    "defrule": "#eef3fc",
    "deffunction": "#eef8ee",
    "defclass": "#fdf0f4",
    "definstances": "#fdf6e3",
    "defmodule": "#f3eefc",
}
_DARK_BACKGROUNDS = {
    "defrule": "#26313f",
    "deffunction": "#26332a",
    "defclass": "#352a31",
    "definstances": "#353024",
    "defmodule": "#2f2a3a",
}
_TINTED_CONSTRUCTS = tuple(_LIGHT_BACKGROUNDS)


def _skip_string(text: str, start: int) -> int:
    """Index just past the string literal that starts at ``start``."""
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == '"':
            return index + 1
        index += 1
    return len(text)


def _matching_paren(text: str, start: int) -> int | None:
    """Index just past the parenthesis closing the one at ``start``.

    Strings and ``;`` comments are ignored.
    """
    depth = 0
    in_string = False
    escaped = False
    in_comment = False
    for index in range(start, len(text)):
        char = text[index]
        if in_comment:
            if char == "\n":
                in_comment = False
            continue
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == ";":
            in_comment = True
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index + 1
    return None


def _construct_at(text: str, index: int) -> str | None:
    for keyword in _TINTED_CONSTRUCTS:
        prefix = "(" + keyword
        if not text.startswith(prefix, index):
            continue
        after = index + len(prefix)
        if after >= len(text) or text[after].isspace():
            return keyword
    return None


def construct_spans(text: str) -> list[tuple[int, int, str]]:
    """Character spans of ``defrule`` / ``deffunction`` constructs.

    Returns ``(start, end, kind)`` with ``end`` just past the closing
    parenthesis. Matches inside strings and comments are ignored.
    """
    spans: list[tuple[int, int, str]] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == '"':
            index = _skip_string(text, index)
            continue
        if char == ";":
            newline = text.find("\n", index)
            index = len(text) if newline < 0 else newline + 1
            continue
        kind = _construct_at(text, index) if char == "(" else None
        if kind is not None:
            end = _matching_paren(text, index) or len(text)
            spans.append((index, end, kind))
            index = end
            continue
        index += 1
    return spans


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
        self._spans: list[tuple[int, int, str]] | None = None
        self._spans_length = -1
        # revision() is not reliable here: Qt may highlight while a document
        # change is still being applied, so invalidate on every change instead.
        document.contentsChange.connect(self._invalidate_spans)
        self._rebuild_rules()

    def _invalidate_spans(self, *_args) -> None:
        self._spans = None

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

    def _current_spans(self) -> list[tuple[int, int, str]]:
        """Construct spans, recomputed only when the document changed."""
        text = self.document().toPlainText()
        if self._spans is None or len(text) != self._spans_length:
            self._spans = construct_spans(text)
            self._spans_length = len(text)
        return self._spans

    def highlightBlock(self, text: str) -> None:  # noqa: N802 (Qt override)
        block_start = self.currentBlock().position()
        block_end = block_start + len(text)
        backgrounds = _DARK_BACKGROUNDS if self._dark else _LIGHT_BACKGROUNDS
        active = [
            (max(start, block_start), min(end, block_end), kind)
            for start, end, kind in self._current_spans()
            if start < block_end and end > block_start
        ]
        for start, end, kind in active:
            if end <= start:
                continue
            tint = QTextCharFormat()
            tint.setBackground(QColor(backgrounds[kind]))
            self.setFormat(start - block_start, end - start, tint)
        for pattern, text_format in self._rules:
            iterator = pattern.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()
                text_format = QTextCharFormat(text_format)
                position = block_start + match.capturedStart()
                for start, end, kind in active:
                    if start <= position < end:
                        text_format.setBackground(QColor(backgrounds[kind]))
                        break
                self.setFormat(match.capturedStart(), match.capturedLength(), text_format)
