"""Tests for the CLIPS engine wrapper.

Run with: ``PYTHONPATH=src python -m unittest discover -s tests -v``
"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from clips_gui.engine import Engine, EngineError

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


class EngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.engine = Engine()

    def tearDown(self) -> None:
        self.engine.shutdown()

    def test_load_and_eval(self) -> None:
        self.engine.load_text(
            "(deftemplate person (slot name))\n"
            "(defrule greet (person (name ?n)) => (assert (greeted ?n)))\n"
        )
        self.engine.environment.assert_string('(person (name "Ana"))')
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
        self.engine.environment.assert_string('(item (name "x"))')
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

    def test_rule_names(self) -> None:
        self.engine.load_text("(defrule r1 (a) =>)\n(defrule r2 (b) =>)\n")
        self.assertEqual(sorted(self.engine.rule_names()), ["r1", "r2"])

    def test_run_fires_agenda(self) -> None:
        self.engine.load_text("(defrule r1 (a) => (assert (b)))\n")
        self.engine.environment.assert_string("(a)")
        results: list[tuple[bool, int]] = []
        self.engine.run_finished.connect(
            lambda exhausted, total: results.append((exhausted, total))
        )
        self.engine.run()
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertEqual(results, [(True, 1)])
        self.assertIn("(b)", [fact.content for fact in self.engine.facts()])

    def test_commands_blocked_while_running(self) -> None:
        self.engine.load_text(
            "(defrule spin (count ?n) => (retract 1) (assert (count (+ ?n 1))))\n"
        )
        self.engine.environment.assert_string("(count 0)")
        self.engine.run()
        with self.assertRaises(EngineError):
            self.engine.load_text("(defrule other (x) =>)\n")
        self.engine.pause()
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))

    def test_step_reports_fired_rule(self) -> None:
        self.engine.load_text("(defrule r1 (a) => (assert (b)))\n")
        self.engine.environment.assert_string("(a)")
        highlighted: list[str] = []
        self.engine.rule_highlighted.connect(highlighted.append)
        self.engine.run(limit=1)
        self.assertTrue(process_events_until(lambda: not self.engine.is_running))
        self.assertEqual(highlighted, ["r1"])

    def test_breakpoint_reports_next_rule(self) -> None:
        # CLIPS only stops at a breakpoint once it is reached after a firing,
        # so give the agenda two activations with r1 second in firing order.
        self.engine.load_text("(defrule r1 (a) =>)\n(defrule r2 (b) =>)\n")
        self.engine.environment.assert_string("(a)")
        self.engine.environment.assert_string("(b)")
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
        self.engine.environment.eval("(make-instance p1 of point (x 1))")
        self.engine.environment.assert_string("(a)")
        facts, instances = self.engine.clear_working_memory()
        self.assertGreaterEqual(facts, 1)
        self.assertEqual(instances, 1)
        self.assertEqual(self.engine.facts(), [])
        self.assertEqual(list(self.engine.environment.instances()), [])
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
            self.assertEqual(self.engine.rule_names(), ["r2"])

    def test_load_file_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.clp"
            path.write_text("(defrule broken (a) =>\n", encoding="utf-8")
            with self.assertRaises(EngineError):
                self.engine.load_file(path)


if __name__ == "__main__":
    unittest.main()
