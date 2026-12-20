"""Fail when a service's app code imports a package its Docker image does not install.

The images run ``uv sync --locked --no-dev``, but tests run with the dev group installed, so an
app import of a dev-only package (pytest, hypothesis) or of an undeclared one passes every test
and crashes the container at startup. This reads the service's ``uv.lock``, follows its runtime
dependencies only, and checks every third-party import in ``<service>/app`` against that set.

Run it with the service's own interpreter, so installed packages map imports to distributions:
``uv run --project backend python scripts/runtime_deps.py backend``.
"""

import ast
import re
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = "app"
OWN_PACKAGES = frozenset({APP_DIR})
LOCK = "uv.lock"
PYPROJECT = "pyproject.toml"
SEPARATORS = re.compile(r"[-_.]+")
# Lock sources of the repo's own path packages (contracts), which packages_distributions() does
# not map because an editable install has no top-level module record.
LOCAL_SOURCES = frozenset({"editable", "directory"})


def normalize(name: str) -> str:
    """Return a distribution name in PEP 503 normal form, for comparing names.

    Args:
        name: A distribution name as written anywhere.

    Returns:
        Lower case, with runs of ``-``, ``_`` and ``.`` as one ``-``.
    """
    return SEPARATORS.sub("-", name).lower()


def runtime_closure(lock: dict, root: str) -> set[str]:
    """Return every distribution the root package installs without its dev group.

    Args:
        lock: The parsed ``uv.lock``.
        root: The service's own package name.

    Returns:
        Normalized names, the root's runtime dependencies and theirs, extras followed.
    """
    packages = {normalize(package["name"]): package for package in lock["package"]}
    seen: set[str] = set()
    pending: list[tuple[str, tuple[str, ...]]] = [(normalize(root), ())]
    while pending:
        name, extras = pending.pop()
        package = packages.get(name)
        if package is None:
            continue
        edges = list(package.get("dependencies", []))
        for extra in extras:
            edges += package.get("optional-dependencies", {}).get(extra, [])
        for edge in edges:
            child = normalize(edge["name"])
            child_extras = tuple(edge.get("extra", ()))
            key = f"{child}[{','.join(sorted(child_extras))}]"
            if key in seen:
                continue
            seen.add(key)
            pending.append((child, child_extras))
    return {key.split("[")[0] for key in seen}


def local_packages(lock: dict) -> dict[str, list[str]]:
    """Map the import name of each path package in the lock to its distribution name.

    Args:
        lock: The parsed ``uv.lock``.

    Returns:
        For example ``{"kitzur_contracts": ["kitzur-contracts"]}``.
    """
    return {
        normalize(package["name"]).replace("-", "_"): [package["name"]]
        for package in lock["package"]
        if LOCAL_SOURCES & set(package.get("source", {}))
    }


def app_imports(app_dir: Path) -> dict[str, list[str]]:
    """Map each top-level module the app imports to the files that import it.

    Args:
        app_dir: The service's application package.

    Returns:
        Absolute imports only; the app's own package and the standard library are left out.
    """
    found: dict[str, list[str]] = {}
    for path in sorted(app_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                top = name.split(".")[0]
                if top in OWN_PACKAGES or top in sys.stdlib_module_names:
                    continue
                found.setdefault(top, []).append(str(path.relative_to(app_dir.parent)))
    return found


def problems(service_dir: Path, modules_to_dists: dict[str, list[str]]) -> list[str]:
    """Return one line per app import the service's runtime install would not provide.

    Args:
        service_dir: The service folder, holding ``pyproject.toml``, ``uv.lock`` and ``app/``.
        modules_to_dists: Top-level module name to the distributions that provide it.

    Returns:
        Readable failure lines; empty when every import is installed at runtime.
    """
    root = tomllib.loads((service_dir / PYPROJECT).read_text())["project"]["name"]
    lock = tomllib.loads((service_dir / LOCK).read_text())
    runtime = runtime_closure(lock, root)
    modules_to_dists = {**modules_to_dists, **local_packages(lock)}
    lines = []
    for module, files in sorted(app_imports(service_dir / APP_DIR).items()):
        dists = {normalize(dist) for dist in modules_to_dists.get(module, [])}
        if not dists:
            lines.append(f"{module}: no installed distribution provides it ({files[0]})")
        elif not dists & runtime:
            names = ", ".join(sorted(dists))
            lines.append(f"{module} ({names}): dev-only or undeclared, imported in {files[0]}")
    return lines


def main(argv: list[str]) -> int:
    """Check one service and print what its image would be missing.

    Args:
        argv: ``[service]``, for example ``["backend"]``.

    Returns:
        0 when every app import is a runtime dependency, 1 otherwise.
    """
    service = argv[0]
    found = problems(ROOT / service, packages_distributions())
    for line in found:
        print(f"{service}: {line}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
