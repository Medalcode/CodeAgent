import os
import tempfile
import time
import unittest

from mis_agentes_inteligentes.agent_pipeline import (
    AgentStateMachineController,
    ExecutionLevel,
)
from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager


CHAT_GOAL = "Responde únicamente con OK. No ejecutes ninguna herramienta."


class TestChatFastPathIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DatabaseManager(db_path=os.path.join(self.temp_dir.name, "chat_integrity.db"))
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _run_until_terminal(self, runner):
        task_id = self.runtime.start_task(
            goal=CHAT_GOAL,
            project_path=self.temp_dir.name,
            agent_runner=runner,
        )
        deadline = time.time() + 6
        while time.time() < deadline:
            task = self.runtime.get_task(task_id)
            if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                return task_id, task
            time.sleep(0.05)
        self.fail("CHAT task did not reach a terminal state")

    def test_successful_chat_remains_completed_without_fabricated_output(self):
        task_id, task = self._run_until_terminal(lambda _prompt: "OK")

        self.assertEqual(task["status"], "COMPLETED")
        events = self.runtime.get_events(task_id)
        terminal_events = [event for event in events if event["event_type"] == "TASK_COMPLETED"]
        self.assertEqual(len(terminal_events), 1)
        self.assertIn("OK", terminal_events[0]["payload"]["output"])
        self.assertNotIn("Fast-Path", terminal_events[0]["payload"]["output"])

        verification = terminal_events[0]["payload"]["metrics"]["verification_results"]
        self.assertTrue(verification["success"])
        self.assertEqual(verification["state"], "NOT_REQUIRED")
        self.assertEqual(verification["authority"], "VerificationEngine")

    def test_model_unavailable_chat_is_blocked_not_completed(self):
        def unavailable(_prompt):
            raise ConnectionError("ollama connection refused")

        task_id, task = self._run_until_terminal(unavailable)

        self.assertEqual(task["status"], "BLOCKED")
        self.assertEqual(task["block_code"], "LOCAL_MODEL_UNAVAILABLE")
        event_types = [event["event_type"] for event in self.runtime.get_events(task_id)]
        self.assertIn("TASK_BLOCKED", event_types)
        self.assertNotIn("TASK_COMPLETED", event_types)

    def test_chat_execution_failure_is_failed_not_completed(self):
        def explode(_prompt):
            raise RuntimeError("synthetic CHAT execution failure")

        task_id, task = self._run_until_terminal(explode)

        self.assertEqual(task["status"], "FAILED")
        event_types = [event["event_type"] for event in self.runtime.get_events(task_id)]
        self.assertIn("TASK_FAILED", event_types)
        self.assertNotIn("TASK_COMPLETED", event_types)

    def test_controller_does_not_convert_chat_exception_to_output(self):
        controller = AgentStateMachineController(
            workspace_dir=self.temp_dir.name,
            db_manager=self.db,
            event_bus=self.bus,
        )

        def unavailable(_prompt):
            raise ConnectionError("ollama connection refused")

        with self.assertRaises(ConnectionError):
            controller.run(
                user_goal=CHAT_GOAL,
                agent_runner=unavailable,
                level=ExecutionLevel.LEVEL_1_CHAT,
            )


if __name__ == "__main__":
    unittest.main()
