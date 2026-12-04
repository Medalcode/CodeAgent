import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(code):
    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}mis_agentes_inteligentes"
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )


class TestModuleIdentityTI1(unittest.TestCase):
    def test_top_level_pipeline_then_package_is_singleton(self):
        result = _run(
            "import agent_pipeline\n"
            "from mis_agentes_inteligentes import agent_pipeline as pkg\n"
            "assert agent_pipeline is pkg, 'module identity diverged'\n"
            "print('ok')\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)

    def test_package_first_then_top_level_tools_is_singleton(self):
        result = _run(
            "from mis_agentes_inteligentes import tools as pkg\n"
            "import tools as top\n"
            "assert pkg is top, 'tools identity diverged'\n"
            "print('ok')\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)

    def test_package_first_then_top_level_storage_and_runtime(self):
        result = _run(
            "from mis_agentes_inteligentes.storage import database as pkg_db\n"
            "from mis_agentes_inteligentes.runtime import runtime as pkg_rt\n"
            "from storage import database as top_db\n"
            "from runtime import runtime as top_rt\n"
            "assert pkg_db is top_db, 'storage identity diverged'\n"
            "assert pkg_rt is top_rt, 'runtime identity diverged'\n"
            "print('ok')\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok", result.stdout)


if __name__ == "__main__":
    unittest.main()
