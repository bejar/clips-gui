"""Integrated CLIPS-style console: output transcript with a live prompt."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QSettings, Qt, Signal
from PySide6.QtGui import (
    QAction,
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
STDIN_PROMPT = "> "

FONT_SIZE_KEY = "ui/console-font-size"
MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 32


class CliConsole(QPlainTextEdit):
    """A terminal-like widget: output transcript with a live prompt line.

    The widget itself is read-only; keystrokes edit an in-memory input buffer
    rendered after the prompt at the end of the transcript, like the CLIPS CLI.
    Output arriving from the engine is inserted before the prompt.
    """

    commandSubmitted = Signal(str)
    inputProvided = Signal(str)  # a line of stdin for (readline) / (read)

    def __init__(self, parent: QWidget | None = None, settings: QSettings | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.setUndoRedoEnabled(False)
        self.setMaximumBlockCount(_MAX_BLOCKS)
        self.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))

        self._settings = settings
        default_size = self.font().pointSize()
        self._default_font_size = default_size if default_size > 0 else 10
        self._font_size = self._default_font_size
        stored = settings.value(FONT_SIZE_KEY, self._default_font_size) if settings else None
        if stored is not None:
            try:
                self._font_size = int(stored)
            except (TypeError, ValueError):
                self._font_size = self._default_font_size
        self._font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, self._font_size))

        self._create_zoom_actions()
        self._apply_font_size()

        self._dark = is_dark_palette(self.palette())
        self._input_enabled = True
        self._buffer = ""
        self._cursor = 0
        self._history: list[str] = []
        self._history_pos = 0
        self._line: list[str] = []
        self._line_cursor = 0
        self._line_error = False
        self._prompt_prefix = PROMPT
        self._stdin_mode = False
        self._open_prompt_line()

    # -- font size ---------------------------------------------------------

    def _create_zoom_actions(self) -> None:
        self._zoom_in_action = QAction(self.tr("Increase Font Size"), self)
        self._zoom_in_action.setShortcut(QKeySequence(QKeySequence.StandardKey.ZoomIn))
        self._zoom_in_action.triggered.connect(self.increase_font_size)
        self._zoom_out_action = QAction(self.tr("Decrease Font Size"), self)
        self._zoom_out_action.setShortcut(QKeySequence(QKeySequence.StandardKey.ZoomOut))
        self._zoom_out_action.triggered.connect(self.decrease_font_size)
        self._zoom_reset_action = QAction(self.tr("Reset Font Size"), self)
        self._zoom_reset_action.setShortcut(QKeySequence("Ctrl+0"))
        self._zoom_reset_action.triggered.connect(self.reset_font_size)
        for action in (
            self._zoom_in_action,
            self._zoom_out_action,
            self._zoom_reset_action,
        ):
            action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            self.addAction(action)

    def font_size(self) -> int:
        return self._font_size

    def set_font_size(self, size: int) -> None:
        self._font_size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, size))
        self._apply_font_size()
        if self._settings is not None:
            self._settings.setValue(FONT_SIZE_KEY, self._font_size)
            self._settings.sync()

    def increase_font_size(self) -> None:
        self.set_font_size(self._font_size + 1)

    def decrease_font_size(self) -> None:
        self.set_font_size(self._font_size - 1)

    def reset_font_size(self) -> None:
        self.set_font_size(self._default_font_size)

    def _apply_font_size(self) -> None:
        font = self.font()
        font.setPointSize(self._font_size)
        self.setFont(font)
        self._zoom_in_action.setEnabled(self._font_size < MAX_FONT_SIZE)
        self._zoom_out_action.setEnabled(self._font_size > MIN_FONT_SIZE)
        self._zoom_reset_action.setEnabled(self._font_size != self._default_font_size)

    def set_dark(self, dark: bool) -> None:
        """Remember the color scheme used for error output."""
        self._dark = dark

    def changeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.set_dark(is_dark_palette(self.palette()))

    def contextMenuEvent(self, event) -> None:  # noqa: N802 (Qt override)
        menu = self.createStandardContextMenu()
        menu.addSeparator()
        menu.addAction(self._zoom_in_action)
        menu.addAction(self._zoom_out_action)
        menu.addAction(self._zoom_reset_action)
        menu.exec(event.globalPos())

    def wheelEvent(self, event) -> None:  # noqa: N802 (Qt override)
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.increase_font_size()
            elif event.angleDelta().y() < 0:
                self.decrease_font_size()
            event.accept()
            return
        super().wheelEvent(event)

    # -- transcript --------------------------------------------------------

    def append_output(self, text: str) -> None:
        self._append(text, error=False)

    def append_error(self, text: str) -> None:
        self._append(text, error=True)

    def echo_command(self, command: str) -> None:
        """Show a command in the transcript as if the user had typed it."""
        self.append_output(f"{PROMPT}{command}\n")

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

    def begin_stdin(self) -> None:
        """Switch the live prompt to stdin mode for ``(readline)`` / ``(read)``."""
        self._stdin_mode = True
        self._prompt_prefix = STDIN_PROMPT
        self._buffer = ""
        self._cursor = 0
        self._rewrite_prompt()
        self.set_input_enabled(True)

    def end_stdin(self) -> None:
        """Return the live prompt to normal command mode."""
        if not self._stdin_mode:
            return
        self._stdin_mode = False
        self._prompt_prefix = PROMPT
        self._buffer = ""
        self._cursor = 0
        self._rewrite_prompt()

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
        cursor.insertText(self._prompt_prefix + self._buffer)
        cursor.setPosition(block.position() + len(self._prompt_prefix) + self._cursor)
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
        if self._stdin_mode:
            line = self._buffer
            # Keep the typed line as transcript and wait for the next request
            # (another readline call or the command finishing).
            self._open_prompt_line(new_block=True)
            self.set_input_enabled(False)
            self.inputProvided.emit(line)
            return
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
