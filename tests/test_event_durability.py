"""Transactional event persistence vs. effective delivery.

Finalization commits the terminal status, the checkpoint and the terminal event
in one SQLite transaction; delivery to in-process subscribers happens *after*
that commit. These tests pin the distinction:

* an interruption between commit and delivery must not lose the terminal event
  (it stays durably queryable through event sourcing);
* a failing subscriber must not duplicate it;
* a rejected finalization (stale worker) must leave no partial rows behind.
"""
import os
import tempfile
import time
import unittest

from mis_agentes_inteligentes import agent_pipeline
from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager


def _passing_metrics():
    return {
        "verifier_passed": True,
        "verification_results": {
            "success": True,
            "state": "PASS",
            "authority": "VerificationEngine",
            "checks": [{"check_id": "tests", "required": True, "status": "PASS"}],
        },
        "replans_count": 0,
    }


class _WaitMixin:
    def _wait_terminal(self, task_id, timeout=6.0):
        deadline = time.time() + timeout
        task = None
        while time.time() < deadline:
            task = self.runtime.get_task(task_id)
            if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                return task
            time.sleep(0.05)
        self.fail(f"task {task_id} did not reach a terminal state: {task}")


class TestEventDurability(_WaitMixin, unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DatabaseManager(db_path=os.path.join(self.temp_dir.name, "durability.db"))
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)
        self._original_run = agent_pipeline.AgentStateMachineController.run

    def tearDown(self):
        agent_pipeline.AgentStateMachineController.run = self._original_run
        self.temp_dir.cleanup()

    def _stub_controller(self, metrics=None, exc=None):
        def fake_run(_self, *_args, **_kwargs):
            if exc is not None:
                raise exc
            return "output", metrics if metrics is not None else _passing_metrics()

        agent_pipeline.AgentStateMachineController.run = fake_run

    def _event_counts(self, task_id):
        events = self.db.get_task_events(task_id)
        counts = {}
        for event in events:
            counts[event["event_type"]] = counts.get(event["event_type"], 0) + 1
        return counts

    def test_failing_subscriber_does_not_lose_or_duplicate_terminal_event(self):
        def broken_listener(_event):
            raise RuntimeError("consumer crashed")

        self.bus.subscribe(broken_listener)
        self._stub_controller()
        task_id = self.runtime.start_task(
            goal="Haz algo", project_path=self.temp_dir.name, agent_runner=lambda _: "done"
        )
        task = self._wait_terminal(task_id)
        self.assertEqual(task["status"], "COMPLETED")
        counts = self._event_counts(task_id)
        self.assertEqual(counts.get("TASK_COMPLETED"), 1, counts)

    def test_interrupted_delivery_keeps_terminal_event_recoverable(self):
        """Simulate a crash between the DB commit and in-process delivery."""
        original_notify = EventBus.notify

        def never_delivered(_self, *_args, **_kwargs):
            return None

        EventBus.notify = never_delivered
        try:
            self._stub_controller()
            task_id = self.runtime.start_task(
                goal="Haz algo", project_path=self.temp_dir.name, agent_runner=lambda _: "done"
            )
            task = self._wait_terminal(task_id)
        finally:
            EventBus.notify = original_notify

        self.assertEqual(task["status"], "COMPLETED")
        counts = self._event_counts(task_id)
        self.assertEqual(counts.get("TASK_COMPLETED"), 1, counts)
        # Event sourcing (the durable source of truth) still exposes it.
        persisted = [e for e in self.runtime.get_events(task_id) if e["event_type"] == "TASK_COMPLETED"]
        self.assertEqual(len(persisted), 1)

    def test_exception_path_persists_one_terminal_event_even_if_delivery_fails(self):
        original_notify = EventBus.notify

        def never_delivered(_self, *_args, **_kwargs):
            return None

        EventBus.notify = never_delivered
        try:
            self._stub_controller(exc=ValueError("invalid model response"))
            task_id = self.runtime.start_task(
                goal="Haz algo", project_path=self.temp_dir.name, agent_runner=lambda _: "done"
            )
            task = self._wait_terminal(task_id)
        finally:
            EventBus.notify = original_notify

        self.assertEqual(task["status"], "FAILED")
        counts = self._event_counts(task_id)
        self.assertEqual(counts.get("TASK_FAILED"), 1, counts)
        self.assertNotIn("TASK_COMPLETED", counts)

    def test_notify_alone_does_not_persist_an_event(self):
        task_id = "delivery-only"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        before = len(self.db.get_task_events(task_id))
        self.bus.notify(task_id, "TASK_COMPLETED", {"task_id": task_id})
        after = len(self.db.get_task_events(task_id))
        self.assertEqual(before, after, "notify() must not write a second event row")

    def test_rejected_finalization_leaves_no_partial_rows(self):
        task_id = "rejected-finalize"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        self.assertTrue(self.db.claim_task_attempt(task_id, "attempt-one", ("CREATED",)))
        checkpoints_before = len(self.db.get_task_events(task_id))

        self.assertFalse(self.db.finalize_task_attempt(
            task_id=task_id,
            attempt_id="stale-attempt",
            status="COMPLETED",
            checkpoint_state="DONE",
            checkpoint_plan="late",
            failed_verification=None,
            replans_count=0,
            event_type="TASK_COMPLETED",
            event_payload={"task_id": task_id},
        ))
        self.assertEqual(self.db.get_task(task_id)["status"], "RUNNING")
        self.assertIsNone(self.db.get_latest_checkpoint(task_id))
        self.assertEqual(len(self.db.get_task_events(task_id)), checkpoints_before)


class TestTerminalDecisionFailClosed(unittest.TestCase):
    def test_non_dict_metrics_fail(self):
        for metrics in (None, [], "boom", 42):
            with self.subTest(metrics=metrics):
                status, event, passed, _verification, block = CodeAgentRuntime._decide_terminal(metrics)
                self.assertEqual(status, "FAILED")
                self.assertEqual(event, "TASK_FAILED")
                self.assertFalse(passed)
                self.assertIsNone(block)

    def test_missing_authority_fails_closed(self):
        status, _, passed, _, _ = CodeAgentRuntime._decide_terminal({
            "verification_results": {"success": True, "state": "PASS"},
        })
        self.assertEqual(status, "FAILED")
        self.assertFalse(passed)

    def test_timeout_state_fails_closed(self):
        status, event, passed, _, _ = CodeAgentRuntime._decide_terminal({
            "verification_results": {
                "success": False,
                "state": "TIMEOUT",
                "authority": "VerificationEngine",
            },
        })
        self.assertEqual(status, "FAILED")
        self.assertEqual(event, "TASK_FAILED")
        self.assertFalse(passed)

    def test_blocked_without_code_uses_unknown(self):
        status, event, passed, _, block = CodeAgentRuntime._decide_terminal({
            "verification_results": {
                "success": False,
                "state": "BLOCKED",
                "authority": "VerificationEngine",
            },
        })
        self.assertEqual(status, "BLOCKED")
        self.assertEqual(event, "TASK_BLOCKED")
        self.assertFalse(passed)
        self.assertEqual(block["code"], "UNKNOWN")

    def test_not_required_state_requires_success_true(self):
        status, _, passed, _, _ = CodeAgentRuntime._decide_terminal({
            "verification_results": {
                "success": True,
                "state": "NOT_REQUIRED",
                "authority": "VerificationEngine",
            },
        })
        self.assertEqual(status, "COMPLETED")
        self.assertTrue(passed)


if __name__ == "__main__":
    unittest.main()
