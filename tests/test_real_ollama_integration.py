"""Optional integration against a running CodeAgent and actual local Ollama."""
import json
import os
import unittest
import urllib.request


@unittest.skipUnless(os.environ.get("CODEAGENT_REAL_CHAT_URL"), "requires an explicitly configured real backend and Ollama")
class TestRealOllamaIntegration(unittest.TestCase):
    def test_chat_with_real_model(self):
        payload = json.dumps({"prompt": "Responde únicamente con OK.",
                              "model": os.environ.get("CODEAGENT_REAL_MODEL", "qwen2.5-coder:14b")}).encode("utf-8")
        request = urllib.request.Request(os.environ["CODEAGENT_REAL_CHAT_URL"], data=payload,
                                         headers={"Content-Type": "application/json", "X-CodeAgent-Token": os.environ.get("CODEAGENT_REAL_AUTH_TOKEN", "")}, method="POST")
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.load(response)
        self.assertTrue(result.get("success"), result)
        self.assertTrue(result.get("respuesta"))
        self.assertEqual(result.get("metricas", {}).get("task_type"), "CHAT")
