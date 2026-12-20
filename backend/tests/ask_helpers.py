"""Shared data and a fake AI service for the ask-the-lecture tests."""

import json

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import EMBEDDINGS, RERANK

from tests.fake_ai import GOOD, ndjson, use_ai

QUESTION = "מה זה Docker?"


EXCERPT = "Docker מריץ קונטיינרים מבודדים"


ANSWER = "Docker מריץ כל שירות בקונטיינר משלו."


SUPPORTED = ndjson(
    {"type": "started", "model": "test"},
    {"type": "progress", "chars": 120},
    {
        "type": "result",
        "supported": True,
        "answer": ANSWER,
        "citations": [{"segment_ref": "S1", "quote": " Docker מריץ קונטיינרים "}],
        "general_answer": None,
    },
)


class FakeAI:
    """Fake AI service that streams a canned body per endpoint and records calls."""

    def __init__(self, *lecture: bytes, general: bytes = GOOD) -> None:
        """Set the bodies of consecutive ``/answer/lecture`` calls and of ``/answer/general``.

        Args:
            *lecture: One NDJSON body per lecture call, in order.
            general: NDJSON body for every general call.
        """
        self.lecture = list(lecture)
        self.general = general
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Route by path like the real service."""
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == EMBEDDINGS.path:
            return httpx.Response(200, json={"enabled": False, "model": "test", "vectors": []})
        if request.url.path == RERANK.path:
            return httpx.Response(200, json={"enabled": False, "model": "test", "scores": []})
        self.calls.append((request.url.path, json.loads(request.content)))
        if request.url.path == "/answer/general":
            return httpx.Response(200, content=self.general)
        return httpx.Response(200, content=self.lecture.pop(0))

    @property
    def paths(self) -> list[str]:
        """Endpoints called so far, in order."""
        return [path for path, _ in self.calls]


def ask(client: TestClient, course_id: int, ai: FakeAI, **body: object) -> dict:
    """Post a question and run one worker cycle.

    Args:
        client: App test client (started with ``start_workers=False``).
        course_id: Course to ask in.
        ai: Fake AI service.
        **body: Extra request fields.

    Returns:
        The job after the worker cycle.
    """
    use_ai(client, ai)
    response = client.post(f"/courses/{course_id}/ask", json={"question": QUESTION, **body})
    assert response.status_code == 202, response.text
    assert isinstance(client.app, FastAPI)
    assert client.app.state.services.workers.run_once("test-w1") is True
    return client.get(f"/jobs/{response.json()['id']}").json()
