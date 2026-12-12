"""The default collector can keep runtime metrics outside the source tree."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class MetricsLocationTests(unittest.TestCase):
    def test_environment_override_keeps_metrics_in_requested_directory(self):
        module = Path(__file__).resolve().parents[1] / "mis_agentes_inteligentes" / "benchmark_metrics.py"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "metrics.json"
            explicit = Path(directory) / "explicit.json"
            env = os.environ.copy()
            env["CODEAGENT_METRICS_FILE"] = str(target)
            code = (
                "import importlib.util, sys; "
                "spec = importlib.util.spec_from_file_location('isolated_metrics', sys.argv[1]); "
                "module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); "
                "module.BenchmarkMetricsCollector().record_tool_event('example', True); "
                "module.BenchmarkMetricsCollector(sys.argv[2]).record_tool_event('explicit', True)"
            )
            subprocess.run([sys.executable, "-c", code, str(module), str(explicit)], env=env, check=True)
            data = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(data["total_tool_calls"], 1)
            self.assertEqual(data["successful_tool_calls"], 1)
            self.assertEqual(json.loads(explicit.read_text(encoding="utf-8"))["total_tool_calls"], 1)


if __name__ == "__main__":
    unittest.main()
