"""Test default runner exception handling.

The default runner (when agent_runner is None) catches exceptions from
the underlying agent and converts them to strings.

This can produce false COMPLETED status if the exception is caught and
converted to an ordinary response string.
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../mis_agentes_inteligentes')))

from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager


class TestDefaultRunnerException(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        db_path = os.path.join(self.temp_dir.name, "default_runner_test.db")
        self.db = DatabaseManager(db_path=db_path)
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_default_runner_exception_propagates_correctly(self):
        """When the default runner's underlying agent fails, task should be BLOCKED, not COMPLETED."""
        # Create a temporary tools module that raises an exception
        tools_code = '''
class agente_desarrollador_codeagent:
    @staticmethod
    def run(prompt):
        raise ConnectionError("ollama connection refused")
'''
        tools_path = os.path.join(self.temp_dir.name, "tools.py")
        with open(tools_path, "w") as f:
            f.write(tools_code)

        # Add temp dir to path before import
        sys.path.insert(0, self.temp_dir.name)

        try:
            task_id = self.runtime.start_task(
                goal="Responde únicamente con OK",
                project_path=self.temp_dir.name,
                agent_runner=None,  # Use default runner
            )

            # Wait for terminal state
            deadline = 6
            import time
            start = time.time()
            task = None
            while time.time() - start < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                    break
                time.sleep(0.1)

            # Verify task reached terminal state
            self.assertIsNotNone(task, "Task did not reach terminal state")
            self.assertIn(task["status"], ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"))

            print(f"Task status: {task['status']}")
            print(f"Block code: {task.get('block_code', 'N/A')}")
            print(f"Block description: {task.get('block_description', 'N/A')}")

            # After fix: exception should propagate, resulting in BLOCKED/FAILED
            if task["status"] == "COMPLETED":
                print("DEFECT: Exception converted to successful response")
                self.fail("Default runner exception should result in BLOCKED/FAILED, not COMPLETED")
            else:
                print(f"Correct: Exception handled as {task['status']}")
        finally:
            sys.path.remove(self.temp_dir.name)
            os.remove(tools_path)


if __name__ == "__main__":
    unittest.main()
