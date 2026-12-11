import os
import tempfile
import unittest

from desktop_app import DesktopIDEApi
from mis_agentes_inteligentes.tools import (
    get_active_workspace,
    set_active_workspace,
)


class TestDesktopIDEApi(unittest.TestCase):

    def setUp(self):
        self.api = DesktopIDEApi()
        self.temp = tempfile.TemporaryDirectory()
        self.temp_dir = self.temp.name
        self.old_workspace = get_active_workspace()
        set_active_workspace(self.temp_dir)

    def tearDown(self):
        set_active_workspace(self.old_workspace)
        self.temp.cleanup()

    def test_write_file_direct(self):
        target_path = os.path.join(self.temp_dir, "test_file.py")
        content = "print('Hello CodeAgent IDE v5.0')"

        success = self.api.write_file(target_path, content)
        self.assertTrue(success)
        self.assertTrue(os.path.exists(target_path))

        with open(target_path, encoding="utf-8") as f:
            read_content = f.read()
        self.assertEqual(read_content, content)

    def test_workspace_management(self):
        old_ws = get_active_workspace()
        set_active_workspace(self.temp_dir)
        self.assertEqual(get_active_workspace(), self.temp_dir)
        if old_ws:
            set_active_workspace(old_ws)

    def test_write_file_rejects_outside_workspace(self):
        self.assertFalse(self.api.write_file(os.path.join(self.temp_dir, "..", "outside.txt"), "x"))


if __name__ == "__main__":
    unittest.main()
