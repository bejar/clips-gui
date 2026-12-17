"""Integrated CLIPS-style console: output transcript with a live prompt."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontDatabase,
    QKeyEvent,
    QKeySequence,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget

from .highlighter import is_dark_palette

_MAX_BLOCKS = 10_000
PROMPT = "CLIPS> "


class CliConsole(QPlainTextEdit):
    """A terminal-like widget: output transcript with a live prompt line.

    The widget itself is read-only; keystrokes edit an in-memory input buffer
    rendered after the prompt at the end of the transcript, like the CLIPS CLI.
    Output arriving from the engine is inserted before the prompt.
    """

    commandSubmitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.setUndoRedoEnabled(False)
        self.setMaximumBlockCount(_MAX_BLOCKS)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        self._dark = is_dark_palette(self.palette())
        self._input_enabled = True
        self._buffer = ""
        self._cursor = 0
        self._history: list[str] = []
        self._history_pos = 0
        self._line: list[str] = []
        self._line_cursor = 0
        self._line_error = False
        self._open_prompt_line()

    # -- transcript --------------------------------------------------------

    def append_output(self, text: str) -> None:
        self._append(text, error=False)

    def append_error(self, text: str) -> None:
        self._append(text, error=True)

    def _append(self, text: str, *, error: bool) -> None:
        """Feed engine output through a minimal terminal line model.

        ``\\r`` returns to the start of the in-progress line so later text
        overwrites it (as in a terminal), ``\\n`` commits the line. Only
        complete lines are shown, matching how the prompt is kept last.
        """
        if not text:
            return
        for char in text:
            if char == "\r":
                self._line_cursor = 0
            elif char == "\n":
                self._emit_line(error)
            else:
                if self._line_cursor < len(self._line):
                    self._line[self._line_cursor] = char
                else:
                    self._line.append(char)
                self._line_cursor += 1
        if self._line:
            self._line_error = error

    def _emit_line(self, error: bool | None = None) -> None:
        if error is None:
            error = self._line_error
        line = "".join(self._line)
        self._line.clear()
        self._line_cursor = 0
        self._line_error = False
        self._insert_before_prompt(line + "\n", error)

    def flush_pending(self) -> None:
        """Commit any unfinished output line (terminating it with a newline)."""
        if self._line:
            self._emit_line()

    def _insert_before_prompt(self, text: str, error: bool) -> None:
        block = self.document().lastBlock()
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        text_format = QTextCharFormat()
        if error:
            text_format.setForeground(QColor("#e06c75" if self._dark else "#b00020"))
        cursor.insertText(text, text_format)
        scrollbar = self.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def clear(self) -> None:  # noqa: N802 (Qt override)
        super().clear()
        self._line.clear()
        self._line_cursor = 0
        self._line_error = False
        self._open_prompt_line()

    # -- prompt and input --------------------------------------------------

    @property
    def input_text(self) -> str:
        return self._buffer

    def focus_input(self) -> None:
        self.setFocus()
        self._rewrite_prompt()

    def set_input_enabled(self, enabled: bool) -> None:
        self._input_enabled = enabled
        if enabled:
            self.flush_pending()

    def _open_prompt_line(self, new_block: bool = False) -> None:
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if new_block:
            cursor.insertBlock()
        self._buffer = ""
        self._cursor = 0
        self._rewrite_prompt()

    def _rewrite_prompt(self) -> None:
        block = self.document().lastBlock()
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.movePosition(
            QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor
        )
        cursor.insertText(PROMPT + self._buffer)
        cursor.setPosition(block.position() + len(PROMPT) + self._cursor)
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def _insert_text(self, text: str) -> None:
        text = "".join(char for char in text if char.isprintable())
        if not text:
            return
        self._buffer = self._buffer[: self._cursor] + text + self._buffer[self._cursor :]
        self._cursor += len(text)
        self._rewrite_prompt()

    def _history_move(self, direction: int) -> None:
        if not self._history:
            return
        position = max(0, min(len(self._history), self._history_pos + direction))
        self._history_pos = position
        self._buffer = "" if position == len(self._history) else self._history[position]
        self._cursor = len(self._buffer)
        self._rewrite_prompt()

    def _submit(self) -> None:
        command = self._buffer
        if not command.strip():
            return
        self._history.append(command)
        self._history_pos = len(self._history)
        # Keep the typed line as transcript and open a fresh prompt.
        self._open_prompt_line(new_block=True)
        self.commandSubmitted.emit(command)

    # -- key handling ------------------------------------------------------

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt override)
        key = event.key()
        modifiers = event.modifiers()

        if key == Qt.Key.Key_C and modifiers == Qt.KeyboardModifier.ControlModifier:
            if self.textCursor().hasSelection():
                super().keyPressEvent(event)
            elif self._input_enabled:
                self._buffer = ""
                self._cursor = 0
                self._rewrite_prompt()
            return

        if event.matches(QKeySequence.StandardKey.Copy) or event.matches(
            QKeySequence.StandardKey.SelectAll
        ):
            super().keyPressEvent(event)
            return

        if not self._input_enabled:
            return

        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._submit()
            return
        if key == Qt.Key.Key_Up:
            self._history_move(-1)
            return
        if key == Qt.Key.Key_Down:
            self._history_move(1)
            return
        if key == Qt.Key.Key_Left:
            self._cursor = max(0, self._cursor - 1)
            self._rewrite_prompt()
            return
        if key == Qt.Key.Key_Right:
            self._cursor = min(len(self._buffer), self._cursor + 1)
            self._rewrite_prompt()
            return
        if key == Qt.Key.Key_Home:
            self._cursor = 0
            self._rewrite_prompt()
            return
        if key == Qt.Key.Key_End:
            self._cursor = len(self._buffer)
            self._rewrite_prompt()
            return
        if key == Qt.Key.Key_Backspace:
            if self._cursor > 0:
                self._buffer = (
                    self._buffer[: self._cursor - 1] + self._buffer[self._cursor :]
                )
                self._cursor -= 1
                self._rewrite_prompt()
            return
        if key == Qt.Key.Key_Delete:
            if self._cursor < len(self._buffer):
                self._buffer = (
                    self._buffer[: self._cursor] + self._buffer[self._cursor + 1 :]
                )
                self._rewrite_prompt()
            return
        if event.matches(QKeySequence.StandardKey.Paste):
            self._insert_text(
                QApplication.clipboard().text().replace("\r", " ").replace("\n", " ")
            )
            return

        # Printable text covers regular typing and AltGr combinations
        # (e.g. @, # on Spanish keyboards) while ignoring control characters.
        text = event.text()
        if text and text.isprintable():
            self._insert_text(text)
