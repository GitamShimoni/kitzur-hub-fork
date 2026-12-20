"""Deleting a lecture ends its jobs, so nothing late lands on a lecture that reuses its id."""

import threading
from collections.abc import Callable
from functools import partial
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import LECTURE_CARDS, LECTURE_OVERVIEW
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.models.lecture import Lecture
from app.models.lecture_analysis import LectureSummary, RadarHit
from app.models.question import Question
from app.models.task import Task
from app.pipelines import outage, registry
from tests.fake_ai import use_ai
from tests.lecture_analysis_helpers import (
    CARDS,
    HITS,
    QUIET,
    SECTIONS,
    TRANSCRIPT,
    LectureAI,
    add_transcript,
    cards,
    happy_ai,
    overview,
    radar,
    summary,
    wait_for_threads,
)
from tests.queue_helpers import job_events
from tests.test_search import engine_of

DOWN = b'{"type": "error", "detail": "down"}\n'
GONE = "Lecture {} no longer exists"
PRACTICE = {"answer_types": ["choice"], "count": 2}


class SwapDuringCall:
    """A fake AI that runs ``swap`` once, just before it answers the call to ``path``."""

    def __init__(self, ai: LectureAI, path: str, swap: Callable[[], None]) -> None:
        """Wrap ``ai``."""
        self.ai, self.path, self.swap, self.swapped = ai, path, swap, False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer like the wrapped service."""
        if request.url.path == self.path and not self.swapped:
            self.swapped = True
            self.swap()
        return self.ai(request)


def _run_worker(client: TestClient) -> None:
    """Run one worker cycle that must find a job."""
    assert isinstance(client.app, FastAPI)
    assert client.app.state.services.workers.run_once("test-w1") is True


def _swap_by_api(
    client: TestClient, course_id: int, lecture_id: int, start: Callable[[], httpx.Response]
) -> Callable[[], None]:
    """Return a step that deletes the lecture, stores another with its id and starts a new job."""

    def swap() -> None:
        """Delete, store the right lecture, and ask for it while the old call still runs."""
        assert client.delete(f"/lectures/{lecture_id}").status_code == 204
        assert add_transcript(engine_of(client), course_id, QUIET, "הנכון") == lecture_id
        assert start().status_code == 202

    return swap


def _swap_in_database(engine: Engine, course_id: int, lecture_id: int) -> Callable[[], None]:
    """Return a step that swaps the lecture under a job that stays running."""

    def swap() -> None:
        """Replace the row without touching any job."""
        with Session(engine) as session:
            session.delete(session.get(Lecture, lecture_id))
            session.commit()
        assert add_transcript(engine, course_id, QUIET, "הנכון") == lecture_id

    return swap


def _saved_rows(engine: Engine) -> list[Any]:
    """Return every row an analysis or a practice generation could have saved."""
    with Session(engine) as session:
        tables = (LectureSummary, RadarHit, Question, Task)
        return [row for table in tables for row in session.exec(select(table))]


def test_a_queued_job_ends_with_its_lecture(client: TestClient, course_id: int) -> None:
    """Only the deleted lecture's jobs fail, each with a final event, and none is left to run."""
    engine = engine_of(client)
    kept = add_transcript(engine, course_id, TRANSCRIPT)
    deleted = add_transcript(engine, course_id, QUIET, "אחר")
    use_ai(client, happy_ai())
    keep = client.post(f"/lectures/{kept}/analyze").json()["id"]
    ended = [
        client.post(f"/lectures/{deleted}/analyze").json()["id"],
        client.post(
            f"/courses/{course_id}/practice/generate", json={**PRACTICE, "lecture_id": deleted}
        ).json()["id"],
        client.post(
            f"/courses/{course_id}/ask", json={"question": "מה?", "lecture_id": deleted}
        ).json()["id"],
    ]

    assert client.delete(f"/lectures/{deleted}").status_code == 204

    for job_id in ended:
        job = client.get(f"/jobs/{job_id}").json()
        assert (job["status"], job["error"]) == ("failed", GONE.format(deleted))
        assert job["finished_at"] is not None
        assert [kind for _, kind, _ in job_events(engine, job_id)] == ["queued", "failed"]
    assert client.get(f"/jobs/{keep}").json()["status"] == "queued"


def test_a_late_analysis_is_not_saved_on_the_next_lecture(
    client: TestClient, course_id: int
) -> None:
    """Delete and re-import during a run: the new lecture is empty and can be analyzed at once."""
    engine = engine_of(client)
    wrong = add_transcript(engine, course_id, TRANSCRIPT)
    start = partial(client.post, f"/lectures/{wrong}/analyze")
    swap = _swap_by_api(client, course_id, wrong, start)
    use_ai(client, SwapDuringCall(happy_ai("הלא נכון"), LECTURE_OVERVIEW.path, swap))
    job_id = start().json()["id"]

    _run_worker(client)

    job = client.get(f"/jobs/{job_id}").json()
    assert (job["status"], job["error"]) == ("failed", GONE.format(wrong))
    assert [kind for _, kind, _ in job_events(engine, job_id)].count("failed") == 1
    assert _saved_rows(engine) == []


def test_a_job_waiting_to_repeat_a_call_ends_with_its_lecture(
    client: TestClient, course_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Delete during the wait after an outage: the call is not repeated and nothing is saved."""
    engine = engine_of(client)
    wrong = add_transcript(engine, course_id, TRANSCRIPT)
    start = partial(client.post, f"/lectures/{wrong}/analyze")
    swap = _swap_by_api(client, course_id, wrong, start)
    ai = LectureAI([radar(HITS)], [summary(SECTIONS)], [], overviews=[DOWN, overview()])
    renewals: list[int] = []
    renew = registry.renew

    def renew_then_swap(*args: Any) -> None:
        """Swap the lecture right after the renewal that starts the wait."""
        renew(*args)
        renewals.append(1)
        swap()

    monkeypatch.setattr(outage, "OUTAGE_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(registry, "renew", renew_then_swap)
    use_ai(client, ai)
    job_id = start().json()["id"]
    threads = threading.active_count()

    _run_worker(client)
    wait_for_threads(threads)

    job = client.get(f"/jobs/{job_id}").json()
    assert renewals == [1]
    assert (job["status"], job["error"]) == ("failed", GONE.format(wrong))
    assert [kind for _, kind, _ in job_events(engine, job_id)][-1] == "failed"
    assert _saved_rows(engine) == []
    assert len(ai.bodies(LECTURE_OVERVIEW.path)) == 1


def test_late_practice_cards_are_not_saved_on_the_next_lecture(
    client: TestClient, course_id: int
) -> None:
    """The same swap during practice generation saves no card, and a new run may start."""
    engine = engine_of(client)
    wrong = add_transcript(engine, course_id, TRANSCRIPT)
    body = {**PRACTICE, "lecture_id": wrong}
    start = partial(client.post, f"/courses/{course_id}/practice/generate", json=body)
    swap = _swap_by_api(client, course_id, wrong, start)
    use_ai(client, SwapDuringCall(LectureAI([], [], [cards(CARDS)]), LECTURE_CARDS.path, swap))
    job_id = start().json()["id"]

    _run_worker(client)

    assert client.get(f"/jobs/{job_id}").json()["status"] == "failed"
    assert _saved_rows(engine) == []


@pytest.mark.parametrize("practice", [False, True])
def test_a_save_checks_the_transcript_it_was_made_from(
    client: TestClient, course_id: int, practice: bool
) -> None:
    """A job that still holds its lease saves nothing when another transcript has the id.

    Practice without a named lecture picks the newest one itself, so its input cannot tell the
    delete which lecture it reads: only this check stops it.
    """
    engine = engine_of(client)
    wrong = add_transcript(engine, course_id, TRANSCRIPT)
    swap = _swap_in_database(engine, course_id, wrong)
    path = LECTURE_CARDS.path if practice else LECTURE_OVERVIEW.path
    use_ai(client, SwapDuringCall(happy_ai(), path, swap))
    if practice:
        response = client.post(f"/courses/{course_id}/practice/generate", json=PRACTICE)
    else:
        response = client.post(f"/lectures/{wrong}/analyze")

    _run_worker(client)

    job = client.get(f"/jobs/{response.json()['id']}").json()
    assert (job["status"], job["error"]) == ("failed", GONE.format(wrong))
    assert _saved_rows(engine) == []
