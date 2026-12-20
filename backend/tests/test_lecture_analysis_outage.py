"""An AI outage late in an analysis retries the failed call, not the finished ones."""

import threading
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import LECTURE_OVERVIEW, LECTURE_RADAR, LECTURE_SUMMARY
from sqlalchemy import Engine
from sqlmodel import Session, select

from app.ai_client import TIMEOUT
from app.events import FailureReason
from app.job_payloads import AnalyzeLectureInput
from app.models.job import Job, JobKind, JobStatus
from app.models.lecture_analysis import LectureSummary
from app.pipelines import outage
from app.pipelines.lecture_analysis.pipeline import analyze_lecture
from app.pipelines.registry import Context, JobError
from app.queue.enqueue import JobRequest, claim, enqueue
from app.queue.recovery import sweep_expired
from app.queue.settings import QueueSettings
from app.queue.transitions import complete
from tests.conftest import FakeClock
from tests.fake_ai import fake
from tests.lecture_analysis_helpers import (
    HITS,
    SECTIONS,
    TRANSCRIPT,
    LectureAI,
    add_transcript,
    analyze,
    overview,
    radar,
    section,
    summary,
    wait_for_threads,
)
from tests.queue_helpers import job_events
from tests.test_search import engine_of

DOWN = b'{"type": "error", "detail": "down"}\n'
TIMEOUT_SECONDS = 600
# Nine 1900-character segments fill a summary chunk, so twenty make three chunks.
LONG_TEXT_CHARS = 1900
LONG_SEGMENTS = 20
CHUNK_STARTS = (0, 9, 18)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    """Retry at once, so the tests do not sleep."""
    monkeypatch.setattr(outage, "OUTAGE_BACKOFF_SECONDS", 0)


@pytest.fixture(autouse=True)
def no_leftover_calls(course_id: int) -> Iterator[None]:
    """Let the parallel calls of a failed job end before the app's database is closed.

    Depends on `course_id` because its request starts the app's own worker thread, which has to
    be part of the baseline.
    """
    threads = threading.active_count()
    yield
    wait_for_threads(threads)


def _long_lecture(engine: Engine, course_id: int) -> int:
    """Store a lecture without exam or task cues that splits into three summary chunks."""
    text = "תכנות דינמי " + "א" * LONG_TEXT_CHARS
    return add_transcript(engine, course_id, [(TRANSCRIPT[0][0], text)] * LONG_SEGMENTS)


def _chunks() -> dict[int, bytes]:
    """Return one summary stream per chunk of the long lecture."""
    return {first: summary([section(first)]) for first in CHUNK_STARTS}


def _paths(ai: LectureAI) -> Counter[str]:
    """Count the AI calls per endpoint."""
    return Counter(path for path, _ in ai.calls)


def _summaries(engine: Engine) -> int:
    """Count the saved summaries."""
    with Session(engine) as session:
        return len(session.exec(select(LectureSummary)).all())


def test_a_failed_overview_is_retried_without_repeating_the_chunks(
    client: TestClient, course_id: int
) -> None:
    """One outage on the last call costs one more call, and the analysis is saved."""
    engine = engine_of(client)
    lecture_id = _long_lecture(engine, course_id)
    ai = LectureAI([], _chunks(), [], overviews=[DOWN, overview()])

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "done", job["error"]
    assert _paths(ai) == {LECTURE_SUMMARY.path: 3, LECTURE_OVERVIEW.path: 2}
    assert _summaries(engine) == 1
    assert "retry_scheduled" not in [kind for _, kind, _ in job_events(engine, job["id"])]


def test_an_overview_that_stays_down_fails_the_attempt_after_the_retry_budget(
    client: TestClient, course_id: int
) -> None:
    """The retries are bounded: then the attempt ends and the job is scheduled again."""
    engine = engine_of(client)
    lecture_id = _long_lecture(engine, course_id)
    ai = LectureAI([], _chunks(), [], overviews=[DOWN] * 10)

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "queued"
    assert _paths(ai) == {
        LECTURE_SUMMARY.path: 3,
        LECTURE_OVERVIEW.path: 1 + outage.OUTAGE_RETRIES_MAX,
    }
    assert _summaries(engine) == 0


def test_a_total_outage_makes_no_extra_calls(client: TestClient, course_id: int) -> None:
    """With nothing finished there is nothing to protect: each call is made at most once."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, TRANSCRIPT)
    ai = LectureAI([DOWN] * 5, [DOWN] * 5, [])

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "queued"
    assert max(_paths(ai).values()) == 1


def _context(
    client: TestClient, lecture_id: int, course_id: int, clock: FakeClock, ai: LectureAI
) -> Context:
    """Queue and claim an analysis job on a clock the test moves."""
    engine, settings = engine_of(client), QueueSettings()
    body = AnalyzeLectureInput(lecture_id=lecture_id)
    enqueue(engine, JobRequest(JobKind.ANALYZE_LECTURE, body, course_id), settings, clock)
    lease = claim(engine, "w1", settings, clock)
    assert lease is not None
    return Context(engine, lease, lambda: fake(ai), settings, clock, TIMEOUT_SECONDS)


class SlowOverviewAI(LectureAI):
    """Fake AI whose first overview call takes ``seconds`` of the test's clock, then fails."""

    def __init__(self, clock: FakeClock, seconds: float) -> None:
        """Fail the first overview and answer the second."""
        super().__init__([radar(HITS)], [summary(SECTIONS)], [], overviews=[DOWN, overview()])
        self.clock = clock
        self.seconds = seconds

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Move the clock during the first overview call."""
        first = request.url.path == LECTURE_OVERVIEW.path and not self.bodies(LECTURE_OVERVIEW.path)
        response = super().__call__(request)
        if first:
            self.clock.advance(self.seconds)
        return response


def test_no_retry_starts_after_the_time_limit(client: TestClient, course_id: int) -> None:
    """A call that failed past the job's time limit is not paid for again."""
    lecture_id = add_transcript(engine_of(client), course_id, TRANSCRIPT)
    clock = FakeClock()
    ai = SlowOverviewAI(clock, TIMEOUT_SECONDS + 1)
    ctx = _context(client, lecture_id, course_id, clock, ai)

    with pytest.raises(JobError) as failure:
        analyze_lecture(ctx)

    assert failure.value.reason is FailureReason.TIMEOUT
    assert _paths(ai)[LECTURE_OVERVIEW.path] == 1


def test_the_lease_is_renewed_before_a_retry(client: TestClient, course_id: int) -> None:
    """The failed call used up most of the lease, so it is renewed before the retry goes out."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, TRANSCRIPT)
    clock, settings = FakeClock(), QueueSettings()
    ai = SlowOverviewAI(clock, settings.lease_seconds - 1)
    ctx = _context(client, lecture_id, course_id, clock, ai)
    leases = []

    def watched(request: httpx.Request) -> httpx.Response:
        """Read the lease when an overview call arrives."""
        if request.url.path == LECTURE_OVERVIEW.path:
            with Session(engine) as session:
                job = session.get(Job, ctx.lease.job_id)
                assert job is not None and job.lease_until is not None
                leases.append(job.lease_until - clock())
        return ai(request)

    analyze_lecture(replace(ctx, make_ai=lambda: fake(watched)))

    assert _paths(ai)[LECTURE_OVERVIEW.path] == 2 and _paths(ai)[LECTURE_RADAR.path] == 1
    assert leases[-1] == timedelta(seconds=settings.lease_seconds)


def test_a_call_that_hangs_until_its_timeout_keeps_the_job(
    client: TestClient, course_id: int
) -> None:
    """Recovery running as the hung call times out leaves the job and its finished chunks alone."""
    engine = engine_of(client)
    lecture_id = _long_lecture(engine, course_id)
    clock, settings = FakeClock(), QueueSettings()
    ai = LectureAI([], _chunks(), [], overviews=[overview()])
    ctx = _context(client, lecture_id, course_id, clock, ai)
    swept: list[int] = []

    def hanging(request: httpx.Request) -> httpx.Response:
        """Let the first overview call hang for as long as the client allows."""
        if request.url.path == LECTURE_OVERVIEW.path and not swept:
            assert TIMEOUT.connect is not None and TIMEOUT.read is not None
            clock.advance(TIMEOUT.connect + TIMEOUT.read)
            swept.append(sweep_expired(engine, settings, clock, lambda _: True))
            raise httpx.ReadTimeout("hung", request=request)
        return ai(request)

    done = analyze_lecture(replace(ctx, make_ai=lambda: fake(hanging)))
    complete(engine, ctx.lease, done, clock)

    assert swept == [0]
    assert _paths(ai) == {LECTURE_SUMMARY.path: 3, LECTURE_OVERVIEW.path: 1}
    assert _summaries(engine) == 1
    with Session(engine) as session:
        job = session.get(Job, ctx.lease.job_id)
        assert job is not None and job.status == JobStatus.DONE and job.attempt == 1
