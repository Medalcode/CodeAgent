import json
import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_PROBE = r"""
import importlib
import json
import sys


def m(name):
    return importlib.import_module(name)


ORDER = "{order}"
if ORDER == "top_first":
    top_tools = m("tools")
    top_pipeline = m("agent_pipeline")
    top_agents = m("agents")
    top_main = m("main")
    top_event_bus = m("runtime.event_bus")
    top_db = m("storage.database")
    pkg = m("mis_agentes_inteligentes")
    pkg_tools = m("mis_agentes_inteligentes.tools")
    pkg_pipeline = m("mis_agentes_inteligentes.agent_pipeline")
    pkg_agents = m("mis_agentes_inteligentes.agents")
    pkg_main = m("mis_agentes_inteligentes.main")
    pkg_event_bus = m("mis_agentes_inteligentes.runtime.event_bus")
    pkg_db = m("mis_agentes_inteligentes.storage.database")
else:
    pkg = m("mis_agentes_inteligentes")
    pkg_tools = m("mis_agentes_inteligentes.tools")
    pkg_pipeline = m("mis_agentes_inteligentes.agent_pipeline")
    pkg_agents = m("mis_agentes_inteligentes.agents")
    pkg_main = m("mis_agentes_inteligentes.main")
    pkg_event_bus = m("mis_agentes_inteligentes.runtime.event_bus")
    pkg_db = m("mis_agentes_inteligentes.storage.database")
    top_tools = m("tools")
    top_pipeline = m("agent_pipeline")
    top_agents = m("agents")
    top_main = m("main")
    top_event_bus = m("runtime.event_bus")
    top_db = m("storage.database")

report = {{
    "tools": top_tools is pkg_tools,
    "agent_pipeline": top_pipeline is pkg_pipeline,
    "agents": top_agents is pkg_agents,
    "main": top_main is pkg_main,
    "event_bus": top_event_bus is pkg_event_bus,
    "storage_database": top_db is pkg_db,
    "class_pipeline": top_pipeline.AgentStateMachineController is pkg_pipeline.AgentStateMachineController,
    "class_event_bus": top_event_bus.EventBus is pkg_event_bus.EventBus,
    "class_database_manager": top_db.DatabaseManager is pkg_db.DatabaseManager,
    "func_get_db_manager": top_db.get_db_manager is pkg_db.get_db_manager,
    "singleton_event_bus": top_event_bus.get_event_bus() is pkg_event_bus.get_event_bus(),
    "singleton_db_manager": top_db.get_db_manager() is pkg_db.get_db_manager(),
    "tool_function": top_tools.ejecutar_comando_terminal is pkg_tools.ejecutar_comando_terminal,
    "tools_map": top_main.TOOLS_MAP["Terminal Integrada"] is pkg_tools.ejecutar_comando_terminal,
}}
print(json.dumps(report))
"""

_CACHE = {}


def _run(code):
    env = os.environ.copy()
    env["PYTHONPATH"] = (
        f"{REPO_ROOT}{os.pathsep}{os.path.join(REPO_ROOT, 'mis_agentes_inteligentes')}"
    )
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )


def _report(order):
    """Run each import order once per test module and reuse the result."""
    if order not in _CACHE:
        result = _run(_PROBE.format(order=order))
        if result.returncode != 0:
            raise AssertionError(f"{order} probe failed: {result.stderr}")
        _CACHE[order] = json.loads(result.stdout.strip().splitlines()[-1])
    return _CACHE[order]


class _IdentityAssertions:
    ORDER = None

    def assert_identity(self, key):
        report = _report(self.ORDER)
        self.assertTrue(report[key], f"{key} identity diverged in {self.ORDER} order")


class TestTopFirstIdentity(_IdentityAssertions, unittest.TestCase):
    ORDER = "top_first"

    def test_tools(self):
        self.assert_identity("tools")

    def test_agent_pipeline_module_and_class(self):
        self.assert_identity("agent_pipeline")
        self.assert_identity("class_pipeline")

    def test_agents(self):
        self.assert_identity("agents")

    def test_main(self):
        self.assert_identity("main")

    def test_event_bus_module_class_and_singleton(self):
        self.assert_identity("event_bus")
        self.assert_identity("class_event_bus")
        self.assert_identity("singleton_event_bus")

    def test_storage_database_module_class_and_singleton(self):
        self.assert_identity("storage_database")
        self.assert_identity("class_database_manager")
        self.assert_identity("func_get_db_manager")
        self.assert_identity("singleton_db_manager")

    def test_tool_function_identity(self):
        self.assert_identity("tool_function")
        self.assert_identity("tools_map")


class TestPackageFirstIdentity(_IdentityAssertions, unittest.TestCase):
    ORDER = "package_first"

    def test_tools(self):
        self.assert_identity("tools")

    def test_agent_pipeline_module_and_class(self):
        self.assert_identity("agent_pipeline")
        self.assert_identity("class_pipeline")

    def test_agents(self):
        self.assert_identity("agents")

    def test_main(self):
        self.assert_identity("main")

    def test_event_bus_module_class_and_singleton(self):
        self.assert_identity("event_bus")
        self.assert_identity("class_event_bus")
        self.assert_identity("singleton_event_bus")

    def test_storage_database_module_class_and_singleton(self):
        self.assert_identity("storage_database")
        self.assert_identity("class_database_manager")
        self.assert_identity("func_get_db_manager")
        self.assert_identity("singleton_db_manager")

    def test_tool_function_identity(self):
        self.assert_identity("tool_function")
        self.assert_identity("tools_map")


if __name__ == "__main__":
    unittest.main()
