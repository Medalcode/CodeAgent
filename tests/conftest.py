"""Canonical import roots for both pytest and unittest-style test modules."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

for path in (str(ROOT),):
    if path not in sys.path:
        sys.path.insert(0, path)

# Load compatibility aliases before legacy top-level test imports occur.
import mis_agentes_inteligentes  # noqa: E402,F401
