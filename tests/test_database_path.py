"""Regression tests for development database path resolution."""
from pathlib import Path

from mis_agentes_inteligentes.storage.database import _resolve_default_db_path


def test_default_database_uses_repository_root_in_a_checkout(monkeypatch):
    monkeypatch.delenv("CODEAGENT_DB_PATH", raising=False)

    db_path = Path(_resolve_default_db_path())

    assert db_path.parent == Path(__file__).resolve().parents[1]
    assert db_path.name == "codeagent_desktop.db"
