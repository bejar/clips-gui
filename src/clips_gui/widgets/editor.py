"""Code editor with a line-number gutter."""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QRect, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QPainter,
    QPalette,
    QTextCursor,
    QTextDocument,
    QTextFormat,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from .completion import CompletionAssistant
from .highlighter import ClipsHighlighter, is_dark_palette


class LineNumberArea(QWidget):
    """Gutter next to the editor drawing block numbers."""

    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt override)
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt override)
        self._editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    """Plain-text editor tuned for editing CLIPS source."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        self.setFont(font)
        self.setTabStopDistance(QFontMetricsF(font).horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setPlaceholderText(
            self.tr("Write CLIPS code here, then use CLIPS > Load Buffer...")
        )
        self.setCenterOnScroll(True)

        self._rule_selection: QTextEdit.ExtraSelection | None = None
        self._rule_name: str | None = None

        self._line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._highlight_current_line)

        self.highlighter = ClipsHighlighter(self.document(), is_dark_palette(self.palette()))
        self._completion = CompletionAssistant(self)
        self._update_line_number_area_width()
        self._highlight_current_line()

    def keyPressEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if self._completion.key_press(event):
            event.accept()
            return
        super().keyPressEvent(event)
        self._completion.after_key(event)

    def set_autocomplete_enabled(self, enabled: bool) -> None:
        """Turn keyword completion in the editor on or off."""
        self._completion.set_enabled(enabled)

    def set_dark(self, dark: bool) -> None:
        """Apply the dark or light color scheme."""
        self.highlighter.set_dark(dark)
        self._update_extra_selections()

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.set_dark(is_dark_palette(self.palette()))

    # -- line number gutter ------------------------------------------------

    def line_number_area_width(self) -> int:
        digits = max(1, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_line_number_area_width(self, *_args) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(0, rect.y(), self._line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_line_number_area_width()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        contents = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(contents.left(), contents.top(), self.line_number_area_width(), contents.height())
        )

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self._line_number_area)
        painter.fillRect(event.rect(), self.palette().color(QPalette.ColorRole.Window))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        offset = self.contentOffset()
        top = int(self.blockBoundingGeometry(block).translated(offset).top())
        bottom = top + int(self.blockBoundingRect(block).height())
        height = self.fontMetrics().height()
        painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.drawText(
                    0,
                    top,
                    self._line_number_area.width() - 6,
                    height,
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + int(self.blockBoundingRect(block).height())
            block_number += 1

    # -- current line and rule highlight -----------------------------------

    def _highlight_current_line(self) -> None:
        self._update_extra_selections()

    def _update_extra_selections(self) -> None:
        selections: list[QTextEdit.ExtraSelection] = []
        if not self.isReadOnly():
            current = QTextEdit.ExtraSelection()
            current.format.setBackground(self.palette().color(QPalette.ColorRole.AlternateBase))
            current.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            current.cursor = self.textCursor()
            current.cursor.clearSelection()
            selections.append(current)
        if self._rule_selection is not None:
            selections.append(self._rule_selection)
        selections.extend(self._paren_highlight_selections())
        self.setExtraSelections(selections)

    @property
    def highlighted_rule(self) -> str | None:
        return self._rule_name

    def highlight_rule(self, rule_name: str) -> bool:
        """Highlight the ``defrule`` construct for ``rule_name`` in the source."""
        span = self.find_rule_construct(rule_name)
        if span is None:
            return False
        start, end = span
        cursor = QTextCursor(self.document())
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        selection = QTextEdit.ExtraSelection()
        selection.cursor = cursor
        selection.format.setBackground(self._rule_highlight_color())
        self._rule_selection = selection
        self._rule_name = rule_name
        self._reveal_position(start)
        self._update_extra_selections()
        return True

    def clear_rule_highlight(self) -> None:
        if self._rule_selection is None:
            return
        self._rule_selection = None
        self._rule_name = None
        self._update_extra_selections()

    def find_rule_construct(self, rule_name: str) -> tuple[int, int] | None:
        """Character span of the ``defrule`` construct for ``rule_name``.

        Accepts module-qualified names (``MAIN::greet``) and balances
        parentheses, ignoring strings and comments.
        """
        name = rule_name.split("::")[-1]
        text = self.toPlainText()
        match = re.search(r"\(\s*defrule\s+" + re.escape(name) + r"(?=[\s)])", text)
        if match is None:
            return None
        end = self._matching_paren(text, match.start())
        return match.start(), end if end is not None else match.end()

    @staticmethod
    def _matching_paren(text: str, start: int) -> int | None:
        """Index just past the parenthesis closing the one at ``start``."""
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

    def _reveal_position(self, position: int) -> None:
        """Center a text position in the viewport without moving the cursor."""
        block = self.document().findBlock(position)
        if not block.isValid():
            return
        rect = self.blockBoundingGeometry(block).translated(self.contentOffset())
        offset = rect.top() + rect.height() / 2 - self.viewport().height() / 2
        scrollbar = self.verticalScrollBar()
        scrollbar.setValue(max(0, int(scrollbar.value() + offset)))

    def _rule_highlight_color(self) -> QColor:
        return QColor("#4a4022") if is_dark_palette(self.palette()) else QColor("#fff3c4")

    # -- parenthesis matching ----------------------------------------------

    def find_matching_paren(self, position: int) -> tuple[int, int] | None:
        """Pair of character indices for the parenthesis adjacent to ``position``.

        The character before the cursor is preferred over the one under it.
        Returns ``None`` when there is no adjacent parenthesis or it has no
        match.
        """
        text = self.toPlainText()
        index = self._adjacent_paren(text, position)
        if index is None:
            return None
        return self._match_paren(text, index)

    @staticmethod
    def _adjacent_paren(text: str, position: int) -> int | None:
        for candidate in (position - 1, position):
            if 0 <= candidate < len(text) and text[candidate] in "()":
                return candidate
        return None

    def _match_paren(self, text: str, index: int) -> tuple[int, int] | None:
        if text[index] == "(":
            end = self._matching_paren(text, index)
            return None if end is None else (index, end - 1)
        opener = self._matching_opener(text, index)
        return None if opener is None else (opener, index)

    @staticmethod
    def _matching_opener(text: str, close_index: int) -> int | None:
        """Index of the '(' paired with the ')' at ``close_index``."""
        stack: list[int] = []
        in_string = False
        escaped = False
        in_comment = False
        for index in range(close_index + 1):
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
                stack.append(index)
            elif char == ")":
                if stack:
                    opener = stack.pop()
                    if index == close_index:
                        return opener
        return None

    def _paren_highlight_selections(self) -> list["QTextEdit.ExtraSelection"]:
        text = self.toPlainText()
        index = self._adjacent_paren(text, self.textCursor().position())
        if index is None:
            return []
        pair = self._match_paren(text, index)
        if pair is None:
            return [self._paren_selection(index, self._unmatched_paren_color())]
        color = self._matched_paren_color()
        return [self._paren_selection(position, color) for position in pair]

    def _paren_selection(self, index: int, color: QColor) -> "QTextEdit.ExtraSelection":
        selection = QTextEdit.ExtraSelection()
        cursor = QTextCursor(self.document())
        cursor.setPosition(index)
        cursor.setPosition(index + 1, QTextCursor.MoveMode.KeepAnchor)
        selection.cursor = cursor
        selection.format.setForeground(color)
        selection.format.setFontWeight(QFont.Weight.Bold)
        return selection

    def _matched_paren_color(self) -> QColor:
        return QColor("#ffd166") if is_dark_palette(self.palette()) else QColor("#b45309")

    def _unmatched_paren_color(self) -> QColor:
        return QColor("#ff6b6b") if is_dark_palette(self.palette()) else QColor("#b00020")

    # -- search and replace ------------------------------------------------

    @staticmethod
    def _find_flags(case_sensitive: bool, backward: bool) -> QTextDocument.FindFlag:
        flags = QTextDocument.FindFlag(0)
        if case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if backward:
            flags |= QTextDocument.FindFlag.FindBackward
        return flags

    @staticmethod
    def _text_matches(selected: str, text: str, case_sensitive: bool) -> bool:
        if case_sensitive:
            return selected == text
        return selected.casefold() == text.casefold()

    def find_next(
        self, text: str, *, case_sensitive: bool = True, backward: bool = False
    ) -> bool:
        """Select the next occurrence of ``text``, wrapping around the document."""
        if not text:
            return False
        flags = self._find_flags(case_sensitive, backward)
        if self.find(text, flags):
            return True
        cursor = self.textCursor()
        cursor.movePosition(
            QTextCursor.MoveOperation.End
            if backward
            else QTextCursor.MoveOperation.Start
        )
        self.setTextCursor(cursor)
        return self.find(text, flags)

    def replace_current(
        self, text: str, replacement: str, *, case_sensitive: bool = True
    ) -> bool:
        """Replace the selection when it matches ``text``, then find the next one.

        Returns whether a replacement was made.
        """
        cursor = self.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n")
        replaced = bool(selected) and self._text_matches(selected, text, case_sensitive)
        if replaced:
            cursor.insertText(replacement)
            self.setTextCursor(cursor)
        self.find_next(text, case_sensitive=case_sensitive)
        return replaced

    def replace_all(
        self, text: str, replacement: str, *, case_sensitive: bool = True
    ) -> int:
        """Replace every occurrence of ``text``; returns how many were replaced."""
        if not text:
            return 0
        flags = self._find_flags(case_sensitive, backward=False)
        matches: list[tuple[int, int]] = []
        cursor = QTextCursor(self.document())
        while True:
            found = self.document().find(text, cursor, flags)
            if found.isNull():
                break
            matches.append((found.selectionStart(), found.selectionEnd()))
            cursor = found
        if not matches:
            return 0
        edit = self.textCursor()
        edit.beginEditBlock()
        # Apply from the end so earlier match positions stay valid.
        for start, end in reversed(matches):
            edit.setPosition(start)
            edit.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            edit.insertText(replacement)
        edit.endEditBlock()
        self.setTextCursor(edit)
        return len(matches)

    # -- navigation --------------------------------------------------------

    def goto_line(self, line: int) -> None:
        """Move the cursor to a 1-based line number and reveal it."""
        block = self.document().findBlockByNumber(max(0, line - 1))
        if not block.isValid():
            return
        self.setTextCursor(QTextCursor(block))
        self.centerCursor()
        self.setFocus()
