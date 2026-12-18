"""Tests for the CLIPS engine wrapper against the native interpreter."""

from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from clips_gui.engine import Engine, EngineError

CLIPS = shutil.which("clips")

_app: QApplication | None = None


def setUpModule() -> None:
    global _app
    _app = QApplication.instance() or QApplication([])


def process_events_until(predicate, timeout: float = 10.0) -> bool:
    """Spin the Qt event loop until ``predicate`` is true or the timeout hits."""
    deadline = time.time() + timeout
    while not predicate() and time.time() < deadline:
        _app.processEvents()
        time.sleep(0.005)
    _app.processEvents()
    return predicate()


@unittest.skipUnless(CLIPS, "CLIPS interpreter not installed")
class EngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = Engine(binary=CLIPS)

    def tearDown(self) -> None:
        self.engine.shutdown()

    def test_load_and_eval(self) -> None:
        self.engine.load_text(
            "(deftemplate person (slot name))\n"
            "(defrule greet (person (name ?n)) => (assert (greeted ?n)))\n"
        )
        self.engine.eval_text('(assert (person (name "Ana")))')
        self.assertEqual([activation.rule for activation in self.engine.agenda()], ["greet"])
        self.assertEqual(self.engine.eval_text("(+ 1 2)"), "3")

    def test_invalid_code_reports_editor_buffer(self) -> None:
        with self.assertRaises(EngineError) as raised:
            self.engine.load_text("(defrule broken (a) =>\n")
        message = str(raised.exception)
        self.assertIn("<editor buffer>", message)
        self.assertNotIn("clips-gui-", message)

    def test_facts_and_retract(self) -> None:
        self.engine.load_text("(deftemplate item (slot name))\n")
        self.engine.eval_text('(assert (item (name "x")))')
        facts = self.engine.facts()
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].template, "item")
        self.engine.retract_fact(facts[0].index)
        self.assertEqual(self.engine.facts(), [])
        with self.assertRaises(EngineError):
            self.engine.retract_fact(facts[0].index)

    def test_eval_error(self) -> None:
        with self.assertRaises(EngineError):
            self.engine.eval_text("(no-such-function)")

    def _collect_async(self):
        outputs: list[tuple[str, str]] = []
        requested: list[bool] = []
        self.engine.console_command_finished.connect(
            lambda output, error: outputs.append((output, error))
        )
        self.engine.input_requested.connect(lambda: requested.append(True))
        return outputs, requested

    def test_readline_gets_stdin(self) -> None:
        outputs, requested = self._collect_async()
        self.engine.eval_text_async("(readline)")
        self.assertTrue(process_events_until(lambda: requested))
        self.engine.provide_input("hello")
        self.assertTrue(process_events_until(lambda: outputs))
        self.assertEqual(outputs, [('"hello"\n', "")])
        # The protocol is healthy afterwards.
        self.assertEqual(self.engine.eval_text("(+ 1 2)"), "3")

    def test_read_gets_stdin_token(self) -> None:
        outputs, requested = self._collect_async()
        self.engine.eval_text_async("(read)")
        self.assertTrue(process_events_until(lambda: requested))
        self.engine.provide_input("a-token")
        self.assertTrue(process_events_until(lambda: outputs))
        self.assertEqual(outputs, [("a-token\n", "")])

    def test_readline_shows_output_before_input(self) -> None:
        # A deffunction keeps the prompt printout and the readline on separate
        # statements; readline blocks because (ask) is the only input line.
        self.engine.load_text(
            '(deffunction ask () (printout t "Name? ") (readline))\n'
        )
        outputs, requested = self._collect_async()
        chunks: list[str] = []
        self.engine.output.connect(chunks.append)
        self.engine.eval_text_async("(ask)")
        self.assertTrue(process_events_until(lambda: requested))
        self.assertIn("Name? ", "".join(chunks))
        self.engine.provide_input("Ana")
        self.assertTrue(process_events_until(lambda: outputs))
        self.assertEqual(outputs[0][0], '"Ana"\n')

    def test_readline_during_run(self) -> None:
        self.engine.load_text(
            "(defrule ask (start) => (assert (answer (readline))))\n"
        )
        self.engine.eval_text("(assert (start))")
        requested: list[bool] = []
        self.engine.input_requested.connect(lambda: requested.append(True))
        self.engine.run()
        self.assertTrue(process_events_until(lambda: requested))
        self.engine.provide_input("42")
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertIn('(answer "42")', [fact.content for fact in self.engine.facts()])

    def test_rule_names(self) -> None:
        self.engine.load_text("(defrule r1 (a) =>)\n(defrule r2 (b) =>)\n")
        self.assertEqual(sorted(self.engine.rule_names()), ["r1", "r2"])

    def test_run_fires_agenda(self) -> None:
        self.engine.load_text("(defrule r1 (a) => (assert (b)))\n")
        self.engine.eval_text("(assert (a))")
        results: list[bool] = []
        self.engine.run_finished.connect(results.append)
        self.engine.run()
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertEqual(results, [True])
        self.assertIn("(b)", [fact.content for fact in self.engine.facts()])

    def test_commands_blocked_while_running(self) -> None:
        self.engine.load_text("(defrule spin (count ?n) => (assert (count (+ ?n 1))))\n")
        self.engine.eval_text("(assert (count 0))")
        self.engine.run()
        with self.assertRaises(EngineError):
            self.engine.load_text("(defrule other (x) =>)\n")
        self.engine.pause()
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))

    def test_step_reports_fired_rule(self) -> None:
        self.engine.load_text("(defrule r1 (a) => (assert (b)))\n")
        self.engine.eval_text("(assert (a))")
        highlighted: list[str] = []
        self.engine.rule_highlighted.connect(highlighted.append)
        self.engine.run(limit=1)
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertEqual(highlighted, ["r1"])

    def test_breakpoint_reports_next_rule(self) -> None:
        # CLIPS only stops at a breakpoint once it is reached after a firing,
        # so give the agenda two activations with r1 second in firing order.
        self.engine.load_text("(defrule r1 (a) =>)\n(defrule r2 (b) =>)\n")
        self.engine.eval_text("(assert (a))")
        self.engine.eval_text("(assert (b))")
        self.engine.eval_text("(set-break r1)")
        highlighted: list[str] = []
        self.engine.rule_highlighted.connect(highlighted.append)
        self.engine.run()
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertEqual(highlighted, ["r1"])

    def test_clear_working_memory(self) -> None:
        self.engine.load_text(
            "(defclass point (is-a USER) (slot x))\n(defrule r1 (a) =>)\n"
        )
        self.engine.eval_text("(make-instance p1 of point (x 1))")
        self.engine.eval_text("(assert (a))")
        facts, instances = self.engine.clear_working_memory()
        self.assertGreaterEqual(facts, 1)
        self.assertEqual(instances, 1)
        self.assertEqual(self.engine.facts(), [])
        self.assertEqual(self.engine.agenda(), [])
        self.assertEqual(self.engine.rule_names(), ["r1"])

    def test_load_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rules.clp"
            path.write_text("(defrule r1 (a) => (assert (b)))\n", encoding="utf-8")
            self.engine.load_file(path)
            self.assertEqual(self.engine.rule_names(), ["r1"])

            other = Path(tmp) / "other.clp"
            other.write_text("(defrule r2 (c) =>)\n", encoding="utf-8")
            self.engine.load_file(other)
            # Loading adds to the session: a program can span several files.
            self.assertEqual(self.engine.rule_names(), ["r1", "r2"])

    def test_load_keeps_working_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "first.clp"
            first.write_text("(defrule r1 (a) =>)\n", encoding="utf-8")
            self.engine.load_file(first)
            self.engine.eval_text("(assert (kept))")
            second = Path(tmp) / "second.clp"
            second.write_text("(defrule r2 (b) =>)\n", encoding="utf-8")
            self.engine.load_file(second)
            self.assertIn("(kept)", [fact.content for fact in self.engine.facts()])
            self.assertEqual(self.engine.rule_names(), ["r1", "r2"])

    def test_load_file_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.clp"
            path.write_text("(defrule broken (a) =>\n", encoding="utf-8")
            with self.assertRaises(EngineError):
                self.engine.load_file(path)

    def test_batch_load_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "session.clp"
            path.write_text(
                '(defrule r1 (a) => (assert (b)))\n(assert (a))\n(run)\n',
                encoding="utf-8",
            )
            output = self.engine.batch_load_file(path)
            self.assertIn("(defrule r1", output)
            self.assertIn("(b)", [fact.content for fact in self.engine.facts()])

    def test_batch_load_file_error(self) -> None:
        with self.assertRaises(EngineError):
            self.engine.batch_load_file(Path("/nonexistent/batch.clp"))


if __name__ == "__main__":
    unittest.main()
