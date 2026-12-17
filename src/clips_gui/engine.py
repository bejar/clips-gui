"""Facade around a CLIPS environment, exposed to the GUI as Qt signals."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import clips
from PySide6.QtCore import QObject, QThread, Signal, Slot

from .output_router import OutputRouter

# Rules fired per chunk while the agenda runs. Chunking keeps the GUI
# responsive and gives Pause a chance to take effect.
RUN_CHUNK = 200


class EngineError(RuntimeError):
    """Raised when CLIPS reports an error for an engine command."""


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


class _RunWorker(QObject):
    """Fires the CLIPS agenda in chunks on a worker thread."""

    progress = Signal(int)  # rules fired in this chunk
    finished = Signal(bool)  # True when the agenda is exhausted
    paused = Signal()
    failed = Signal(str)
    rule_fired = Signal(str)  # rule that fired (step mode)
    stopped_at = Signal(str)  # rule that will fire next (breakpoint/pause)

    def __init__(self, env: clips.Environment, limit: int | None = None) -> None:
        super().__init__()
        self._env = env
        self._limit = limit  # total firings for this run; None = until done
        self._fired = 0
        self._pause_requested = False

    def request_pause(self) -> None:
        # Plain attribute write from the GUI thread; picked up between chunks.
        self._pause_requested = True

    @Slot()
    def run(self) -> None:
        try:
            while not self._pause_requested:
                if self._limit is not None and self._fired >= self._limit:
                    break
                # The agenda is ordered in firing order: its head fires next.
                upcoming = self._next_activation()
                chunk = RUN_CHUNK
                if self._limit is not None:
                    chunk = min(RUN_CHUNK, self._limit - self._fired)
                fired = self._env.run(chunk)
                self._fired += fired
                self.progress.emit(fired)
                if fired < chunk:
                    # Agenda drained, halted, or a breakpoint was hit.
                    exhausted = not any(self._env.activations())
                    if not exhausted:
                        next_rule = self._next_activation()
                        if next_rule:
                            self.stopped_at.emit(next_rule)
                    self.finished.emit(exhausted)
                    return
                if self._limit is not None and fired and upcoming:
                    self.rule_fired.emit(upcoming)
            if self._pause_requested:
                next_rule = self._next_activation()
                if next_rule:
                    self.stopped_at.emit(next_rule)
                self.paused.emit()
            else:
                exhausted = not any(self._env.activations())
                self.finished.emit(exhausted)
        except clips.CLIPSError as exc:
            self.failed.emit(str(exc))

    def _next_activation(self) -> str:
        activation = next(iter(self._env.activations()), None)
        return str(activation.name) if activation is not None else ""


class Engine(QObject):
    """Owns the embedded CLIPS environment.

    Engine output is re-emitted through the :attr:`output` and :attr:`error`
    signals. The agenda is fired on a worker thread; its lifecycle is exposed
    through the ``run_*`` signals.
    """

    output = Signal(str)
    error = Signal(str)

    run_started = Signal()
    run_progress = Signal(int)  # total rules fired so far
    run_finished = Signal(bool, int)  # agenda exhausted?, total fired
    run_paused = Signal(int)  # total fired
    run_failed = Signal(str)
    run_stopped = Signal()  # worker thread is fully done
    rule_highlighted = Signal(str)  # rule to reveal in the source editor

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._env = clips.Environment()
        self._router = OutputRouter(self._forward_output)
        self._env.add_router(self._router)
        self._loading_path: str | None = None
        self._thread: QThread | None = None
        self._worker: _RunWorker | None = None
        self._running = False
        self._fired_total = 0

    @property
    def environment(self) -> clips.Environment:
        return self._env

    @property
    def is_running(self) -> bool:
        return self._running

    def _forward_output(self, name: str, message: str) -> None:
        if self._loading_path is not None:
            # Hide the temporary file used by load_text from the user.
            message = message.replace(self._loading_path, "<editor buffer>")
        if name == "stderr":
            self.error.emit(message)
        else:
            self.output.emit(message)

    # -- agenda execution --------------------------------------------------

    def run(self, limit: int | None = None) -> None:
        """Start (or continue) firing the agenda on a worker thread.

        With ``limit`` set, at most that many rules fire (used by Step).
        """
        if self._running:
            return
        self._running = True
        self._fired_total = 0

        thread = QThread()
        worker = _RunWorker(self._env, limit)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.progress.connect(self._on_progress)
        worker.finished.connect(self._on_run_finished)
        worker.paused.connect(self._on_run_paused)
        worker.failed.connect(self._on_run_failed)
        worker.rule_fired.connect(self._on_rule_highlighted)
        worker.stopped_at.connect(self._on_rule_highlighted)
        worker.finished.connect(thread.quit)
        worker.paused.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.paused.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._on_thread_finished)
        thread.finished.connect(thread.deleteLater)

        self._thread = thread
        self._worker = worker
        self.run_started.emit()
        thread.start()

    def pause(self) -> None:
        """Ask the agenda run to stop after the current chunk."""
        if self._worker is not None:
            self._worker.request_pause()

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Pause and wait for the worker thread (used when closing the app)."""
        if self._thread is None:
            return
        if self._worker is not None:
            self._worker.request_pause()
        self._thread.quit()
        self._thread.wait(timeout_ms)
        self._running = False
        self._thread = None
        self._worker = None

    @Slot(int)
    def _on_progress(self, fired: int) -> None:
        self._fired_total += fired
        self.run_progress.emit(self._fired_total)

    @Slot(bool)
    def _on_run_finished(self, exhausted: bool) -> None:
        self.run_finished.emit(exhausted, self._fired_total)

    @Slot()
    def _on_run_paused(self) -> None:
        self.run_paused.emit(self._fired_total)

    @Slot(str)
    def _on_run_failed(self, message: str) -> None:
        self.run_failed.emit(message)

    @Slot(str)
    def _on_rule_highlighted(self, rule: str) -> None:
        self.rule_highlighted.emit(rule)

    @Slot()
    def _on_thread_finished(self) -> None:
        self._running = False
        self._thread = None
        self._worker = None
        self.run_stopped.emit()

    # -- database commands -------------------------------------------------

    def _ensure_idle(self) -> None:
        if self._running:
            raise EngineError(self.tr("The agenda is running; pause it first."))

    def load_text(self, text: str) -> None:
        """Clear the engine and load constructs from an editor buffer.

        CLIPS only takes file paths for ``load``, so the buffer is written to
        a temporary file first. Raises :class:`EngineError` if CLIPS rejects
        the code.
        """
        self._ensure_idle()
        self.clear()
        fd, path = tempfile.mkstemp(prefix="clips-gui-", suffix=".clp")
        self._loading_path = path
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            self._env.load(path)
        except clips.CLIPSError as exc:
            # Keep the internal temp path out of user-facing messages.
            message = str(exc).replace(path, "<editor buffer>")
            raise EngineError(message) from exc
        finally:
            self._loading_path = None
            os.unlink(path)

    def load_file(self, path: Path) -> None:
        """Clear the engine and load constructs from a CLIPS file on disk."""
        self._ensure_idle()
        self.clear()
        try:
            self._env.load(str(path))
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc

    def reset(self) -> None:
        """Reset the engine (asserts initial facts and sets the agenda)."""
        self._ensure_idle()
        try:
            self._env.reset()
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc

    def clear(self) -> None:
        """Remove all constructs and facts from the engine."""
        self._ensure_idle()
        try:
            self._env.clear()
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc

    def clear_working_memory(self) -> tuple[int, int]:
        """Retract all facts and unmake all instances, keeping constructs.

        Returns ``(facts_removed, instances_removed)``.
        """
        self._ensure_idle()
        facts_removed = 0
        instances_removed = 0
        try:
            for fact in list(self._env.facts()):
                fact.retract()
                facts_removed += 1
            for instance in list(self._env.instances()):
                instance.unmake()
                instances_removed += 1
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc
        return facts_removed, instances_removed

    # -- inspection and REPL ----------------------------------------------

    def facts(self) -> list[FactInfo]:
        """Snapshot the fact list for the fact browser."""
        self._ensure_idle()
        return [
            FactInfo(
                index=fact.index,
                template=fact.template.name,
                content=str(fact),
                implied=fact.template.implied,
            )
            for fact in self._env.facts()
        ]

    def agenda(self) -> list[ActivationInfo]:
        """Snapshot the current agenda activations."""
        self._ensure_idle()
        return [
            ActivationInfo(rule=str(activation.name), salience=activation.salience)
            for activation in self._env.activations()
        ]

    def retract_fact(self, index: int) -> None:
        """Retract the fact with the given index."""
        self._ensure_idle()
        for fact in self._env.facts():
            if fact.index == index:
                fact.retract()
                return
        raise EngineError(
            self.tr("Fact %1 no longer exists.").replace("%1", str(index))
        )

    def eval_text(self, text: str) -> str:
        """Evaluate a CLIPS expression and return a printable result."""
        self._ensure_idle()
        try:
            value = self._env.eval(text)
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc
        return "" if value is None else str(value)

    def rule_names(self) -> list[str]:
        """Names of the rules currently defined in the engine."""
        self._ensure_idle()
        return [str(rule.name) for rule in self._env.rules()]

    def set_watch(self, kind: str, enabled: bool) -> None:
        """Enable or disable ``(watch <kind>)`` for a CLIPS item type."""
        self._ensure_idle()
        command = "watch" if enabled else "unwatch"
        try:
            self._env.eval(f"({command} {kind})")
        except clips.CLIPSError as exc:
            raise EngineError(str(exc)) from exc
