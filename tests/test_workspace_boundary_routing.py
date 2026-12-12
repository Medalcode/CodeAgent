import unittest

from sdd_contract.task_router import TaskRouter, TaskType


class WorkspaceBoundaryRoutingTests(unittest.TestCase):
    def test_scoped_negation_preserves_action(self):
        prompt = "Corrige archivo.py. No modifiques nada fuera del workspace."
        self.assertEqual(TaskRouter().classify(prompt).task_type, TaskType.ACTION)

    def test_separate_global_prohibition_remains_effective(self):
        prompt = "Corrige archivo.py. No modifiques nada fuera del workspace. No modifiques nada."
        self.assertEqual(TaskRouter().classify(prompt).task_type, TaskType.CHAT)

    def test_general_prohibition_remains_chat(self):
        prompt = "Responde OK. No modifiques nada, no crees archivos y no ejecutes comandos."
        self.assertEqual(TaskRouter().classify(prompt).task_type, TaskType.CHAT)
