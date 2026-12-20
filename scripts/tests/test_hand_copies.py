"""Values copied by hand across a service boundary still match their source (Code standard 3).

``frontend/src/config/constants.ts`` marks several values "mirrors backend", and the two proxies
(nginx in Compose, Caddy on Azure) cap request bodies just above the backend's upload limit.
Nothing generates these copies, so without this test an agent can change one side, keep every
suite green, and ship uploads the proxy refuses or file types the backend rejects.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONSTANTS_TS = ROOT / "frontend" / "src" / "config" / "constants.ts"
NGINX = ROOT / "frontend" / "nginx.conf"
CADDYFILE = ROOT / "deploy" / "azure" / "Caddyfile"
LECTURES_ROUTER = ROOT / "backend" / "app" / "routers" / "lectures.py"
QUESTIONS_ROUTER = ROOT / "backend" / "app" / "routers" / "questions.py"
DEPS = ROOT / "backend" / "app" / "deps.py"
IMPORTERS = ROOT / "backend" / "app" / "importers" / "__init__.py"
MATERIALS = ROOT / "backend" / "app" / "materials.py"
BYTES_PER_MEGABYTE = 1024 * 1024
# The proxies add room for the multipart envelope; more than this would let a body through
# that the backend then refuses only after reading it.
ENVELOPE_MAX_MEGABYTES = 1
NUMBER_PRODUCT = re.compile(r"^[\d_\s*]+$")


def _module_value(path: Path, name: str) -> ast.expr:
    """Return the expression a module-level name is assigned.

    Args:
        path: A Python source file.
        name: The assigned name.

    Returns:
        The assigned expression node.
    """
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        targets = node.targets if isinstance(node, ast.Assign) else []
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return node.value
    raise LookupError(f"{name} in {path}")


def _python_int(path: Path, name: str) -> int:
    """Return a module-level integer constant."""
    value = ast.literal_eval(_module_value(path, name))
    if not isinstance(value, int):
        raise TypeError(name)
    return value


def _python_dict_keys(path: Path, name: str) -> set[str]:
    """Return the string keys of a module-level dict literal."""
    value = _module_value(path, name)
    if not isinstance(value, ast.Dict):
        raise TypeError(name)
    return {ast.literal_eval(key) for key in value.keys if key is not None}


def _ts_const(name: str) -> str:
    """Return the source text of ``export const NAME = ...;`` in ``constants.ts``."""
    match = re.search(rf"export const {name} = (.+?)(?: as const)?;", CONSTANTS_TS.read_text())
    if match is None:
        raise LookupError(name)
    return match.group(1)


def _ts_int(name: str) -> int:
    """Return a TypeScript constant written as a number or a product of numbers."""
    text = _ts_const(name)
    if not NUMBER_PRODUCT.match(text):
        raise ValueError(f"{name} = {text} is not a number or a product of numbers")
    product = 1
    for factor in text.split("*"):
        product *= int(factor.strip().replace("_", ""))
    return product


def _ts_strings(name: str) -> set[str]:
    """Return the string items of a TypeScript array constant."""
    return set(re.findall(r'"([^"]+)"', _ts_const(name)))


def _ts_ints(name: str) -> set[int]:
    """Return the integer items of a TypeScript array constant."""
    return {int(item) for item in re.findall(r"\d+", _ts_const(name))}


def _proxy_megabytes(path: Path, pattern: str) -> int:
    """Return the body cap a proxy config sets, in megabytes."""
    match = re.search(pattern, path.read_text())
    if match is None:
        raise LookupError(f"{pattern} in {path}")
    return int(match.group(1))


def test_frontend_upload_limit_is_the_backend_limit() -> None:
    """The drop zone refuses exactly what the backend would refuse."""
    backend = _python_int(LECTURES_ROUTER, "MAX_UPLOAD_MEGABYTES") * BYTES_PER_MEGABYTE
    assert _ts_int("MAX_UPLOAD_BYTES") == backend


def test_both_proxies_let_every_allowed_upload_through() -> None:
    """The nginx and Caddy proxies cap bodies above the backend limit, within the envelope."""
    backend = _python_int(LECTURES_ROUTER, "MAX_UPLOAD_MEGABYTES")
    caps = {
        "nginx": _proxy_megabytes(NGINX, r"client_max_body_size\s+(\d+)m;"),
        "caddy": _proxy_megabytes(CADDYFILE, r"max_size\s+(\d+)MB"),
    }
    for proxy, cap in caps.items():
        assert backend < cap <= backend + ENVELOPE_MAX_MEGABYTES, proxy


def test_frontend_file_types_are_the_backend_parsers() -> None:
    """The pickers offer exactly the extensions the import and material endpoints parse."""
    assert _ts_strings("TRANSCRIPT_EXTENSIONS") == _python_dict_keys(IMPORTERS, "PARSERS")
    assert _ts_strings("MATERIAL_EXTENSIONS") == _python_dict_keys(MATERIALS, "EXTRACTORS")


def test_frontend_list_and_practice_sizes_fit_the_backend_bounds() -> None:
    """A page size or practice count above the backend maximum would be a 422 on every use."""
    assert 1 <= _ts_int("LIST_PAGE_SIZE") <= _python_int(DEPS, "PAGE_SIZE_MAX")
    practice_max = _python_int(QUESTIONS_ROUTER, "PRACTICE_COUNT_MAX")
    assert all(1 <= count <= practice_max for count in _ts_ints("PRACTICE_COUNTS"))
