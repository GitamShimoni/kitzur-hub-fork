"""The service registers exactly the endpoints in ``kitzur_contracts.ai_routes``, as listed there.

The backend client calls the same route objects, so a path, method or body model changed here
without the contract fails this test instead of a deployed backend call.
"""

import pytest
from kitzur_contracts.ai_routes import AI_ROUTES, AIRoute

from app.main import app

SCHEMA_REF_PREFIX = "#/components/schemas/"
JSON = "application/json"


def _operations() -> dict[tuple[str, str], str | None]:
    """Map each registered ``(METHOD, path)`` to its JSON body schema name, or None.

    Returns:
        Every operation in the service's OpenAPI document.
    """
    found: dict[tuple[str, str], str | None] = {}
    for path, operations in app.openapi()["paths"].items():
        for method, operation in operations.items():
            body = operation.get("requestBody", {}).get("content", {}).get(JSON, {})
            ref = body.get("schema", {}).get("$ref")
            found[(method.upper(), path)] = ref.removeprefix(SCHEMA_REF_PREFIX) if ref else None
    return found


@pytest.mark.parametrize("route", AI_ROUTES, ids=lambda route: f"{route.method} {route.path}")
def test_each_contract_route_is_served_with_its_request_model(route: AIRoute) -> None:
    """Every contract route answers on its method and path and takes its request model."""
    operations = _operations()
    assert (route.method, route.path) in operations
    expected = route.request.__name__ if route.request else None
    assert operations[(route.method, route.path)] == expected


def test_the_service_serves_no_endpoint_outside_the_contract() -> None:
    """A new endpoint is added to the contract first, so the backend can call it by name."""
    listed = {(route.method, route.path) for route in AI_ROUTES}
    assert set(_operations()) - listed == set()
