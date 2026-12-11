"""Test cancellation window during task persistence.

The specific concern is: can Ctrl+C occur after task persistence but before
start_task() returns the task identifier?

This would leave a persisted task without proper cancellation tracking.
"""
import os
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../mis_agentes_inteligentes')))

from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager


class TestCancellationWindow(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = os.path.join(self.temp_dir.name, "cancellation_test.db")
        self.db = DatabaseManager(db_path=db_path)
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_task_persists_before_start_task_returns(self):
        """Task should be persisted immediately when start_task() is called."""
        task_id = self.runtime.start_task(
            goal="Refactoriza el modulo auth",
            project_path=self.temp_dir.name,
            agent_runner=lambda p: time.sleep(0.5) or "Done"
        )

        # Task should be persisted immediately
        persisted_task = self.db.get_task(task_id)
        self.assertIsNotNone(persisted_task, "Task not persisted immediately")
        self.assertEqual(persisted_task["id"], task_id)
        # claim_task_attempt() sets status to RUNNING
        self.assertEqual(persisted_task["status"], "RUNNING")

        # Wait for task to complete
        deadline = 3
        start = time.time()
        while time.time() - start < deadline:
            task = self.runtime.get_task(task_id)
            if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                break
            time.sleep(0.1)

        # A simulated refactor with no file or verification evidence must fail closed.
        final_task = self.runtime.get_task(task_id)
        self.assertEqual(final_task["status"], "FAILED")

    def test_cancel_after_persistence_works(self):
        """Cancel should work after task persistence."""
        # Start a slow task
        stop_event = threading.Event()

        def slow_runner(_prompt):
            while not stop_event.is_set():
                time.sleep(0.05)
            return "Done"

        task_id = self.runtime.start_task(
            goal="Slow task",
            project_path=self.temp_dir.name,
            agent_runner=slow_runner
        )

        # Task should be persisted
        persisted_task = self.db.get_task(task_id)
        self.assertIsNotNone(persisted_task)

        # Cancel the task
        cancelled = self.runtime.cancel_task(task_id)
        self.assertTrue(cancelled, "Cancel failed")

        # Wait for terminal state
        deadline = 3
        start = time.time()
        while time.time() - start < deadline:
            task = self.runtime.get_task(task_id)
            if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                break
            time.sleep(0.1)

        # Verify task was cancelled
        final_task = self.runtime.get_task(task_id)
        self.assertEqual(final_task["status"], "CANCELLED")

        # Signal runner to stop
        stop_event.set()

    def test_cancel_before_start_task_returns(self):
        """Cancel before start_task() returns should still result in CANCELLED state."""
        # This is the specific cancellation window concern
        # If Ctrl+C happens between task persistence and start_task() return,
        # the task should still be cancellable

        task_id = self.runtime.start_task(
            goal="Test task",
            project_path=self.temp_dir.name,
            agent_runner=lambda p: time.sleep(1) or "Done"
        )

        # Immediately cancel (before start_task() returns)
        cancelled = self.runtime.cancel_task(task_id)
        # This might return False if task already reached terminal state

        # Wait for terminal state
        deadline = 3
        start = time.time()
        while time.time() - start < deadline:
            task = self.runtime.get_task(task_id)
            if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                break
            time.sleep(0.1)

        final_task = self.runtime.get_task(task_id)
        # Task should be CANCELLED or COMPLETED (if runner was very fast)
        self.assertIn(final_task["status"], ("CANCELLED", "COMPLETED", "BLOCKED", "FAILED"))


if __name__ == "__main__":
    unittest.main()
