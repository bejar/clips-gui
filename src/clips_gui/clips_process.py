"""Drive the native CLIPS interpreter as a subprocess over a pty."""

from __future__ import annotations

import os
import queue
import re
import select
import shutil
import signal
import threading
import time
import uuid
from dataclasses import dataclass, field

import pexpect
from PySide6.QtCore import QObject, Signal

PROMPT = "CLIPS> "
_READ_SIZE = 4096
_POLL_SECONDS = 0.05
# How long the interpreter must be silent before we check whether it is
# blocked reading stdin (a ``(readline)`` / ``(read)`` call).
_INPUT_QUIET_SECONDS = 0.25
# read(2) syscall numbers for the architectures CLIPS runs on.
_READ_SYSCALLS = {"0", "3", "63"}

_AGENDA_LINE = re.compile(r"^\s*-?\d+\s+(?P<name>.+?): f-\d+\s*$", re.MULTILINE)


class ProcessError(RuntimeError):
    """Raised when the CLIPS interpreter cannot start or dies."""


def find_clips_binary(settings=None) -> str | None:
    """Locate the native CLIPS interpreter.

    Order: ``CLIPS_BINARY`` env var, saved setting, then ``clips`` on PATH.
    """
    candidates = []
    env_value = os.environ.get("CLIPS_BINARY")
    if env_value:
        candidates.append(env_value)
    if settings is not None:
        stored = settings.value("engine/binary")
        if stored:
            candidates.append(str(stored))
    for candidate in candidates:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which("clips") or shutil.which("clips.exe")


def probe_clips_version(binary: str) -> str | None:
    """Return the version banner of an interpreter, or None if it won't run."""
    import subprocess

    try:
        completed = subprocess.run(
            [binary],
            input="(exit)\n",
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CLIPS \(([^)]+)\)", completed.stdout + completed.stderr)
    return match.group(1) if match else None


def agenda_head(agenda_text: str) -> str | None:
    """Rule name of the first activation in ``(agenda)`` output."""
    match = _AGENDA_LINE.search(agenda_text)
    return match.group("name").strip() if match else None


@dataclass
class _Command:
    kind: str  # "send" or "run"
    text: str = ""
    limit: int | None = None
    interactive: bool = False
    done: threading.Event = field(default_factory=threading.Event)
    output: str = ""
    error: str | None = None


class ClipsProcess(QObject):
    """Owns a native CLIPS child process on a worker thread.

    Blocking pty I/O happens on the worker thread; the GUI talks to it with
    ``send`` (synchronous) and ``run`` (asynchronous, streamed). A sentinel
    ``(printout ...)`` after every command makes prompt detection reliable.
    """

    output = Signal(str)
    input_requested = Signal()  # the interpreter is blocked reading stdin
    send_finished = Signal(str, str)  # output, error ("" when none)
    run_finished = Signal(bool)  # agenda exhausted
    run_paused = Signal()
    run_failed = Signal(str)
    run_stopped = Signal()
    rule_highlighted = Signal(str)

    def __init__(self, binary: str | None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._binary = binary
        self._queue: queue.Queue[_Command | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._child = None
        self._ready = threading.Event()
        self._start_error: str | None = None
        self._interrupt_requested = False
        self._interrupted = False
        self._stopping = threading.Event()
        self._input_lines: queue.Queue[str] = queue.Queue()

    @property
    def binary(self) -> str | None:
        return self._binary

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Start the child process, waiting until it is ready."""
        if self._thread is not None and self._thread.is_alive():
            return
        if not self._binary:
            raise ProcessError(
                "CLIPS interpreter not found. Install CLIPS or choose it in Settings."
            )
        self._ready.clear()
        self._start_error = None
        self._stopping.clear()
        self._interrupt_requested = False
        self._thread = threading.Thread(
            target=self._worker, name="clips-process", daemon=True
        )
        self._thread.start()
        if not self._ready.wait(timeout=10):
            raise ProcessError("The CLIPS interpreter did not start in time.")
        if self._start_error:
            raise ProcessError(self._start_error)

    def shutdown(self, timeout: float = 5.0) -> None:
        if self._thread is None:
            return
        self._stopping.set()
        self._interrupt_requested = True
        self._queue.put(None)
        self._thread.join(timeout)
        self._thread = None
        self._child = None

    def _worker(self) -> None:
        try:
            self._child = pexpect.spawn(
                self._binary,
                encoding=None,
                echo=False,
                timeout=None,
                dimensions=(60, 500),
            )
            self._child.delaybeforesend = 0
            self._handshake()
        except Exception as exc:  # pexpect and OS errors alike
            self._start_error = f"Could not start {self._binary}: {exc}"
            self._ready.set()
            return
        self._ready.set()
        try:
            while True:
                command = self._queue.get()
                if command is None:
                    break
                if command.kind == "run":
                    self._execute_run(command)
                else:
                    self._execute_send(command)
        finally:
            self._terminate_child()

    def _handshake(self) -> None:
        # Discard the banner and wait for a known sentinel.
        token = self._token()
        self._write(f'(printout t "{token}" crlf)')
        self._read_until(token)

    def _terminate_child(self) -> None:
        if self._child is None:
            return
        try:
            self._child.sendline("(exit)")
            self._child.expect(pexpect.EOF, timeout=3)
        except Exception:
            self._child.close(force=True)
        self._child = None

    # -- commands ----------------------------------------------------------

    def send(self, text: str) -> str:
        """Run a CLIPS command and return its output (blocking)."""
        self.start()
        command = _Command("send", text=text)
        self._queue.put(command)
        command.done.wait()
        if command.error:
            raise ProcessError(command.error)
        return command.output

    def send_async(self, text: str) -> None:
        """Queue a command without blocking; the result arrives via ``send_finished``.

        Unlike :meth:`send` this uses the interactive protocol (prompt
        detection instead of a sentinel), so a command that calls
        ``(readline)`` or ``(read)`` can receive stdin through
        :meth:`provide_input`.
        """
        self.start()
        self._queue.put(_Command("send", text=text, interactive=True))

    def provide_input(self, text: str) -> None:
        """Queue a stdin line for the interpreter (called from the GUI thread)."""
        self._input_lines.put(text)

    def run(self, limit: int | None = None) -> None:
        """Fire the agenda asynchronously (``limit`` for single-step)."""
        self.start()
        self._queue.put(_Command("run", limit=limit))

    def interrupt(self) -> None:
        """Ask a running agenda to stop (SIGINT through the pty)."""
        self._interrupt_requested = True

    def _execute_send(self, command: _Command) -> None:
        try:
            if command.interactive:
                self._write(command.text)
                command.output = self._read_interactive(stream=False)
            else:
                command.output = self._internal_send(command.text)
        except Exception as exc:
            command.error = str(exc)
        finally:
            command.done.set()
            if command.interactive:
                self.send_finished.emit(command.output, command.error or "")

    def _execute_run(self, command: _Command) -> None:
        self._interrupted = False
        before_head = agenda_head(self._internal_send("(agenda)"))
        try:
            if command.limit:
                self._write(f"(run {command.limit})")
            else:
                self._write("(run)")
            # No sentinel here: a rule calling (readline) would consume it as
            # input. The CLI prompt marks completion instead.
            self._read_interactive(stream=True)
        except Exception as exc:
            self.run_failed.emit(str(exc))
            self.run_stopped.emit()
            return
        finally:
            # A pause requested after the run ended must not leak into the
            # next one.
            self._interrupt_requested = False

        after_head = agenda_head(self._internal_send("(agenda)"))
        exhausted = after_head is None
        if self._interrupted:
            if after_head is not None:
                self.rule_highlighted.emit(after_head)
            self.run_paused.emit()
        else:
            if command.limit == 1 and before_head is not None and before_head != after_head:
                self.rule_highlighted.emit(before_head)
            elif after_head is not None:
                self.rule_highlighted.emit(after_head)
            self.run_finished.emit(exhausted)
        self.run_stopped.emit()

    def _internal_send(self, text: str) -> str:
        token = self._token()
        self._write(text)
        self._write(f'(printout t "{token}" crlf)')
        return self._read_until(token)

    # -- pty I/O -----------------------------------------------------------

    @staticmethod
    def _token() -> str:
        return f"[clips-gui-{uuid.uuid4().hex}]"

    def _write(self, text: str) -> None:
        self._child.sendline(text)

    def _read_until(self, token: str, stream: bool = False) -> str:
        buffer = ""
        fd = self._child.fileno()
        hold = max(len(token), len(PROMPT)) + 4
        seen_token = False
        head_text = ""
        while True:
            readable, _, _ = select.select([fd], [], [], _POLL_SECONDS)
            if not readable:
                continue
            data = os.read(fd, _READ_SIZE)
            if not data:
                raise ProcessError("The CLIPS interpreter exited unexpectedly.")
            buffer += data.decode("utf-8", errors="replace")
            if not seen_token and token in buffer:
                head_text, _, buffer = buffer.partition(token)
                seen_token = True
                if stream:
                    self._emit_stream(head_text)
                    return ""
            if seen_token and PROMPT in buffer:
                # Consume the prompt as well: leftover prompt text would
                # otherwise be mistaken for command completion by the next
                # interactive read.
                return self._clean(head_text)
            if stream and len(buffer) > hold:
                chunk, buffer = buffer[:-hold], buffer[-hold:]
                self._emit_stream(chunk)

    def _read_interactive(self, stream: bool) -> str:
        """Read until the CLI prompt returns, forwarding stdin on demand.

        Used for commands that may call ``(readline)`` / ``(read)``: the
        sentinel trick does not work there because the pending input would be
        consumed by the read. Completion is detected by the prompt at the end
        of the output while the child is blocked reading stdin.
        """
        buffer = ""
        fd = self._child.fileno()
        hold = len(PROMPT) + 4
        last_data = time.monotonic()
        # Drop stale stdin lines (e.g. one submitted just as a command ended).
        while True:
            try:
                self._input_lines.get_nowait()
            except queue.Empty:
                break
        while True:
            if self._interrupt_requested:
                self._interrupt_requested = False
                self._interrupted = True
                # The pty is in raw mode, so \x03 is not translated to SIGINT;
                # signal the interpreter directly instead.
                try:
                    os.kill(self._child.pid, signal.SIGINT)
                except OSError:
                    pass
            readable, _, _ = select.select([fd], [], [], _POLL_SECONDS)
            if readable:
                data = os.read(fd, _READ_SIZE)
                if not data:
                    raise ProcessError("The CLIPS interpreter exited unexpectedly.")
                buffer += data.decode("utf-8", errors="replace")
                last_data = time.monotonic()
                if buffer.endswith(PROMPT) and self._blocked_on_stdin():
                    return self._finish_interactive(buffer[: -len(PROMPT)], stream)
                if stream and len(buffer) > hold:
                    chunk, buffer = buffer[:-hold], buffer[-hold:]
                    self._emit_stream(chunk)
                continue
            if time.monotonic() - last_data < _INPUT_QUIET_SECONDS:
                continue
            if not self._blocked_on_stdin():
                continue
            if buffer.endswith(PROMPT):
                return self._finish_interactive(buffer[: -len(PROMPT)], stream)
            # The interpreter is waiting for stdin: show what it printed so
            # far (e.g. a prompt written by the script), then ask for a line.
            if buffer:
                if stream:
                    self._emit_stream(buffer)
                else:
                    self._flush_interactive(buffer)
                buffer = ""
            self.input_requested.emit()
            line = self._collect_stdin_line()
            if line is not None:
                self._child.sendline(line)
            last_data = time.monotonic()

    def _finish_interactive(self, text: str, stream: bool) -> str:
        if stream:
            self._emit_stream(text)
            return ""
        return self._clean(text)

    def _flush_interactive(self, text: str) -> None:
        """Show in-progress output before asking for stdin."""
        cleaned = self._clean(text)
        if cleaned:
            self.output.emit(cleaned)

    def _collect_stdin_line(self) -> str | None:
        """Wait for a stdin line from the GUI, aborting on interrupt/shutdown."""
        fd = self._child.fileno()
        while True:
            if self._stopping.is_set():
                raise ProcessError("The CLIPS interpreter was shut down.")
            if self._interrupt_requested:
                self._interrupt_requested = False
                self._interrupted = True
                try:
                    os.kill(self._child.pid, signal.SIGINT)
                except OSError:
                    pass
                return None
            try:
                return self._input_lines.get_nowait()
            except queue.Empty:
                pass
            readable, _, _ = select.select([fd], [], [], 0.1)
            if readable:
                # New output arrived: it may be the prompt, so go read it.
                return None

    def _blocked_on_stdin(self) -> bool:
        """Whether the child is blocked reading fd 0 (Linux /proc check)."""
        if self._child is None:
            return False
        pid = self._child.pid
        if not os.path.isdir("/proc/self"):
            # No /proc (non-Linux): fall back to the quiet-period heuristic.
            return True
        try:
            with open(f"/proc/{pid}/stat", encoding="ascii") as handle:
                state = handle.read().rsplit(")", 1)[1].split()[0]
            if state != "S":
                return False
            with open(f"/proc/{pid}/syscall", encoding="ascii") as handle:
                fields = handle.read().split()
        except (OSError, IndexError):
            return False
        return (
            len(fields) >= 2
            and fields[0] in _READ_SYSCALLS
            and fields[1] == "0x0"
        )

    def _emit_stream(self, text: str) -> None:
        cleaned = self._clean(text)
        if cleaned:
            self.output.emit(cleaned)

    @staticmethod
    def _clean(text: str) -> str:
        text = text.replace("\r\n", "\n").replace("\r", "")
        return text.replace(PROMPT, "")
