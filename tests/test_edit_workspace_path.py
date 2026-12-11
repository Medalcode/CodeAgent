from pathlib import Path
from tempfile import TemporaryDirectory

from mis_agentes_inteligentes.tools import (
    editar_archivo_search_replace,
    get_active_workspace,
    set_active_workspace,
)


def test_relative_edit_uses_active_workspace():
    with TemporaryDirectory() as directory:
        target = Path(directory) / "example.py"
        target.write_text("value = 1\n", encoding="utf-8")
        previous = get_active_workspace()
        try:
            set_active_workspace(directory)
            result = editar_archivo_search_replace("example.py", "value = 1", "value = 2")
            assert "Éxito" in result
            assert target.read_text(encoding="utf-8") == "value = 2\n"
        finally:
            set_active_workspace(previous)
