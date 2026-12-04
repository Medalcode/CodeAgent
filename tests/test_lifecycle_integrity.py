import os
import tempfile
import time
import unittest
from unittest import mock

from mis_agentes_inteligentes import agent_pipeline
from mis_agentes_inteligentes.agent_pipeline import AgentStateMachineController
from mis_agentes_inteligentes.runtime.event_bus import EventBus
from mis_agentes_inteligentes.runtime.runtime import CodeAgentRuntime
from mis_agentes_inteligentes.storage.database import DatabaseManager
from sdd_contract.task_types import (
    TaskLifecycleState,
    VerificationState,
    is_lifecycle_transition_allowed,
    normalize_lifecycle_status,
)
from sdd_contract.verification_engine import CheckEvidence, VerificationEngine


class _Result:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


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


class TestLifecycleTransitions(unittest.TestCase):
    def test_legacy_created_alias_normalizes_to_pending(self):
        self.assertEqual(normalize_lifecycle_status("CREATED"), TaskLifecycleState.PENDING)

    def test_canonical_transitions(self):
        self.assertTrue(is_lifecycle_transition_allowed("PENDING", "RUNNING"))
        self.assertTrue(is_lifecycle_transition_allowed("PENDING", "PAUSED"))
        self.assertTrue(is_lifecycle_transition_allowed("RUNNING", "COMPLETED"))
        self.assertTrue(is_lifecycle_transition_allowed("RUNNING", "BLOCKED"))
        self.assertTrue(is_lifecycle_transition_allowed("BLOCKED", "RUNNING"))
        self.assertFalse(is_lifecycle_transition_allowed("COMPLETED", "RUNNING"))
        self.assertFalse(is_lifecycle_transition_allowed("CANCELLED", "RUNNING"))
        self.assertFalse(is_lifecycle_transition_allowed("PENDING", "COMPLETED"))
        self.assertFalse(is_lifecycle_transition_allowed("BLOCKED", "COMPLETED"))


class TestEngineFailClosed(unittest.TestCase):
    def test_required_non_pass_states_fail(self):
        engine = VerificationEngine()
        for state in (
            VerificationState.NOT_RUN,
            VerificationState.ERROR,
            VerificationState.TIMEOUT,
            VerificationState.FAIL,
        ):
            with self.subTest(state=state):
                result = engine.evaluate_checks([
                    CheckEvidence("check", "test", True, state)
                ])
                self.assertFalse(result.success)
                self.assertEqual(result.state, VerificationState.FAIL)

    def test_required_blocked_blocks(self):
        result = VerificationEngine().evaluate_checks([
            CheckEvidence(
                "check", "test", True, VerificationState.BLOCKED,
                error_code="VERIFIER_UNAVAILABLE",
                details="ruff missing",
            )
        ])
        self.assertFalse(result.success)
        self.assertEqual(result.state, VerificationState.BLOCKED)
        self.assertEqual(result.block_code, "VERIFIER_UNAVAILABLE")

    def test_no_required_checks_is_not_required_success(self):
        result = VerificationEngine().evaluate_checks([
            CheckEvidence("ast", "ast", False, VerificationState.NOT_RUN)
        ])
        self.assertTrue(result.success)
        self.assertEqual(result.state, VerificationState.NOT_REQUIRED)

    def test_check_evidence_serializes_all_structural_fields(self):
        payload = CheckEvidence(
            "tests", "test", True, VerificationState.PASS,
            task_id="t1", attempt_id="a1", command="pytest",
            working_directory=".", exit_code=0,
            collected_tests=3, passed_tests=3, failed_tests=0, skipped_tests=0,
        ).to_dict()
        for key in (
            "check_id", "task_id", "attempt_id", "check_type", "required",
            "status", "command", "working_directory", "exit_code", "stdout",
            "stderr", "duration", "timestamp", "collected_tests", "passed_tests",
            "failed_tests", "skipped_tests", "error_code", "affected_files",
        ):
            self.assertIn(key, payload)


class TestRuntimeBlockedAndAuthority(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db = DatabaseManager(db_path=os.path.join(self.temp_dir.name, "lifecycle.db"))
        self.bus = EventBus(db_manager=self.db)
        self.runtime = CodeAgentRuntime(db_manager=self.db, event_bus=self.bus)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _run_with_metrics(self, metrics):
        original = agent_pipeline.AgentStateMachineController.run

        def fake_run(_self, *_args, **_kwargs):
            return "output", metrics

        agent_pipeline.AgentStateMachineController.run = fake_run
        try:
            task_id = self.runtime.start_task(
                goal="Haz algo", project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            deadline = time.time() + 6
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                    break
                time.sleep(0.05)
            return task_id, task
        finally:
            agent_pipeline.AgentStateMachineController.run = original

    def test_verifier_flag_without_authority_is_not_completed(self):
        metrics = {"verifier_passed": True, "verification_results": {"success": True}, "replans_count": 0}
        task_id, task = self._run_with_metrics(metrics)
        self.assertEqual(task["status"], "FAILED")
        events = [e["event_type"] for e in self.runtime.get_events(task_id)]
        self.assertNotIn("TASK_COMPLETED", events)

    def test_blocked_result_persists_reason_checkpoint_and_event(self):
        metrics = {
            "verifier_passed": False,
            "verification_results": {
                "success": False,
                "state": "BLOCKED",
                "authority": "VerificationEngine",
                "block_code": "LOCAL_MODEL_UNAVAILABLE",
                "block_description": "Ollama is not reachable",
                "block_evidence": {"endpoint": "http://localhost:11434"},
            },
            "replans_count": 0,
        }
        task_id, task = self._run_with_metrics(metrics)
        self.assertEqual(task["status"], "BLOCKED")
        self.assertEqual(task["block_code"], "LOCAL_MODEL_UNAVAILABLE")
        self.assertEqual(task["block_description"], "Ollama is not reachable")
        self.assertEqual(self.db.get_latest_checkpoint(task_id)["state"], "BLOCKED")
        events = [e["event_type"] for e in self.runtime.get_events(task_id)]
        self.assertIn("TASK_BLOCKED", events)
        self.assertNotIn("TASK_COMPLETED", events)

    def test_infrastructure_exception_becomes_blocked(self):
        original = agent_pipeline.AgentStateMachineController.run

        def failing_run(_self, *_args, **_kwargs):
            raise ConnectionError("ollama connection refused")

        agent_pipeline.AgentStateMachineController.run = failing_run
        try:
            task_id = self.runtime.start_task(
                goal="Haz algo", project_path=self.temp_dir.name,
                agent_runner=lambda _: "done",
            )
            deadline = time.time() + 6
            task = None
            while time.time() < deadline:
                task = self.runtime.get_task(task_id)
                if task and task["status"] in ("COMPLETED", "FAILED", "BLOCKED", "CANCELLED"):
                    break
                time.sleep(0.05)
            self.assertEqual(task["status"], "BLOCKED")
            self.assertEqual(task["block_code"], "LOCAL_MODEL_UNAVAILABLE")
        finally:
            agent_pipeline.AgentStateMachineController.run = original

    def test_blocked_resume_requires_explicit_opt_in(self):
        task_id = "blocked-task"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        self.assertTrue(self.db.claim_task_attempt(task_id, "a1", ("CREATED",)))
        self.assertTrue(self.db.finalize_task_attempt(
            task_id=task_id, attempt_id="a1", status="BLOCKED",
            checkpoint_state="BLOCKED", checkpoint_plan=None,
            failed_verification={"state": "BLOCKED"},
            replans_count=0, event_type="TASK_BLOCKED",
            event_payload={"task_id": task_id},
            block_info={"code": "MISSING_DEPENDENCY", "description": "dep", "evidence": {}},
        ))
        self.assertFalse(self.runtime.resume_task(task_id))
        self.assertEqual(self.db.get_task(task_id)["status"], "BLOCKED")

    def test_completed_task_rejects_invalid_transition(self):
        task_id = "done-task"
        self.db.create_task(task_id, self.temp_dir.name, "Haz algo", "LEVEL_2_ACTION")
        self.assertTrue(self.db.claim_task_attempt(task_id, "a1", ("CREATED",)))
        self.assertTrue(self.db.finalize_task_attempt(
            task_id=task_id, attempt_id="a1", status="COMPLETED",
            checkpoint_state="DONE", checkpoint_plan=None,
            failed_verification=None, replans_count=0,
            event_type="TASK_COMPLETED", event_payload={"task_id": task_id},
        ))
        self.assertFalse(self.db.update_task_status(task_id, "RUNNING"))
        self.assertEqual(self.db.get_task(task_id)["status"], "COMPLETED")


class TestVerifierAuthorityWiring(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.workspace = self.temp_dir.name
        self._skip_subprocess = os.environ.pop("SKIP_SUBPROCESS_TESTS", None)

    def tearDown(self):
        if self._skip_subprocess is not None:
            os.environ["SKIP_SUBPROCESS_TESTS"] = self._skip_subprocess
        self.temp_dir.cleanup()

    def test_required_not_run_tests_block_success(self):
        controller = AgentStateMachineController(workspace_dir=self.workspace)
        result = controller._stage_verifier(user_goal="Ejecuta las pruebas y valida")
        self.assertFalse(result["success"])
        self.assertEqual(result["authority"], "VerificationEngine")
        self.assertEqual(result["state"], "FAIL")
        self.assertTrue(any(c["check_id"] == "tests" and c["status"] == "NOT_RUN" for c in result["checks"]))

    def test_missing_ruff_is_blocked_not_failed(self):
        with open(os.path.join(self.workspace, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

        def fake_run(cmd, *_args, **_kwargs):
            joined = " ".join(str(c) for c in cmd)
            if "git status" in joined:
                return _Result(0, " M app.py\n")
            if "ruff" in joined:
                return _Result(1, "No module named ruff\n")
            return _Result(0)

        with mock.patch.object(agent_pipeline.subprocess, "run", side_effect=fake_run):
            controller = AgentStateMachineController(workspace_dir=self.workspace)
            result = controller._stage_verifier(user_goal="Refactoriza el modulo app.py")

        self.assertFalse(result["success"])
        self.assertEqual(result["state"], "BLOCKED")
        self.assertEqual(result["block_code"], "VERIFIER_UNAVAILABLE")


if __name__ == "__main__":
    unittest.main()
