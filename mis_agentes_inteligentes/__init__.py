"""Package mis_agentes_inteligentes with stable legacy import aliases."""
import importlib
import sys

_PACKAGE = sys.modules[__name__]


def _bind_module(name: str):
    """Bind a submodule to its legacy top-level alias without duplicating it."""
    package_name = f"{__name__}.{name}"
    existing = sys.modules.get(name)
    if existing is not None:
        sys.modules[package_name] = existing
    else:
        existing = importlib.import_module(f".{name}", __name__)
        sys.modules[name] = existing
    setattr(_PACKAGE, name, existing)
    return existing


_runtime = _bind_module("runtime")
_storage = _bind_module("storage")

for _parent_name, _child, _parent in (
    ("runtime", "event_bus", _runtime),
    ("runtime", "runtime", _runtime),
    ("storage", "database", _storage),
):
    _module = getattr(_parent, _child, None)
    if _module is None:
        _module = importlib.import_module(f".{_parent_name}.{_child}", __name__)
    sys.modules[f"{_parent_name}.{_child}"] = _module
    setattr(_parent, _child, _module)

for _name in ("tools", "agent_pipeline", "agents"):
    _bind_module(_name)
