"""A four-question template, matching drafts and a fake AI service for the mock exam tests.

q1 (knapsack, solver parts) and q2 (shares q1's table) test shared stimuli; q2 and q3 have
choice and final parts no solver checks, so they are solved a second time; q4 is a rubric part.
"""

import json
from copy import deepcopy
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import EMBEDDINGS, RERANK

from tests.exam_bundles import KNAPSACK
from tests.fake_ai import ndjson, use_ai
from tests.test_search import add_lecture, engine_of

LECTURE_TEXT = "Today knapsack dynamic programming greedy graphs traversal and huffman codes"
QUOTE = "knapsack dynamic programming"
PAST_EXAM = (
    "Question 1. A thief carries a bag with capacity five and four items to choose from."
    " Fill the dynamic programming table and find the best value."
)
COPIED_PROMPT = "A thief carries a bag with capacity five and four items to choose from"
TEMPLATE_CAP = 35.0
TEMPLATE_TOTAL = 40.0


def _leaf(part_id: str, points: float, answer_type: str, **extra: Any) -> dict[str, Any]:
    """Build a template leaf part."""
    return {
        "id": part_id,
        "label": part_id,
        "points": points,
        "pattern": f"pattern {part_id}",
        "answer_type": answer_type,
        **extra,
    }


NUMBER = {"answer_type": "final", "final_format": "number"}
SPEC: dict[str, Any] = {
    "duration_minutes": 90,
    "cap_points": TEMPLATE_CAP,
    "rules": ["Closed material"],
    "questions": [
        {
            "id": "q1",
            "topic": "knapsack dynamic programming",
            "parts": [
                {
                    "id": "q1a",
                    "label": "a",
                    "points": 10,
                    "pattern": "fill the table",
                    "sub_parts": [
                        _leaf(
                            "q1a1",
                            6,
                            "final",
                            final_format="number",
                            solver_kind="knapsack_01_value",
                        ),
                        _leaf(
                            "q1a2",
                            4,
                            "final",
                            final_format="sequence",
                            solver_kind="knapsack_01_items",
                        ),
                    ],
                },
                _leaf("q1b", 5, "rubric"),
            ],
        },
        {
            "id": "q2",
            "topic": "knapsack greedy",
            "shares_stimulus_with": "q1",
            "parts": [_leaf("q2a", 5, "choice"), _leaf("q2b", 5, "rubric")],
        },
        {
            "id": "q3",
            "topic": "graphs traversal",
            "choose_k": 1,
            "parts": [_leaf("q3a", 5, "final", final_format="number"), _leaf("q3b", 5, "choice")],
        },
        {"id": "q4", "topic": "huffman codes", "parts": [_leaf("q4a", 10, "rubric")]},
    ],
}

RUBRIC_ITEMS = 3


def grounding(lecture_id: int, quote: str = QUOTE) -> dict[str, Any]:
    """Point a part at the lecture's only segment."""
    return {"lecture_id": lecture_id, "segment_index": 0, "quote": quote}


def _rubric(part_id: str, points: float, lecture_id: int) -> dict[str, Any]:
    """Build a drafted rubric part of three items that add up to ``points``."""
    shares = [points - (RUBRIC_ITEMS - 1), *[1] * (RUBRIC_ITEMS - 1)]
    items = [{"id": f"r{n}", "text": f"step {n}", "points": p} for n, p in enumerate(shares, 1)]
    return {
        "id": part_id,
        "label": part_id,
        "points": points,
        "answer_type": "rubric",
        "model_solution": "Because",
        "rubric": items,
        "grounding": grounding(lecture_id),
    }


def _choice(part_id: str, correct: int = 1) -> dict[str, Any]:
    """Build a drafted choice part worth 5 points."""
    return {
        "id": part_id,
        "label": part_id,
        "points": 5,
        "answer_type": "choice",
        "options": ["one", "two", "three"],
        "correct_index": correct,
    }


def drafts(lecture_id: int) -> dict[str, dict[str, Any]]:
    """Return a valid draft for every template question."""
    value = {"format": "number", "value": 7}
    return {
        "q1": {
            "prompt": "Pack the bag for the trip",
            "topic": "knapsack",
            "solver_bundles": {"s1": KNAPSACK},
            "part_solvers": {"q1a1": "s1", "q1a2": "s1"},
            "parts": [
                {
                    "id": "q1a",
                    "label": "a",
                    "points": 10,
                    "stimulus_refs": ["s1"],
                    "sub_parts": [
                        {"id": "q1a1", "label": "1", "points": 6, **NUMBER, "final_key": value},
                        {
                            "id": "q1a2",
                            "label": "2",
                            "points": 4,
                            "answer_type": "final",
                            "final_format": "sequence",
                            "final_key": {"format": "sequence", "items": ["B", "A"]},
                            "grounding": grounding(lecture_id),
                        },
                    ],
                },
                _rubric("q1b", 5, lecture_id),
            ],
        },
        "q2": {
            "prompt": "Greedy by ratio on the same bag",
            "topic": "knapsack greedy",
            "parts": [{**_choice("q2a"), "stimulus_refs": ["s1"]}, _rubric("q2b", 5, lecture_id)],
        },
        "q3": {
            "prompt": "Walk the graph",
            "topic": "graphs",
            "choose_k": 1,
            "parts": [
                {
                    "id": "q3a",
                    "label": "a",
                    "points": 5,
                    **NUMBER,
                    "final_key": {"format": "number", "value": 3},
                    "grounding": grounding(lecture_id),
                },
                _choice("q3b", correct=2),
            ],
        },
        "q4": {
            "prompt": "Build a prefix code",
            "topic": "huffman",
            "parts": [_rubric("q4a", 10, lecture_id)],
        },
    }


# The independent solver's answers that agree with ``drafts``.
SOLVED = {
    "q2": [{"part_id": "q2a", "answer_type": "choice", "chosen_index": 1}],
    "q3": [
        {"part_id": "q3a", "answer_type": "final", "final_key": {"format": "number", "value": 3}},
        {"part_id": "q3b", "answer_type": "choice", "chosen_index": 2},
    ],
}
STARTED = {"type": "started", "model": "test"}
# Fields that hold a key; none may reach a student before the attempt is submitted.
KEY_FIELDS = frozenset({"correct_index", "final_key", "model_solution", "rubric", "explanation"})


def field_names(value: object) -> set[str]:
    """Return every object key anywhere in a JSON value."""
    if isinstance(value, dict):
        return set(value).union(*(field_names(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(*(field_names(v) for v in value))
    return set()


def generated(draft: dict[str, Any]) -> bytes:
    """Stream one generated draft."""
    return ndjson(STARTED, {"type": "progress", "chars": 40}, {"type": "result", "draft": draft})


def solved(answers: list[dict[str, Any]]) -> bytes:
    """Stream one independent solution."""
    return ndjson(STARTED, {"type": "result", "solution": {"answers": answers}})


class ExamAI:
    """Fake AI service: one queued stream per generate and solve call, every call recorded."""

    def __init__(self, generate: list[bytes], solve: list[bytes]) -> None:
        """Queue the streams of consecutive calls.

        Args:
            generate: One body per ``/exams/generate-question`` call, in order.
            solve: One body per ``/exams/solve-parts`` call, in order.
        """
        self.queues = {"/exams/generate-question": generate, "/exams/solve-parts": solve}
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Route by path like the real service."""
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == EMBEDDINGS.path:
            return httpx.Response(200, json={"enabled": False, "model": "test", "vectors": []})
        if request.url.path == RERANK.path:
            return httpx.Response(200, json={"enabled": False, "model": "test", "scores": []})
        self.calls.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, content=self.queues[request.url.path].pop(0))

    def bodies(self, path: str) -> list[dict[str, Any]]:
        """Return the request bodies sent to one endpoint, in order."""
        return [body for called, body in self.calls if called == path]


def happy_ai(lecture_id: int, overrides: dict[str, list[dict[str, Any]]] | None = None) -> ExamAI:
    """Return a fake AI that writes every question at the first try.

    Args:
        lecture_id: The lecture drafts are grounded in.
        overrides: Drafts to send first for a question, before its valid draft.

    Returns:
        The fake service.
    """
    valid = drafts(lecture_id)
    generate: list[bytes] = []
    for question_id, draft in valid.items():
        generate += [generated(d) for d in (overrides or {}).get(question_id, [])]
        generate.append(generated(draft))
    return ExamAI(generate, [solved(SOLVED["q2"]), solved(SOLVED["q3"])])


def setup_course(client: TestClient, course_id: int, *, confirm: bool = True) -> int:
    """Give a course a lecture, a past exam and a template; return the lecture id."""
    lecture_id = add_lecture(engine_of(client), course_id, [LECTURE_TEXT], title="Lecture 1")
    files = {"file": ("exam.txt", PAST_EXAM.encode())}
    upload = client.post(f"/courses/{course_id}/materials", files=files, data={"kind": "past_exam"})
    assert upload.status_code == 201, upload.text
    body = {"spec": deepcopy(SPEC), "confirm": confirm}
    assert client.put(f"/courses/{course_id}/exam-template", json=body).status_code == 200
    return lecture_id


def generate(client: TestClient, course_id: int, ai: ExamAI) -> dict[str, Any]:
    """Post a generation, run one worker cycle and return the job."""
    use_ai(client, ai)
    response = client.post(f"/courses/{course_id}/mock-exams/generate")
    assert response.status_code == 202, response.text
    assert isinstance(client.app, FastAPI)
    assert client.app.state.services.workers.run_once("test-w1") is True
    return client.get(f"/jobs/{response.json()['id']}").json()
