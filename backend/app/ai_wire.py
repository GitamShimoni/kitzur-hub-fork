"""How a backend call to the AI service goes on the wire: its JSON body and its error mapping.

Developer note: kept apart from ``app/ai_client.py`` so the client stays one job per file under
the length limit; both helpers are used by ``AIClient._call`` and ``AIClient._stream``.
"""

from collections.abc import Iterator
from contextlib import contextmanager

import httpx
from fastapi import status
from kitzur_contracts.ai_routes import AIRoute
from pydantic import BaseModel, ValidationError

from app import messages
from app.ai_errors import (
    AIRouteMismatch,
    AIServiceBadOutput,
    AIServiceRejected,
    AIServiceUnavailable,
)
from app.models.common import JsonObject


def route_payload(route: AIRoute, body: BaseModel | None) -> JsonObject | None:
    """Dump ``body`` as JSON for ``route``, refusing a body of another model.

    Developer note: the AI service validates the same models, so a body of the wrong model would
    only fail there, as a 422 that reads like bad model output. Checking the exact type here
    makes every backend test that reaches a call also check that the call pairs its route with
    the route's own request model.

    Raises:
        AIRouteMismatch: ``body`` is not an instance of exactly ``route.request``.
    """
    if route.request is None:
        if body is None:
            return None
    elif body is not None and type(body) is route.request:
        return body.model_dump(mode="json")
    expected = route.request.__name__ if route.request else None
    raise AIRouteMismatch(
        messages.AI_ROUTE_BODY_MISMATCH.format(
            route=route.method, path=route.path, expected=expected, sent=type(body).__name__
        )
    )


@contextmanager
def mapped_errors() -> Iterator[None]:
    """Turn transport, status and contract failures into the two AI service errors.

    Developer note: ``HTTPStatusError`` is a subclass of ``HTTPError``, so it must be
    caught first; otherwise every 4xx would turn into a 503 instead of a 502.
    """
    try:
        yield
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        text = messages.AI_RETURNED_STATUS.format(code=code)
        if httpx.codes.is_server_error(code):
            raise AIServiceUnavailable(text) from exc
        if code == status.HTTP_400_BAD_REQUEST:
            raise AIServiceRejected(text) from exc
        raise AIServiceBadOutput(text) from exc
    except httpx.HTTPError as exc:
        raise AIServiceUnavailable(messages.AI_UNREACHABLE.format(error=exc)) from exc
    except ValidationError as exc:
        raise AIServiceBadOutput(messages.AI_EVENT_BROKE_CONTRACT) from exc
