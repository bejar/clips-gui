"""Facade over the native CLIPS interpreter, exposed to the GUI as Qt signals."""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from .clips_process import ClipsProcess, ProcessError, find_clips_binary


class EngineError(RuntimeError):
    """Raised when CLIPS reports an error or the interpreter is unavailable."""


@dataclass(frozen=True)
class FactInfo:
    """Plain snapshot of a CLIPS fact, for the fact browser."""

    index: int
    template: str
    content: str
    implied: bool


@dataclass(frozen=True)
class ActivationInfo:
    """Plain snapshot of an agenda activation."""

    rule: str
    salience: int


_ERROR_MARKER = re.compile(r"^\[[A-Z]+\d+\]|^ERROR:", re.MULTILINE)
_FACT_LINE = re.compile(r"^f-(\d+)\s+(.*)$")
_AGENDA_LINE = re.compile(r"^\s*(?P<salience>-?\d+)\s+(?P<name>.+?): f-\d+\s*$")
_TOTAL_LINE = re.compile(r"^For a total of (\d+)", re.MULTILINE)
_INSTANCE_LINE = re.compile(r"^\[\S+\]", re.MULTILINE)
_TEMPLATE_NAME = re.compile(r"\(\s*([^\s()]+)")


def parse_facts(text: str) -> list[FactInfo]:
    """Parse ``(facts)`` output into snapshots."""
    facts = []
    for line in text.splitlines():
        match = _FACT_LINE.match(line)
        if match is None:
            continue
        content = match.group(2).strip()
        template = _TEMPLATE_NAME.match(content)
        facts.append(
            FactInfo(
                index=int(match.group(1)),
                template=template.group(1) if template else "",
                content=content,
                implied=False,
            )
        )
    return facts


def parse_agenda(text: str) -> list[ActivationInfo]:
    """Parse ``(agenda)`` output into snapshots."""
    activations = []
    for line in text.splitlines():
        match = _AGENDA_LINE.match(line)
        if match is not None:
            activations.append(
                ActivationInfo(
                    rule=match.group("name").strip(),
                    salience=int(match.group("salience")),
                )
            )
    return activations


def parse_rule_names(text: str) -> list[str]:
    """Parse ``(list-defrules)`` output into rule names."""
    names = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("For a total of"):
            continue
        names.append(line)
    return names


def parse_instance_count(text: str) -> int:
    """Count instances in ``(instances)`` output."""
    match = _TOTAL_LINE.search(text)
    if match is not None:
        return int(match.group(1))
    return len(_INSTANCE_LINE.findall(text))


def quote_clips_string(value: str) -> str:
    """Escape a value for use inside a CLIPS string literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"')


def has_error_marker(text: str) -> bool:
    """True when CLIPS output contains an error report."""
    return _ERROR_MARKER.search(text) is not None


class Engine(QObject):
    """Owns the native CLIPS interpreter and exposes it to the GUI.

    The interpreter runs as a child process (see
    :class:`~clips_gui.clips_process.ClipsProcess`). Its output is re-emitted
    through :attr:`output` / :attr:`error`, and the agenda runs on a worker
    thread whose lifecycle is exposed through the ``run_*`` signals.
    """

    output = Signal(str)
    error = Signal(str)
    input_requested = Signal()  # interpreter is blocked on (readline)/(read)
    console_command_finished = Signal(str, str)  # output, error ("" when none)

    run_started = Signal()
    run_finished = Signal(bool)  # agenda exhausted?
    run_paused = Signal()
    run_failed = Signal(str)
    run_stopped = Signal()  # worker is fully done
    rule_highlighted = Signal(str)  # rule to reveal in the source editor

    def __init__(self, binary: str | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._binary = binary or find_clips_binary()
        self._running = False
        self._process = self._create_process(self._binary)

    def _create_process(self, binary: str | None) -> ClipsProcess:
        process = ClipsProcess(binary, self)
        process.output.connect(self.output)
        process.input_requested.connect(self.input_requested)
        process.send_finished.connect(self.console_command_finished)
        process.run_finished.connect(self._on_process_run_finished)
        process.run_paused.connect(self._on_process_run_paused)
        process.run_failed.connect(self._on_process_run_failed)
        process.run_stopped.connect(self._on_process_run_stopped)
        process.rule_highlighted.connect(self.rule_highlighted)
        return process

    @property
    def binary(self) -> str | None:
        """Path of the configured CLIPS interpreter."""
        return self._binary

    def set_binary(self, binary: str | None) -> None:
        """Swap the interpreter (restarts the child process)."""
        if self._running:
            raise EngineError(
                self.tr("Cannot change the interpreter while rules are running.")
            )
        self._process.shutdown()
        self._process.deleteLater()
        self._binary = binary or find_clips_binary()
        self._process = self._create_process(self._binary)

    @property
    def is_running(self) -> bool:
        return self._running

    # -- worker signal handlers -------------------------------------------

    @Slot(bool)
    def _on_process_run_finished(self, exhausted: bool) -> None:
        self.run_finished.emit(exhausted)

    @Slot()
    def _on_process_run_paused(self) -> None:
        self.run_paused.emit()

    @Slot(str)
    def _on_process_run_failed(self, message: str) -> None:
        self.run_failed.emit(message)

    @Slot()
    def _on_process_run_stopped(self) -> None:
        self._running = False
        self.run_stopped.emit()

    # -- helpers -----------------------------------------------------------

    def _ensure_idle(self) -> None:
        if self._running:
            raise EngineError(self.tr("The agenda is running; pause it first."))

    def _send(self, command: str) -> str:
        try:
            return self._process.send(command)
        except ProcessError as exc:
            raise EngineError(str(exc)) from exc

    def _send_and_show(self, command: str) -> str:
        text = self._send(command)
        if text.strip():
            if _ERROR_MARKER.search(text):
                self.error.emit(text)
            else:
                self.output.emit(text)
        return text

    # -- database commands -------------------------------------------------

    def load_text(self, text: str) -> None:
        """Load constructs from an editor buffer, keeping the current ones."""
        self._ensure_idle()
        fd, path = tempfile.mkstemp(prefix="clips-gui-", suffix=".clp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            self._load_path(path, display_path="<editor buffer>")
        finally:
            os.unlink(path)

    def load_file(self, path: Path) -> None:
        """Load constructs from a CLIPS file on disk, keeping the current ones.

        A program can be loaded as several consecutive files; use
        :meth:`clear` to start from scratch.
        """
        self._ensure_idle()
        self._load_path(str(path), display_path=str(path))

    def _load_path(self, path: str, display_path: str) -> None:
        response = self._send(f'(load "{quote_clips_string(path)}")')
        stripped = response.strip()
        succeeded = not stripped or stripped.splitlines()[-1].strip() == "TRUE"
        message = response.replace(path, display_path)
        if not succeeded:
            lines = message.strip().splitlines()
            if lines and lines[-1].strip() == "FALSE":
                lines = lines[:-1]
            raise EngineError("\n".join(lines).strip())
        if _ERROR_MARKER.search(message):
            # Loaded, but CLIPS reported warnings.
            self.error.emit(message)

    def batch_load_file(self, path: Path) -> str:
        """Execute the commands in a CLIPS batch file in the current session.

        A batch file is a script of commands (asserts, runs, ...) evaluated as
        if typed; the current constructs and facts are kept.
        Returns the interpreter output.
        """
        self._ensure_idle()
        response = self._send(f'(batch "{quote_clips_string(str(path))}")')
        stripped = response.strip()
        if stripped and stripped.splitlines()[-1].strip() == "FALSE":
            lines = stripped.splitlines()[:-1]
            raise EngineError("\n".join(lines).strip())
        return response

    def reset(self) -> None:
        """Reset the engine (asserts deffacts/initial facts and sets the agenda)."""
        self._ensure_idle()
        self._send_and_show("(reset)")

    def clear(self) -> None:
        """Remove all constructs and facts from the engine."""
        self._ensure_idle()
        self._send_and_show("(clear)")

    def clear_working_memory(self) -> tuple[int, int]:
        """Retract all facts and unmake all instances, keeping constructs.

        Returns ``(facts_removed, instances_removed)``.
        """
        self._ensure_idle()
        fact_count = len(parse_facts(self._send("(facts)")))
        instance_count = parse_instance_count(self._send("(instances)"))
        for command in ("(retract *)", "(unmake-instance *)"):
            response = self._send(command)
            if _ERROR_MARKER.search(response):
                self.error.emit(response)
        return fact_count, instance_count

    # -- agenda ------------------------------------------------------------

    def run(self, limit: int | None = None) -> None:
        """Start (or continue) firing the agenda on a worker thread."""
        self._ensure_idle()
        self._running = True
        self.run_started.emit()
        try:
            self._process.run(limit)
        except ProcessError as exc:
            self._running = False
            raise EngineError(str(exc)) from exc

    def pause(self) -> None:
        """Ask the agenda run to stop (SIGINT to the interpreter)."""
        self._process.interrupt()

    def shutdown(self, timeout_ms: int = 5000) -> None:
        self._process.shutdown(timeout_ms / 1000)
        self._running = False

    # -- inspection and REPL ----------------------------------------------

    def facts(self) -> list[FactInfo]:
        """Snapshot the fact list for the fact browser."""
        self._ensure_idle()
        return parse_facts(self._send("(facts)"))

    def agenda(self) -> list[ActivationInfo]:
        """Snapshot the current agenda activations."""
        self._ensure_idle()
        return parse_agenda(self._send("(agenda)"))

    def retract_fact(self, index: int) -> None:
        """Retract the fact with the given index."""
        self._ensure_idle()
        response = self._send(f"(retract {index})")
        if _ERROR_MARKER.search(response):
            raise EngineError(response.strip())

    def eval_text(self, text: str) -> str:
        """Evaluate a CLIPS expression and return its printed output."""
        self._ensure_idle()
        response = self._send(text)
        if _ERROR_MARKER.search(response):
            raise EngineError(response.strip())
        return response.rstrip("\n")

    def eval_text_async(self, text: str) -> None:
        """Evaluate without blocking the GUI; the result arrives as a signal.

        Uses the interactive protocol, so the command may request stdin
        through :attr:`input_requested` and receive it via :meth:`provide_input`.
        The outcome is delivered with :attr:`console_command_finished`.
        """
        self._ensure_idle()
        try:
            self._process.send_async(text)
        except ProcessError as exc:
            raise EngineError(str(exc)) from exc

    def provide_input(self, text: str) -> None:
        """Send a stdin line to the interpreter (for ``(readline)`` / ``(read)``)."""
        self._process.provide_input(text)

    def rule_names(self) -> list[str]:
        """Names of the rules currently defined in the engine."""
        self._ensure_idle()
        return parse_rule_names(self._send("(list-defrules)"))

    def set_watch(self, kind: str, enabled: bool) -> None:
        """Enable or disable ``(watch <kind>)`` for a CLIPS item type."""
        self._ensure_idle()
        command = "watch" if enabled else "unwatch"
        self._send_and_show(f"({command} {kind})")
