"""The AI route table: every route is listed once, with one method and path each."""

from kitzur_contracts import ai_routes
from kitzur_contracts.ai_routes import AI_ROUTES, AIRoute


def test_every_route_defined_in_the_module_is_listed() -> None:
    """A route constant missing from ``AI_ROUTES`` would escape the service's coverage test."""
    defined = {value for value in vars(ai_routes).values() if isinstance(value, AIRoute)}
    assert defined == set(AI_ROUTES)


def test_no_two_routes_share_a_method_and_path() -> None:
    """Each method and path pair is one endpoint, so it has one request model."""
    pairs = [(route.method, route.path) for route in AI_ROUTES]
    assert len(pairs) == len(set(pairs))
