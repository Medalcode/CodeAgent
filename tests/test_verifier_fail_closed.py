import os
import tempfile
import unittest
from unittest import mock

from mis_agentes_inteligentes import agent_pipeline
from mis_agentes_inteligentes.agent_pipeline import AgentStateMachineController


class _Result:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _fake_run_factory(overrides):
    calls = []

    def fake_run(cmd, *_args, **_kwargs):
        calls.append(list(cmd))
        joined = " ".join(str(c) for c in cmd)
        for needle, result in overrides.items():
            if needle in joined:
                return result
        return _Result(0)

    return fake_run, calls


class TestVerifierFailClosed(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.workspace = self.temp_dir.name
        with open(os.path.join(self.workspace, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        self._old_skip = os.environ.pop("SKIP_SUBPROCESS_TESTS", None)

    def tearDown(self):
        if self._old_skip is not None:
            os.environ["SKIP_SUBPROCESS_TESTS"] = self._old_skip
        self.temp_dir.cleanup()

    def _patched(self, overrides):
        fake_run, calls = _fake_run_factory(overrides)
        patcher = mock.patch.object(agent_pipeline.subprocess, "run", side_effect=fake_run)
        patcher.start()
        self.addCleanup(patcher.stop)
        return calls

    def test_ruff_failure_is_detected(self):
        calls = self._patched({
            "git status": _Result(0, " M app.py\n"),
            "ruff": _Result(1, "app.py:1:1 E999 SyntaxError\n"),
        })
        controller = AgentStateMachineController(workspace_dir=self.workspace)
        verification = controller._stage_verifier()
        self.assertTrue(any("ruff" in " ".join(c) for c in calls), "ruff was never executed")
        self.assertEqual(verification["ruff_status"], "FAIL")
        self.assertFalse(verification["success"])

    def test_pytest_failure_not_masked_by_unittest_fallback(self):
        os.makedirs(os.path.join(self.workspace, "tests"), exist_ok=True)
        with open(os.path.join(self.workspace, "tests", "test_app.py"), "w", encoding="utf-8") as f:
            f.write("def test_ok():\n    assert True\n")
        self._patched({
            "git status": _Result(0, " M app.py\n?? tests/test_app.py\n"),
            "pytest": _Result(1, "1 failed\n"),
            "unittest": _Result(0, "", "Ran 1 test in 0.001s\n\nOK\n"),
            "ruff": _Result(0),
        })
        controller = AgentStateMachineController(workspace_dir=self.workspace)
        verification = controller._stage_verifier(user_goal="Ejecuta los tests y valida")
        self.assertEqual(verification["tests_status"], "FAIL")
        self.assertFalse(verification["success"])

    def test_zero_collected_when_tests_required_is_not_pass(self):
        os.makedirs(os.path.join(self.workspace, "tests"), exist_ok=True)
        self._patched({
            "git status": _Result(0, " M app.py\n"),
            "pytest": _Result(5, "no tests ran\n"),
            "ruff": _Result(0),
        })
        controller = AgentStateMachineController(workspace_dir=self.workspace)
        verification = controller._stage_verifier(user_goal="Añade pruebas y ejecuta pytest")
        self.assertEqual(verification["tests_status"], "FAIL")
        self.assertFalse(verification["success"])


if __name__ == "__main__":
    unittest.main()
