"""A fake AI service for backend tests: httpx.MockTransport handlers and canned streams."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import EMBEDDINGS, RERANK

from app.ai_client import AIClient, get_ai_factory

Handler = Callable[[httpx.Request], httpx.Response]


def ndjson(*events: dict) -> bytes:
    """Encode events the way the AI service streams them.

    Args:
        events: Event objects.

    Returns:
        One JSON object per line.
    """
    return "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events).encode()


def fake(handler: Handler) -> AIClient:
    """Return a client whose AI service is ``handler``.

    Args:
        handler: Receives each request and returns the response.

    Returns:
        A client that never touches the network.
    """
    return AIClient(transport=httpx.MockTransport(handler))


def streaming(stream: bytes) -> AIClient:
    """Return a client whose AI service answers every request with ``stream``.

    Args:
        stream: NDJSON body to return.

    Returns:
        A client that never touches the network.
    """
    return fake(lambda _req: httpx.Response(200, content=stream))


def refused(request: httpx.Request) -> httpx.Response:
    """Behave like a stopped AI service."""
    raise httpx.ConnectError("connection refused", request=request)


def silent(request: httpx.Request) -> httpx.Response:
    """Behave like an AI service that accepts the connection but never answers."""
    raise httpx.ReadTimeout("no answer", request=request)


def use_ai(client: TestClient, handler: Handler) -> None:
    """Make every AI client the app opens talk to ``handler``.

    Args:
        client: App test client.
        handler: Fake AI service.
    """
    app = client.app
    assert isinstance(app, FastAPI)
    app.dependency_overrides[get_ai_factory] = lambda: lambda: fake(handler)


FAILED_RUN = ndjson({"type": "started", "model": "m"}, {"type": "error", "detail": "x"})
GOOD = ndjson(
    {"type": "started", "model": "test"},
    {"type": "progress", "chars": 4},
    {"type": "progress", "chars": 9},
    {"type": "result", "answer": "תשובה כללית"},
)


@dataclass
class SearchAI:
    """Configurable fake AI service for ``/embeddings`` and ``/rerank`` tests."""

    embed: Callable[[list[str]], list[list[float]]] | None = None
    embed_model: str = "baai/bge-m3"
    embed_error: Callable[[httpx.Request], httpx.Response] | None = None
    rerank: Callable[[str, list[str]], list[float]] | None = None
    rerank_model: str = "typesafe/jev-1.14"
    rerank_error: Callable[[httpx.Request], httpx.Response] | None = None
    embed_calls: list[list[str]] = field(default_factory=list)
    rerank_calls: list[tuple[str, list[str]]] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Handle ``/embeddings`` and ``/rerank`` requests."""
        body = json.loads(request.content)
        if request.url.path == EMBEDDINGS.path:
            texts: list[str] = body["texts"]
            self.embed_calls.append(texts)
            if self.embed_error is not None:
                return self.embed_error(request)
            if self.embed is None:
                return httpx.Response(200, json={"enabled": False, "model": "test", "vectors": []})
            return httpx.Response(
                200,
                json={"enabled": True, "model": self.embed_model, "vectors": self.embed(texts)},
            )
        if request.url.path == RERANK.path:
            query: str = body["query"]
            docs: list[str] = body["documents"]
            self.rerank_calls.append((query, docs))
            if self.rerank_error is not None:
                return self.rerank_error(request)
            if self.rerank is None:
                return httpx.Response(
                    200, json={"enabled": False, "model": self.rerank_model, "scores": []}
                )
            return httpx.Response(
                200,
                json={
                    "enabled": True,
                    "model": self.rerank_model,
                    "scores": self.rerank(query, docs),
                },
            )
        raise AssertionError(f"unexpected path: {request.url.path}")
