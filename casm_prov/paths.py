"""Repository-local code paths and configurable external data paths."""

from __future__ import annotations

import os
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
CASM_HOME = REPO_ROOT.parent

BASE_PY = Path(os.environ.get("CASM_BASE_PY", REPO_ROOT / "base")).resolve()
WORLD_PY = Path(os.environ.get("CASM_WORLD_PY", REPO_ROOT / "casm_world")).resolve()
CASM_DIR = Path(
    os.environ.get("CASM_DIR", os.environ.get("CASM_DATA_DIR", CASM_HOME / "CASM20260514"))
).resolve()
PROV_DIR = Path(
    os.environ.get("CASM_PROV_DATA_DIR", CASM_HOME / "各省平衡表")
).resolve()


def add_code_path(path: Path) -> None:
    """Prepend a repository code directory once, without shadowing it later."""
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)
