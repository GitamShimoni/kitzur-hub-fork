"""Course chunks are embedded once per run, through the course's gzipped recording."""

import json
from pathlib import Path

import httpx
from kitzur_contracts.ai_routes import EMBEDDINGS, GENERAL_ANSWER, HEALTH, RERANK
from kitzur_contracts.search import EmbedRequest

from evals.ask_eval import run_ask
from evals.datasets import load_courses
from evals.harness import open_env
from evals.recording_files import EMBEDDINGS_FOLDER, RecordingKey, embeddings_key, read_recording
from evals.replay import ReplayTransport
from evals.transport import CaseTransport, RecordingTransport
from evals.types import SuiteName

COURSE = "algorithms-1"
LIVE_URL = "http://ai.test"
NDJSON = "application/x-ndjson"
VECTOR = [0.6, 0.8]
STARTED = {"type": "started", "model": "test"}
REFUSAL = {
    "type": "result",
    "supported": False,
    "answer": None,
    "citations": [],
    "general_answer": "הנושא לא נלמד בהרצאות של הקורס.",
}
GENERAL = {"type": "result", "answer": "ההרצאות לא עוסקות בזה."}


def _stream(*events: dict) -> httpx.Response:
    """Return an NDJSON answer stream."""
    body = "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events)
    return httpx.Response(200, headers={"content-type": NDJSON}, content=body.encode())


def _service(request: httpx.Request) -> httpx.Response:
    """A fake AI service with embeddings on: one vector per text, no reranker, refusals."""
    path = request.url.path
    if path == HEALTH.path:
        return httpx.Response(200, json={"status": "ok"})
    if path == EMBEDDINGS.path:
        texts = EmbedRequest.model_validate_json(request.content).texts
        return httpx.Response(
            200, json={"enabled": True, "model": "m", "vectors": [VECTOR] * len(texts)}
        )
    if path == RERANK.path:
        return httpx.Response(200, json={"enabled": False, "model": "m", "scores": []})
    if path == GENERAL_ANSWER.path:
        return _stream(STARTED, GENERAL)
    return _stream(STARTED, REFUSAL)


def _texts_embedded(transport: CaseTransport) -> list[int]:
    """Return how many texts each embeddings call of a transport sent."""
    return [
        len(EmbedRequest.model_validate_json(request.content).texts)
        for request in transport.sent
        if request.url.path == EMBEDDINGS.path
    ]


def test_course_chunks_are_embedded_once_and_replay_from_gzip(tmp_path: Path) -> None:
    """Live: one course recording embeds the chunks, and every case sends only its question."""
    [course] = load_courses(COURSE)
    opened: dict[RecordingKey, CaseTransport] = {}

    def record(key: RecordingKey) -> CaseTransport:
        """Record against the fake service, keeping each transport for inspection."""
        opened[key] = RecordingTransport(key, "m", tmp_path, httpx.MockTransport(_service))
        return opened[key]

    with open_env(record, LIVE_URL) as env:
        live = run_ask(env, course)

    assert all(result.error is None for result in live)
    chunks = _texts_embedded(opened.pop(embeddings_key(COURSE)))
    assert sum(chunks) > len(chunks)
    cases = [key for key in opened if key.folder == SuiteName.ASK]
    assert len(cases) == len(live) and len(opened) == len(live)
    for key in cases:
        assert _texts_embedded(opened[key]) == [1]

    stored = read_recording(embeddings_key(COURSE), tmp_path)
    assert stored.folder == EMBEDDINGS_FOLDER and len(stored.calls) == len(chunks)
    with open_env(lambda key: ReplayTransport.load(key, tmp_path), LIVE_URL) as env:
        replayed = run_ask(env, course)
    assert [r.scores for r in replayed] == [r.scores for r in live]
    assert all(result.error is None for result in replayed)
