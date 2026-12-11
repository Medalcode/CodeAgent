import http.client
import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch

from mis_agentes_inteligentes import localcode_server as server


class TestServerSecurity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.workspace = os.path.join(self.tmp.name, "workspace")
        os.mkdir(self.workspace)
        self.workspace_patch = patch.object(server, "ACTIVE_WORKSPACE_DIR", self.workspace)
        self.workspace_patch.start()
        self.httpd = server.ThreadedTCPServer(("127.0.0.1", 0), server.LocalCodeProxyHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join()
        self.workspace_patch.stop()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.httpd.server_address[1])
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse()
            data = response.read()
            return response.status, response.headers, data
        finally:
            conn.close()

    def test_cross_origin_and_rebinding_rejected(self):
        for headers in ({"Origin": "https://attacker.example"}, {"Host": "attacker.example"},
                        {"Sec-Fetch-Site": "cross-site"}):
            status, _, _ = self.request("POST", "/api/fs/save", "{}", headers)
            self.assertEqual(status, 403)

    def test_mutations_require_instance_token(self):
        for token in (None, "wrong-token"):
            headers = {"Content-Type": "application/json"}
            if token:
                headers["X-CodeAgent-Token"] = token
            status, _, _ = self.request("POST", "/api/fs/save", "{}", headers)
            self.assertEqual(status, 403)

    def test_static_source_is_not_served(self):
        status, _, _ = self.request("GET", "/mis_agentes_inteligentes/localcode_server.py")
        self.assertEqual(status, 404)

    def test_save_confines_relative_absolute_and_symlink_paths(self):
        def save(path):
            return self.request("POST", "/api/fs/save", json.dumps({"path": path, "content": "ok"}),
                                {"Content-Type": "application/json", "X-CodeAgent-Token": server.SERVER_AUTH_TOKEN})[0]
        self.assertEqual(save("nested/file.txt"), 200)
        self.assertEqual(save("../outside.txt"), 403)
        self.assertEqual(save(os.path.join(self.tmp.name, "outside.txt")), 403)
        link = os.path.join(self.workspace, "link")
        try:
            os.symlink(self.tmp.name, link, target_is_directory=True)
        except OSError:
            return
        self.assertEqual(save("link/outside.txt"), 403)


if __name__ == "__main__":
    unittest.main()
