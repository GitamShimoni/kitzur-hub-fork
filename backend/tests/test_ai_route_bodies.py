"""``AIClient`` sends each AI route only its own request model (``kitzur_contracts.ai_routes``)."""

from typing import NoReturn

import httpx
import pytest
from kitzur_contracts.ai_mode import AIMode, AIModeUpdate
from kitzur_contracts.ai_routes import GENERAL_ANSWER, MODE_READ, MODE_SWITCH
from kitzur_contracts.ai_stream import GeneralAnswerRequest

from app.ai_client import EVENTS
from app.ai_errors import AIRouteMismatch
from tests.fake_ai import fake

QUESTION = "מה זה רקורסיה?"


def never(request: httpx.Request) -> NoReturn:
    """Fail the test: a refused body must never reach the AI service."""
    pytest.fail(f"{request.method} {request.url.path} was sent")


class LooserRequest(GeneralAnswerRequest):
    """A subclass: same fields today, but not the model the AI service validates."""


def test_a_body_of_another_model_is_refused_before_any_request() -> None:
    """Sending the mode switch body to the answer route fails in the backend, not in production."""
    client = fake(never)
    with pytest.raises(AIRouteMismatch, match=GeneralAnswerRequest.__name__):
        list(client._stream(GENERAL_ANSWER, AIModeUpdate(mode=AIMode.LIVE), EVENTS))


def test_a_subclass_of_the_request_model_is_refused() -> None:
    """The check is on the exact type, so a look-alike model cannot slip through."""
    client = fake(never)
    with pytest.raises(AIRouteMismatch):
        list(client._stream(GENERAL_ANSWER, LooserRequest(question=QUESTION), EVENTS))


def test_a_body_for_a_route_without_one_is_refused() -> None:
    """``GET /mode`` takes no body, so sending one is a wiring mistake."""
    client = fake(never)
    with pytest.raises(AIRouteMismatch):
        client._call(MODE_READ, AIModeUpdate(mode=AIMode.LIVE), AIModeUpdate)


def test_a_missing_body_for_a_route_that_needs_one_is_refused() -> None:
    """``PUT /mode`` needs its ``AIModeUpdate``."""
    client = fake(never)
    with pytest.raises(AIRouteMismatch, match=AIModeUpdate.__name__):
        client._call(MODE_SWITCH, None, AIModeUpdate)
