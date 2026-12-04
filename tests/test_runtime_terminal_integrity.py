import os
import tempfile
import threading
import time
import unittest

from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager


class TestRuntimeTerminalIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DatabaseManager(db_path=os.path.join(self.temp_dir.name, "rt_integrity.db"))
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_failed_verification_is_not_completed(self):
        from mis_agentes_inteligentes import agent_pipeline as ap

        orig = ap.AgentStateMachineController.run

        def fake_run(_self, *_args, **_kwargs):
            return "bad output", {
                "verifier_passed": False,
                "verification_results": {
                    "success": False,
                    "tests_status": "FAIL",
                    "ast_status": "PASS",
                    "ruff_status": "PASS",
                },
                "replans_count": 0,
            }

        ap.AgentStateMachineController.run = fake_run
        try:
            task_id = self.runtime.start_task(
                goal="Crea archivo foo.py",
                project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            deadline = time.time() + 5
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                    break
                time.sleep(0.05)
            self.assertIsNotNone(task)
            self.assertEqual(task["status"], "FAILED")
            self.assertNotEqual(task["status"], "COMPLETED")
            events = [e["event_type"] for e in self.runtime.get_events(task_id)]
            self.assertIn("TASK_FAILED", events)
            self.assertNotIn("TASK_COMPLETED", events)
        finally:
            ap.AgentStateMachineController.run = orig

    def test_cancel_not_overwritten_by_completion(self):
        from mis_agentes_inteligentes import agent_pipeline as ap

        orig = ap.AgentStateMachineController.run
        started = threading.Event()
        release = threading.Event()

        def fake_run(_self, *_args, **_kwargs):
            started.set()
            release.wait(timeout=5)
            return "ok", {
                "verifier_passed": True,
                "verification_results": {
                    "success": True,
                    "state": "PASS",
                    "authority": "VerificationEngine",
                    "tests_status": "PASS",
                    "checks": [{"check_id": "tests", "required": True, "status": "PASS"}],
                },
                "replans_count": 0,
            }

        ap.AgentStateMachineController.run = fake_run
        try:
            task_id = self.runtime.start_task(
                goal="Haz algo",
                project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            self.assertTrue(started.wait(timeout=5))
            self.assertTrue(self.runtime.cancel_task(task_id))
            release.set()
            deadline = time.time() + 5
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("CANCELLED", "COMPLETED", "FAILED"):
                    time.sleep(0.2)
                    task = self.runtime.get_task(task_id)
                    break
                time.sleep(0.05)
            self.assertIsNotNone(task)
            self.assertEqual(task["status"], "CANCELLED")
            events = [e["event_type"] for e in self.runtime.get_events(task_id)]
            self.assertNotIn("TASK_COMPLETED", events)
        finally:
            release.set()
            ap.AgentStateMachineController.run = orig


    def test_cancel_after_completion_does_not_overwrite(self):
        from mis_agentes_inteligentes import agent_pipeline as ap

        orig = ap.AgentStateMachineController.run

        def fake_run(_self, *_args, **_kwargs):
            return "ok", {
                "verifier_passed": True,
                "verification_results": {
                    "success": True,
                    "state": "PASS",
                    "authority": "VerificationEngine",
                    "tests_status": "PASS",
                    "checks": [{"check_id": "tests", "required": True, "status": "PASS"}],
                },
                "replans_count": 0,
            }

        ap.AgentStateMachineController.run = fake_run
        try:
            task_id = self.runtime.start_task(
                goal="Haz algo",
                project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            deadline = time.time() + 5
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] == "COMPLETED":
                    break
                time.sleep(0.05)
            self.assertEqual(task["status"], "COMPLETED")
            self.assertFalse(self.runtime.cancel_task(task_id))
            self.assertEqual(self.runtime.get_task(task_id)["status"], "COMPLETED")
        finally:
            ap.AgentStateMachineController.run = orig

    def test_pause_preserved_when_completion_races(self):
        from mis_agentes_inteligentes import agent_pipeline as ap

        orig = ap.AgentStateMachineController.run
        started = threading.Event()
        release = threading.Event()

        def fake_run(_self, *_args, **_kwargs):
            started.set()
            release.wait(timeout=5)
            return "ok", {
                "verifier_passed": True,
                "verification_results": {
                    "success": True,
                    "state": "PASS",
                    "authority": "VerificationEngine",
                    "tests_status": "PASS",
                    "checks": [{"check_id": "tests", "required": True, "status": "PASS"}],
                },
                "replans_count": 0,
            }

        ap.AgentStateMachineController.run = fake_run
        try:
            task_id = self.runtime.start_task(
                goal="Haz algo",
                project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            self.assertTrue(started.wait(timeout=5))
            self.assertTrue(self.runtime.pause_task(task_id))
            release.set()
            deadline = time.time() + 5
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("PAUSED", "COMPLETED", "FAILED"):
                    time.sleep(0.2)
                    task = self.runtime.get_task(task_id)
                    break
                time.sleep(0.05)
            self.assertEqual(task["status"], "PAUSED")
            events = [e["event_type"] for e in self.runtime.get_events(task_id)]
            self.assertNotIn("TASK_COMPLETED", events)
        finally:
            release.set()
            ap.AgentStateMachineController.run = orig

    def test_stale_worker_cannot_finish_a_newer_attempt(self):
        """A late worker must not mutate the task after a new attempt owns it."""
        task_id = "stale-worker"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        self.assertTrue(self.db.claim_task_attempt(task_id, "attempt-one", ("CREATED",)))
        self.assertTrue(self.db.update_task_status(
            task_id, "PAUSED", expected_statuses=("RUNNING",), expected_attempt_id="attempt-one"
        ))
        self.assertTrue(self.db.claim_task_attempt(task_id, "attempt-two", ("PAUSED",)))

        self.assertFalse(self.db.finalize_task_attempt(
            task_id=task_id,
            attempt_id="attempt-one",
            status="COMPLETED",
            checkpoint_state="DONE",
            checkpoint_plan="late output",
            failed_verification=None,
            replans_count=0,
            event_type="TASK_COMPLETED",
            event_payload={"task_id": task_id},
        ))
        self.assertEqual(self.db.get_task(task_id)["status"], "RUNNING")
        self.assertEqual(self.db.get_task(task_id)["attempt_id"], "attempt-two")

    def test_finalization_writes_status_checkpoint_and_event_together(self):
        task_id = "atomic-terminal"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        self.assertTrue(self.db.claim_task_attempt(task_id, "attempt-one", ("CREATED",)))
        self.assertTrue(self.db.finalize_task_attempt(
            task_id=task_id,
            attempt_id="attempt-one",
            status="BLOCKED",
            checkpoint_state="BLOCKED",
            checkpoint_plan=None,
            failed_verification={"state": "BLOCKED", "block_code": "LOCAL_MODEL_UNAVAILABLE"},
            replans_count=1,
            event_type="TASK_BLOCKED",
            event_payload={"task_id": task_id, "block_code": "LOCAL_MODEL_UNAVAILABLE"},
        ))
        self.assertEqual(self.db.get_task(task_id)["status"], "BLOCKED")
        self.assertEqual(self.db.get_latest_checkpoint(task_id)["state"], "BLOCKED")
        self.assertEqual(self.db.get_task_events(task_id)[-1]["event_type"], "TASK_BLOCKED")


if __name__ == "__main__":
    unittest.main()
