import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import mis_agentes_inteligentes.claude_code_cli as cli
from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager
from mis_agentes_inteligentes.tools import get_active_workspace, set_active_workspace


class TestCliRuntimeIntegration(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.workspace = self.temp_dir.name
        self.db = DatabaseManager(db_path=os.path.join(self.workspace, "cli.db"))
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)
        self._previous_workspace = get_active_workspace()

    def tearDown(self):
        set_active_workspace(self._previous_workspace)
        self.temp_dir.cleanup()

    def _run_cli(self, argv, runner_output="ok"):
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(output),
            mock.patch.object(cli, "get_runtime", return_value=self.runtime),
            mock.patch.object(cli, "ejecutar_agentes", return_value=(lambda _prompt: runner_output, {})),
        ):
            exit_code = cli.main(argv)
        return exit_code, output.getvalue()

    def test_cli_uses_canonical_runtime_and_persists_terminal_state(self):
        exit_code, output = self._run_cli([
            "--workspace", self.workspace,
            "--prompt", "Responde solo con la palabra OK. No uses herramientas.",
        ])

        self.assertEqual(exit_code, 0)
        tasks = self.db.list_tasks(limit=10)
        self.assertEqual(len(tasks), 1)
        task = tasks[0]
        self.assertEqual(task["status"], "COMPLETED")
        self.assertTrue(os.path.samefile(task["project_path"], os.path.abspath(self.workspace)))
        self.assertIn(task["id"], output)
        events = [e["event_type"] for e in self.runtime.get_events(task["id"])]
        self.assertIn("TASK_COMPLETED", events)
        self.assertNotIn("TASK_FAILED", events)

    def test_cli_rejects_missing_workspace(self):
        output = io.StringIO()
        with contextlib.redirect_stderr(output), self.assertRaises(SystemExit) as raised:
            cli.main(["--prompt", "hola"])
        self.assertEqual(raised.exception.code, 2)

    def test_cli_rejects_installation_workspace(self):
        installation = Path(cli.__file__).resolve().parent
        with self.assertRaises(cli.WorkspaceValidationError):
            cli.validate_workspace(str(installation))

    def test_terminal_status_exit_contract(self):
        self.assertEqual(cli.exit_code_for_status("COMPLETED"), 0)
        self.assertEqual(cli.exit_code_for_status("FAILED"), 1)
        self.assertEqual(cli.exit_code_for_status("BLOCKED"), 3)
        self.assertEqual(cli.exit_code_for_status("CANCELLED"), 4)
        self.assertEqual(cli.exit_code_for_status("RUNNING"), 1)

    def test_keyboard_interrupt_cancels_runtime_task_and_returns_130(self):
        class InterruptingRuntime:
            def __init__(self):
                self.cancelled = None
                self.task_id = None

            def start_task(self, *_args, **kwargs):
                self.task_id = kwargs.get("task_id")
                return self.task_id

            def get_task(self, task_id):
                if self.cancelled:
                    return {
                        "id": task_id,
                        "status": "CANCELLED",
                        "current_state": "DONE",
                        "attempt_id": "attempt-cancel",
                    }
                raise KeyboardInterrupt

            def cancel_task(self, task_id):
                self.cancelled = task_id
                return True

            def get_events(self, _task_id):
                return [{"event_type": "TASK_CANCELLED", "payload": {"task_id": "task-cancel"}}]

        fake_runtime = InterruptingRuntime()
        output = io.StringIO()
        with (
            contextlib.redirect_stdout(output),
            mock.patch.object(cli, "get_runtime", return_value=fake_runtime),
            mock.patch.object(cli, "ejecutar_agentes", return_value=(lambda _prompt: "ok", {})),
        ):
            exit_code = cli.main([
                "--workspace", self.workspace,
                "--prompt", "Responde solo OK.",
            ])

        self.assertEqual(exit_code, 130)
        self.assertIsNotNone(fake_runtime.task_id)
        self.assertEqual(fake_runtime.cancelled, fake_runtime.task_id)
        self.assertIn("Status final: CANCELLED", output.getvalue())

    def test_cli_requests_runner_without_running_pipeline_directly(self):
        class CompletedRuntime:
            def start_task(self, *_args, **_kwargs):
                return "task-runner"

            def get_task(self, task_id):
                return {"id": task_id, "status": "COMPLETED", "current_state": "DONE"}

            def get_events(self, _task_id):
                return []

        fake_runtime = CompletedRuntime()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.object(cli, "get_runtime", return_value=fake_runtime),
            mock.patch.object(
                cli, "ejecutar_agentes", return_value=(lambda _prompt: "ok", {})
            ) as mocked_builder,
        ):
            exit_code = cli.main([
                "--workspace", self.workspace,
                "--prompt", "Responde solo OK.",
            ])

        self.assertEqual(exit_code, 0)
        self.assertFalse(mocked_builder.call_args.kwargs["run_pipeline"])

    def test_keyboard_interrupt_during_start_task_cancels_known_task_id(self):
        class InterruptingStartRuntime:
            def __init__(self):
                self.started_task_id = None
                self.cancelled = None

            def start_task(self, *_args, **kwargs):
                self.started_task_id = kwargs.get("task_id")
                raise KeyboardInterrupt

            def cancel_task(self, task_id):
                self.cancelled = task_id
                return True

            def get_task(self, task_id):
                return {
                    "id": task_id,
                    "status": "CANCELLED",
                    "current_state": "DONE",
                    "attempt_id": "attempt-start-cancel",
                }

            def get_events(self, _task_id):
                return [{"event_type": "TASK_CANCELLED", "payload": {}}]

        fake_runtime = InterruptingStartRuntime()
        with (
            contextlib.redirect_stdout(io.StringIO()),
            mock.patch.object(cli, "get_runtime", return_value=fake_runtime),
            mock.patch.object(cli, "ejecutar_agentes", return_value=(lambda _prompt: "ok", {})),
        ):
            exit_code = cli.main([
                "--workspace", self.workspace,
                "--prompt", "Responde solo OK.",
            ])

        self.assertEqual(exit_code, 130)
        self.assertIsNotNone(fake_runtime.started_task_id)
        self.assertEqual(fake_runtime.cancelled, fake_runtime.started_task_id)

    def test_one_shot_maps_terminal_statuses(self):
        cases = {"COMPLETED": 0, "FAILED": 1, "BLOCKED": 3, "CANCELLED": 4}
        for status, expected in cases.items():
            with self.subTest(status=status):
                class TerminalRuntime:
                    def __init__(self, terminal_status):
                        self.terminal_status = terminal_status

                    def start_task(self, *_args, **_kwargs):
                        return "task-terminal"

                    def get_task(self, task_id):
                        return {
                            "id": task_id,
                            "status": self.terminal_status,
                            "current_state": "DONE",
                            "attempt_id": "attempt-terminal",
                        }

                    def get_events(self, _task_id):
                        return []

                fake_runtime = TerminalRuntime(status)
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    mock.patch.object(cli, "get_runtime", return_value=fake_runtime),
                    mock.patch.object(cli, "ejecutar_agentes", return_value=(lambda _prompt: "ok", {})),
                ):
                    exit_code = cli.main([
                        "--workspace", self.workspace,
                        "--prompt", "Responde solo OK.",
                    ])
                self.assertEqual(exit_code, expected)


if __name__ == "__main__":
    unittest.main()
