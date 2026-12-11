"""The canonical verifier must tolerate a UTF-8 BOM in Python sources.

CPython's tokenizer accepts a UTF-8 BOM, so a BOM-prefixed file is valid Python
and runs normally. The verifier, however, read files with ``encoding="utf-8"``
and then ``ast.parse``-d the resulting string, where the BOM survives as
U+FEFF and raises ``SyntaxError: invalid non-printable character``. That made
any otherwise-valid workspace containing a BOM file fail verification.
"""
import ast
import os
import tempfile
import unittest

from agent_pipeline import _read_python_source

BOM = b"\xef\xbb\xbf"


class TestPythonSourceEncoding(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.temp_dir.cleanup()

    def _write(self, name, data: bytes) -> str:
        path = os.path.join(self.temp_dir.name, name)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def test_bom_prefixed_source_is_parsed(self):
        path = self._write("bom_module.py", BOM + b"valor = 1\n")
        source = _read_python_source(path)
        self.assertFalse(source.startswith("\ufeff"), "BOM was not stripped")
        ast.parse(source)
        self.assertIn("valor = 1", source)

    def test_plain_source_is_unchanged(self):
        path = self._write("plain_module.py", b"valor = 2\n")
        self.assertEqual(_read_python_source(path), "valor = 2\n")

    def test_non_ascii_source_is_preserved(self):
        path = self._write("unicode_module.py", "nombre = 'ñandú'\n".encode())
        source = _read_python_source(path)
        self.assertIn("ñandú", source)


if __name__ == "__main__":
    unittest.main()
