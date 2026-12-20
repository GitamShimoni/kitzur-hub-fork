"""GET and PUT /ai/mode: the backend proxies the AI service mode, faked by MockTransport."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from kitzur_contracts.ai_mode import AIMode, AIModeStatus
from kitzur_contracts.ai_routes import MODE_SWITCH

from app import messages
from app.ai_errors import AIServiceRejected
from tests.fake_ai import Handler, fake, refused, use_ai

LIVE = AIModeStatus(
    mode=AIMode.LIVE,
    can_go_live=True,
    active_model="openrouter:meta/muse-ember-1.1",
    live_model="openrouter:meta/muse-ember-1.1",
)
OFFLINE = AIModeStatus(mode=AIMode.OFFLINE, can_go_live=False, active_model="test")


def answer(status: AIModeStatus) -> Handler:
    """Return a fake AI service that answers every mode call with ``status``."""
    return lambda _request: httpx.Response(200, json=status.model_dump(mode="json"))


def test_get_mode_proxies_the_status(client: TestClient) -> None:
    """GET /ai/mode returns the AI service's status unchanged."""
    use_ai(client, answer(OFFLINE))
    response = client.get("/ai/mode")
    assert response.status_code == 200
    assert AIModeStatus.model_validate(response.json()) == OFFLINE


def test_put_mode_sends_the_mode(client: TestClient) -> None:
    """PUT /ai/mode forwards the requested mode with PUT and returns the new status."""
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """Record the request and answer live."""
        sent.append(request)
        return answer(LIVE)(request)

    use_ai(client, handler)
    response = client.put("/ai/mode", json={"mode": "live"})
    assert response.status_code == 200
    assert AIModeStatus.model_validate(response.json()) == LIVE
    assert [(r.method, r.url.path) for r in sent] == [("PUT", MODE_SWITCH.path)]
    assert json.loads(sent[0].content) == {"mode": "live"}


def test_live_without_key_is_400(client: TestClient) -> None:
    """The AI service's 400 (no OpenRouter key) becomes a 400 with the backend message."""
    use_ai(client, lambda _request: httpx.Response(400, json={"detail": "no key"}))
    response = client.put("/ai/mode", json={"mode": "live"})
    assert response.status_code == 400
    assert response.json() == {"detail": messages.AI_LIVE_MODE_UNAVAILABLE}


def test_client_raises_rejected_on_400() -> None:
    """The client maps a 400 to its own typed error, not a generic bad reply."""
    with pytest.raises(AIServiceRejected):
        fake(lambda _request: httpx.Response(400)).set_mode(AIMode.LIVE)


def test_bad_reply_is_502(client: TestClient) -> None:
    """A reply outside the contract is a 502."""
    use_ai(client, lambda _request: httpx.Response(200, json={"mode": "turbo"}))
    assert client.get("/ai/mode").status_code == 502


def test_stopped_ai_service_is_503(client: TestClient) -> None:
    """A stopped AI service is a 503 for both calls."""
    use_ai(client, refused)
    assert client.get("/ai/mode").status_code == 503
    assert client.put("/ai/mode", json={"mode": "offline"}).status_code == 503


def test_bad_body_is_422(client: TestClient) -> None:
    """An unknown mode or extra field never reaches the AI service."""
    use_ai(client, refused)
    assert client.put("/ai/mode", json={"mode": "turbo"}).status_code == 422
    assert client.put("/ai/mode", json={"mode": "live", "x": 1}).status_code == 422
