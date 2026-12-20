"""``scripts/runtime_deps.py``: the runtime closure of a lock and the imports it must cover."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from runtime_deps import normalize, problems, runtime_closure

ROOT_NAME = "svc"
LOCK = {
    "package": [
        {
            "name": ROOT_NAME,
            "source": {"virtual": "."},
            "dependencies": [{"name": "Web_Kit", "extra": ["standard"]}, {"name": "contracts"}],
            "dev-dependencies": {"dev": [{"name": "pytest"}]},
        },
        {
            "name": "web-kit",
            "dependencies": [{"name": "core"}],
            "optional-dependencies": {"standard": [{"name": "yaml-lib"}]},
        },
        {"name": "core"},
        {"name": "yaml-lib"},
        {"name": "contracts", "source": {"editable": "../contracts"}},
        {"name": "pytest", "dependencies": [{"name": "pluggy"}]},
        {"name": "pluggy"},
    ]
}
LOCK_TOML = """
[[package]]
name = "svc"
source = { virtual = "." }
dependencies = [{ name = "core" }, { name = "contracts" }]

[package.dev-dependencies]
dev = [{ name = "pytest" }]

[[package]]
name = "core"

[[package]]
name = "contracts"
source = { editable = "../contracts" }

[[package]]
name = "pytest"
"""
INSTALLED = {"core": ["core"], "pytest": ["pytest"]}


def service(tmp_path: Path, code: str) -> Path:
    """Write a one-module service with the small lock above.

    Args:
        tmp_path: Pytest's temporary folder.
        code: Source of ``app/main.py``.

    Returns:
        The service folder.
    """
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text(code)
    (tmp_path / "pyproject.toml").write_text(f'[project]\nname = "{ROOT_NAME}"\n')
    (tmp_path / "uv.lock").write_text(LOCK_TOML)
    return tmp_path


def test_closure_follows_extras_and_skips_the_dev_group() -> None:
    """Extras pull their optional dependencies in; pytest and its own deps stay out."""
    assert runtime_closure(LOCK, ROOT_NAME) == {"web-kit", "core", "yaml-lib", "contracts"}


def test_names_compare_in_normal_form() -> None:
    """``Web_Kit`` and ``web-kit`` are the same distribution."""
    assert normalize("Web_Kit") == normalize("web.kit") == "web-kit"


def test_runtime_and_local_imports_pass(tmp_path: Path) -> None:
    """Stdlib, the app itself, a runtime dependency and a path package are all fine."""
    code = "import json\nimport app.x\nimport core\nfrom contracts.enums import X\n"
    assert problems(service(tmp_path, code), INSTALLED) == []


def test_a_dev_only_import_fails(tmp_path: Path) -> None:
    """``import pytest`` in app code would crash the image, so it is reported."""
    found = problems(service(tmp_path, "import pytest\n"), INSTALLED)
    assert len(found) == 1
    assert found[0].startswith("pytest")


def test_an_import_nothing_provides_fails(tmp_path: Path) -> None:
    """A module no installed distribution provides is reported too."""
    assert problems(service(tmp_path, "from missing.sub import y\n"), INSTALLED)
