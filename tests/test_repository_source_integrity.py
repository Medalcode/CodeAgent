"""Repository source-integrity guard.

``VerificationEngine`` fails closed: when a task does not modify Python files,
the verifier falls back to scanning *every* Python file in the workspace and
reports AST/ruff failures for the whole task. A single syntactically invalid
``.py`` file at the repository root therefore makes unrelated tasks FAIL, which
is what happened with ``accidental_complexity.py``.

This test protects that invariant: every Python source file the verifier would
scan must at least parse.
"""
import ast
import os
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Same exclusions the verifier applies when walking the workspace.
_EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "graphify-out",
    ".pytest-tmp",
    ".ruff_cache",
    ".mypy_cache",
}


def _iter_python_sources():
    for root, dirs, files in os.walk(REPO_ROOT):
        dirs[:] = [d for d in dirs if d not in _EXCLUDED_DIRS]
        for name in files:
            if name.endswith(".py"):
                yield os.path.join(root, name)


class TestRepositorySourceIntegrity(unittest.TestCase):
    def test_every_scanned_python_source_parses(self):
        failures = []
        count = 0
        for path in _iter_python_sources():
            count += 1
            rel = os.path.relpath(path, REPO_ROOT)
            try:
                # ``utf-8-sig`` mirrors the canonical verifier: a UTF-8 BOM is
                # valid for CPython and must not be reported as a syntax error.
                with open(path, encoding="utf-8-sig") as handle:
                    ast.parse(handle.read(), filename=rel)
            except SyntaxError as exc:
                failures.append(f"{rel}:{exc.lineno}: {exc.msg}")
            except UnicodeDecodeError as exc:
                failures.append(f"{rel}: not valid UTF-8 ({exc})")
        self.assertGreater(count, 0, "no Python sources were scanned")
        self.assertEqual([], failures, "unparseable Python sources: " + "; ".join(failures))


if __name__ == "__main__":
    unittest.main()
