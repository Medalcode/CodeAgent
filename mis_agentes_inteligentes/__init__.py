"""Package mis_agentes_inteligentes with stable legacy import aliases.

Historically the project was importable both as a set of top-level modules
(``import tools``, because ``mis_agentes_inteligentes`` was on ``sys.path``)
and as a package (``from mis_agentes_inteligentes import tools``). Importing
the same source file twice produced distinct module objects, distinct classes
and duplicated module-level singletons (database manager, event bus).

This module makes both spellings resolve to a single module object:

* eager modules are bound to both ``sys.modules`` keys during package init;
* ``_AliasFinder`` redirects any later import of the other spelling to the
  module object that is already loaded, so identity is independent of the
  order in which callers import things.
"""
import importlib
import importlib.abc
import importlib.util
import sys

_PACKAGE = sys.modules[__name__]

# storage/runtime are bound first so their own ``from storage.database import``
# and ``from runtime.event_bus import`` statements resolve against the aliases
# created here instead of triggering a second copy of the module.
_MODULES = ("storage", "runtime", "tools", "agent_pipeline", "agents")

_SUBMODULES = (
    ("storage", "database"),
    ("runtime", "event_bus"),
    ("runtime", "runtime"),
)

# ``main`` is not imported eagerly: ``tools`` triggers this package while it is
# still executing, and ``main`` dereferences ``tools`` attributes at module
# level. The alias finder below still guarantees a single ``main`` object.
_LAZY_MODULES = ("main",)

_ALIASES = {}
for _name in (*_MODULES, *_LAZY_MODULES):
    _ALIASES[_name] = f"{__name__}.{_name}"
for _parent, _child in _SUBMODULES:
    _ALIASES[f"{_parent}.{_child}"] = f"{__name__}.{_parent}.{_child}"

_PAIRS = {}
for _short, _qualified in _ALIASES.items():
    _PAIRS[_short] = _qualified
    _PAIRS[_qualified] = _short


def _bind_module(name: str):
    """Bind a submodule to its legacy top-level alias without duplicating it."""
    package_name = f"{__name__}.{name}"
    module = sys.modules.get(package_name) or sys.modules.get(name)
    if module is None:
        module = importlib.import_module(f".{name}", __name__)
    sys.modules[package_name] = module
    sys.modules[name] = module
    setattr(_PACKAGE, name, module)
    return module


class _ExistingModuleLoader(importlib.abc.Loader):
    """Loader that hands back an already-imported module object."""

    def __init__(self, module):
        self._module = module

    def create_module(self, _spec):
        return self._module

    def exec_module(self, _module):
        return None

    def is_package(self, _fullname):
        return hasattr(self._module, "__path__")


class _AliasFinder(importlib.abc.MetaPathFinder):
    """Resolve an alias import to the module object already loaded."""

    def find_spec(self, fullname, _path=None, _target=None):
        counterpart = _PAIRS.get(fullname)
        if counterpart is None:
            return None
        module = sys.modules.get(counterpart)
        if module is None:
            return None
        spec = importlib.util.spec_from_loader(fullname, _ExistingModuleLoader(module))
        if spec is not None and hasattr(module, "__path__"):
            spec.submodule_search_locations = list(module.__path__)
        return spec


if not any(isinstance(finder, _AliasFinder) for finder in sys.meta_path):
    sys.meta_path.insert(0, _AliasFinder())


def __getattr__(name):
    if name in _LAZY_MODULES:
        return _bind_module(name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


for _module_name in _MODULES:
    _bind_module(_module_name)

for _parent_name, _child in _SUBMODULES:
    _parent = sys.modules[f"{__name__}.{_parent_name}"]
    _package_name = f"{__name__}.{_parent_name}.{_child}"
    _alias_name = f"{_parent_name}.{_child}"
    _module = (
        sys.modules.get(_package_name)
        or sys.modules.get(_alias_name)
        or getattr(_parent, _child, None)
    )
    if _module is None:
        _module = importlib.import_module(f".{_parent_name}.{_child}", __name__)
    sys.modules[_package_name] = _module
    sys.modules[_alias_name] = _module
    setattr(_parent, _child, _module)
