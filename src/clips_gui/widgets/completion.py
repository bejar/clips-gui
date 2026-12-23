"""Word completion for CLIPS source in the editor."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent, QTextCursor
from PySide6.QtWidgets import QApplication, QCompleter, QPlainTextEdit

from .highlighter import CONSTRUCT_KEYWORDS, CONSTANTS, FUNCTION_KEYWORDS

# Words the highlighter has no need to know about but users type often.
_EXTRA_KEYWORDS = [
    "batch*",
    "create$",
    "do-for-all-facts",
    "fact-index",
    "fact-slot-value",
    "get-focus",
    "instance-create",
    "length$",
    "load*",
    "lowcase",
    "member$",
    "nth$",
    "read",
    "readline",
    "save*",
    "send",
    "set-focus",
    "slot-insert$",
    "str-cat",
    "str-index",
    "str-length",
    "substring",
    "sym-cat",
    "upcase",
]

WORD_CHARACTERS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_?*$:&"
)

MIN_PREFIX_LENGTH = 2


def completion_words() -> list[str]:
    """Every CLIPS word offered by completion, sorted case-insensitively."""
    words = set(CONSTRUCT_KEYWORDS) | set(FUNCTION_KEYWORDS) | set(CONSTANTS)
    words.update(_EXTRA_KEYWORDS)
    return sorted(words, key=str.casefold)


def in_string_or_comment(text: str) -> bool:
    """Whether ``text`` (a line up to the cursor) ends inside a string or comment."""
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == ";":
            return True
    return in_string


def open_paren_depth(text: str) -> int:
    """Count unmatched ``(`` in ``text``, ignoring strings and comments."""
    depth = 0
    in_string = False
    escaped = False
    in_comment = False
    for char in text:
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
        elif char == ")" and depth > 0:
            depth -= 1
    return depth


class CompletionAssistant:
    """Popup word completion for a plain-text editor."""

    def __init__(self, editor: QPlainTextEdit) -> None:
        self._editor = editor
        self._enabled = True
        self._completer = QCompleter(completion_words(), editor)
        self._completer.setWidget(editor)
        self._completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setFilterMode(Qt.MatchFlag.MatchStartsWith)
        self._completer.setModelSorting(
            QCompleter.ModelSorting.CaseInsensitivelySortedModel
        )
        self._completer.activated.connect(self.insert)

    @property
    def completer(self) -> QCompleter:
        return self._completer

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        """Turn completion suggestions on or off."""
        self._enabled = enabled
        if not enabled:
            self.hide()

    _NAVIGATION_KEYS = (
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_PageUp,
        Qt.Key.Key_PageDown,
    )

    def key_press(self, event: QKeyEvent) -> bool:
        """Handle keys belonging to the open popup; returns whether consumed."""
        if self._skip_closing_paren(event):
            return True
        if not self._enabled:
            return False
        popup = self._completer.popup()
        if not popup.isVisible():
            return False
        key = event.key()
        if key in self._NAVIGATION_KEYS:
            forwarded = QKeyEvent(
                QKeyEvent.Type.KeyPress, key, event.modifiers(), event.text()
            )
            QApplication.sendEvent(popup, forwarded)
            return True
        if key not in (Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Tab):
            return False
        # currentCompletion() always returns the first match, so prefer the
        # row the user actually highlighted in the popup.
        index = popup.currentIndex()
        completion = index.data() if index.isValid() else self._completer.currentCompletion()
        self.insert(completion)
        return True

    def after_key(self, event: QKeyEvent) -> None:
        """Refresh the popup once the editor has processed ``event``."""
        text = event.text()
        if event.key() == Qt.Key.Key_Backspace or (
            text and text[-1] in WORD_CHARACTERS
        ):
            self.update()
        else:
            self.hide()

    def hide(self) -> None:
        self._completer.popup().hide()

    def update(self) -> None:
        """Open or refresh the popup for the word before the cursor."""
        if not self._enabled:
            self.hide()
            return
        prefix = self._prefix()
        if prefix is None:
            self.hide()
            return
        self._completer.setCompletionPrefix(prefix)
        if self._completer.completionCount() == 0:
            self.hide()
            return
        rect = self._editor.cursorRect()
        popup = self._completer.popup()
        width = popup.sizeHintForColumn(0) + popup.verticalScrollBar().sizeHint().width() + 4
        rect.setWidth(max(width, rect.width()))
        self._completer.complete(rect)

    def insert(self, completion: str) -> None:
        """Replace the typed prefix with ``completion``, closing an open paren."""
        if not completion:
            return
        self.hide()
        cursor = self._editor.textCursor()
        prefix_length = len(self._completer.completionPrefix())
        word_start = cursor.position() - prefix_length
        cursor.movePosition(
            QTextCursor.MoveOperation.Left,
            QTextCursor.MoveMode.KeepAnchor,
            prefix_length,
        )
        cursor.insertText(completion)
        if self._needs_closing_paren(word_start, cursor.position()):
            cursor.insertText(")")
            cursor.movePosition(QTextCursor.MoveOperation.Left)
        self._editor.setTextCursor(cursor)

    def _needs_closing_paren(self, word_start: int, end: int) -> bool:
        text = self._editor.toPlainText()
        if end < len(text) and text[end] == ")":
            return False
        return open_paren_depth(text[:word_start]) > 0

    def _skip_closing_paren(self, event: QKeyEvent) -> bool:
        """Move over an existing ``)`` instead of inserting a duplicate."""
        if event.text() != ")":
            return False
        cursor = self._editor.textCursor()
        if cursor.hasSelection():
            return False
        text = cursor.block().text()
        offset = cursor.positionInBlock()
        if offset >= len(text) or text[offset] != ")":
            return False
        self.hide()
        cursor.movePosition(QTextCursor.MoveOperation.Right)
        self._editor.setTextCursor(cursor)
        return True

    def _prefix(self) -> str | None:
        if self._editor.isReadOnly():
            return None
        cursor = self._editor.textCursor()
        if cursor.hasSelection():
            return None
        text = cursor.block().text()[: cursor.positionInBlock()]
        if in_string_or_comment(text):
            return None
        start = len(text)
        while start > 0 and text[start - 1] in WORD_CHARACTERS:
            start -= 1
        prefix = text[start:]
        if len(prefix) < MIN_PREFIX_LENGTH or prefix[0].isdigit():
            return None
        return prefix
