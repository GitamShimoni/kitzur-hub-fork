"""Every package the app imports is installed in the Docker image (``uv sync --no-dev``).

Developer note: tests run with the dev group installed, so without this an app import of a
dev-only package passes every test and crashes the container at startup.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = Path(__file__).resolve().parents[1].name


def test_app_imports_only_runtime_dependencies() -> None:
    """``scripts/runtime_deps.py`` finds no app import outside the runtime dependencies."""
    script = ROOT / "scripts" / "runtime_deps.py"
    result = subprocess.run(
        [sys.executable, str(script), SERVICE], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stdout + result.stderr
