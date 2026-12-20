"""Stage 3.10d: the lecture analysis calls that run at the same time, and what that must keep."""

import json
import threading
import time
from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import (
    LECTURE_CARDS,
    LECTURE_OVERVIEW,
    LECTURE_RADAR,
    LECTURE_SUMMARY,
    LECTURE_TASKS,
)
from kitzur_contracts.enums import FailureCode
from kitzur_contracts.lecture_stream import TranscriptSegmentInput
from kitzur_contracts.lecture_summary import SummarySectionDraft
from kitzur_contracts.limits import SUMMARY_SECTIONS_MAX
from sqlmodel import Session, select

from app.events import ChunkSummarized
from app.job_payloads import AnalyzeLectureInput
from app.models.job import JobKind
from app.models.lecture import Segment
from app.models.lecture_analysis import LectureSummary
from app.pipelines.lecture_analysis.summary import SUMMARY_PARALLEL_CALLS, place_sections
from app.pipelines.parallel import run_all
from app.pipelines.registry import Context
from app.queue.enqueue import JobRequest, claim, enqueue
from app.queue.settings import QueueSettings
from tests.conftest import FakeClock
from tests.fake_ai import fake, ndjson
from tests.lecture_analysis_helpers import (
    HITS,
    STARTED,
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

# Two 1900-character segments fill most of one summary chunk's 18,000-character budget.
LONG_TEXT_CHARS = 1900
LONG_SEGMENTS = 20
# Enough long segments for more chunks than run at once.
MANY_SEGMENTS = 50
# How long a fake chunk call holds its slot, so overlapping calls are seen together.
HOLD_SECONDS = 0.05
# How long a fake call waits for another call before giving up.
WAIT_SECONDS = 2.0
# How long the first chunk calls wait for a full wave; the test fails if it never fills.
WAVE_WAIT_SECONDS = 10.0
# Nine long segments fill a chunk, so 120 need more chunks than SUMMARY_CHUNK_MAX (12) allows.
TOO_MANY_SEGMENTS = 120
# How long the first chunk calls hold their slots while the radar call fails beside them.
SLOW_CHUNK_SECONDS = 0.3
EVENTS_PER_THREAD = 10
THREADS = 8
TIMEOUT_SECONDS = 600


def _long_rows(count: int) -> list:
    """Return ``count`` long lecturer segments that split into several summary chunks."""
    return [
        (TRANSCRIPT[0][0], f"קטע {i:02d} על תכנות דינמי " + "א" * LONG_TEXT_CHARS)
        for i in range(count)
    ]


class EchoAI(LectureAI):
    """Fake AI whose chunk call answers one section at the chunk's first segment.

    Attributes:
        running: Chunk calls in flight now.
        most: The most chunk calls ever in flight at once.
        overview_seen: Set when the overview call arrives.
    """

    def __init__(self, before: Callable[[], None] | None = None) -> None:
        """Answer from the queues; ``before`` runs at the start of every chunk call."""
        super().__init__([], [], [])
        self.running = 0
        self.most = 0
        self.before = before
        self.overview_seen = threading.Event()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Answer chunk calls by echo and the rest from the queues."""
        path = request.url.path
        if path == LECTURE_OVERVIEW.path:
            self.overview_seen.set()
        if path != LECTURE_SUMMARY.path:
            return super().__call__(request)
        first = json.loads(request.content)["segments"][0]["segment_index"]
        with self.lock:
            self.running += 1
            self.most = max(self.most, self.running)
            self.calls.append((path, {"first": first}))
        if self.before is not None:
            self.before()
        time.sleep(HOLD_SECONDS)
        with self.lock:
            self.running -= 1
        return httpx.Response(200, content=summary([section(first, f"קטע {first:02d}")]))


def test_run_all_keeps_order() -> None:
    """Results come back in the calls' order, whichever finishes first."""
    slow = [lambda n=n: time.sleep(HOLD_SECONDS * (3 - n)) or n for n in range(3)]
    assert run_all(slow, workers=3) == [0, 1, 2]


def test_run_all_reraises_first_error_and_skips_pending() -> None:
    """The first failure is raised and calls that have not started never run."""
    started: list[int] = []

    def fails() -> int:
        """Fail at once."""
        raise ValueError

    def later(n: int) -> Callable[[], int]:
        """Build a call that records that it ran."""
        return lambda: started.append(n) or n

    with pytest.raises(ValueError):
        run_all([fails, *(later(n) for n in range(5))], workers=1)
    assert started == []


def test_context_event_is_thread_safe(client: TestClient, course_id: int) -> None:
    """Events appended from many threads get distinct, gap-free sequence numbers."""
    engine, clock, settings = engine_of(client), FakeClock(), QueueSettings()
    lecture_id = add_transcript(engine, course_id, TRANSCRIPT)
    request = JobRequest(
        JobKind.ANALYZE_LECTURE, AnalyzeLectureInput(lecture_id=lecture_id), course_id
    )
    enqueue(engine, request, settings, clock)
    lease = claim(engine, "w1", settings, clock)
    assert lease is not None
    ctx = Context(
        engine, lease, lambda: fake(LectureAI([], [], [])), settings, clock, TIMEOUT_SECONDS
    )

    def burst() -> None:
        """Append a run of events."""
        for n in range(1, EVENTS_PER_THREAD + 1):
            ctx.event(ChunkSummarized(index=n, total=EVENTS_PER_THREAD))

    threads = [threading.Thread(target=burst) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    seqs = [seq for seq, kind, _ in job_events(engine, lease.job_id) if kind == "chunk_summarized"]
    assert len(seqs) == THREADS * EVENTS_PER_THREAD == len(set(seqs))


def test_place_sections_clamps_unknown_index() -> None:
    """A section on a segment outside its chunk moves to the chunk's first segment."""
    segments = [
        Segment(start_sec=60.0 * i, end_sec=60.0 * (i + 1), speaker=TRANSCRIPT[0][0], text="t")
        for i in range(6)
    ]
    chunk = [
        TranscriptSegmentInput(segment_index=i, timestamp="00:00", speaker="lecturer", text="t")
        for i in (3, 4)
    ]
    drafts = [SummarySectionDraft.model_validate(section(i)) for i in (4, 0, 99)]

    placed = place_sections(segments, chunk, drafts)

    assert [(s.segment_index, s.start_sec) for s in placed] == [(4, 240.0), (3, 180.0), (3, 180.0)]


def test_chunk_calls_run_at_most_four_at_once(client: TestClient, course_id: int) -> None:
    """A long lecture's chunks overlap, but never more than the parallel limit."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, _long_rows(MANY_SEGMENTS))
    full = threading.Event()

    def wait_for_a_full_wave() -> None:
        """Hold the first calls until the limit is in flight, so the overlap never rests on timing.

        Developer note: with only HOLD_SECONDS of overlap, a loaded machine started the threads
        too far apart and saw 3 at once, failing a correct pipeline.
        """
        with ai.lock:
            in_flight = ai.running
        if in_flight >= SUMMARY_PARALLEL_CALLS:
            full.set()
        full.wait(timeout=WAVE_WAIT_SECONDS)

    ai = EchoAI(wait_for_a_full_wave)

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "done", job["error"]
    assert full.is_set()
    assert ai.most == SUMMARY_PARALLEL_CALLS
    assert ai.bodies(LECTURE_CARDS.path) == []


def test_chunk_failure_fails_job_without_saving(client: TestClient, course_id: int) -> None:
    """One chunk breaking the contract fails the job, and no summary is written."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, _long_rows(LONG_SEGMENTS))
    broken = b'{"type": "error", "detail": "bad", "code": "validation"}\n'
    by_first = {0: summary([section(0)]), 9: broken, 18: summary([section(18)])}
    ai = LectureAI([], by_first, [])
    threads = threading.active_count()

    job = analyze(client, lecture_id, ai)
    wait_for_threads(threads)

    assert job["status"] == "failed"
    assert job_events(engine, job["id"])[-1][1:] == ("failed", {"reason": "ai_bad_output"})
    with Session(engine) as session:
        assert session.exec(select(LectureSummary)).first() is None


def test_a_long_lecture_is_summarized_in_parallel_chunks(
    client: TestClient, course_id: int
) -> None:
    """Chunks stay within the text budget, each is reported, sections keep chunk order."""
    engine = engine_of(client)
    rows = [
        (TRANSCRIPT[0][0], f"קטע {i:02d} על תכנות דינמי " + "א" * LONG_TEXT_CHARS)
        for i in range(LONG_SEGMENTS)
    ]
    lecture_id = add_transcript(engine, course_id, rows)
    by_first = {
        0: summary([section(0, "קטע 00")]),
        9: summary([section(12, "קטע 12")]),
        18: summary([section(19, "קטע 19")]),
    }
    ai = LectureAI(
        [],
        by_first,
        [],
        overviews=[overview("סקירה", [{"term": "DP", "definition": "תכנות דינמי."}])],
    )

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "done", job["error"]
    events = job_events(engine, job["id"])
    chunked = sorted(data["index"] for _, kind, data in events if kind == "chunk_summarized")
    assert chunked == [1, 2, 3]
    bodies = sorted(
        ai.bodies(LECTURE_SUMMARY.path), key=lambda b: b["segments"][0]["segment_index"]
    )
    assert [len(body["segments"]) for body in bodies] == [9, 9, 2]
    [overview_request] = ai.bodies(LECTURE_OVERVIEW.path)
    assert [s["segment_index"] for s in overview_request["sections"]] == [0, 12, 19]
    with Session(engine) as session:
        saved = session.exec(select(LectureSummary)).one()
    assert [s.segment_index for s in saved.sections] == [0, 12, 19]
    assert [term.term for term in saved.glossary] == ["DP"]


def test_each_chunk_keeps_its_share_of_sections_in_time_order(
    client: TestClient, course_id: int
) -> None:
    """Every chunk is asked for its share and held to it, so a long lecture's end is never cut."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, _long_rows(LONG_SEGMENTS))
    last_of_chunk = {0: 8, 9: 17, 18: 19}
    # Each chunk answers far more sections than its share, out of time order.
    by_first = {
        first: summary(
            [section(last - i % 2, f"נושא {first}-{i}") for i in range(SUMMARY_SECTIONS_MAX)]
        )
        for first, last in last_of_chunk.items()
    }
    ai = LectureAI(
        [],
        by_first,
        [],
        overviews=[overview("סקירה", [])],
    )

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "done", job["error"]
    share = SUMMARY_SECTIONS_MAX // len(last_of_chunk)
    assert {body["max_sections"] for body in ai.bodies(LECTURE_SUMMARY.path)} == {share}
    with Session(engine) as session:
        saved = session.exec(select(LectureSummary)).one()
    starts = [s.start_sec for s in saved.sections]
    assert len(starts) == SUMMARY_SECTIONS_MAX
    assert starts == sorted(starts)
    assert saved.sections[-1].segment_index == last_of_chunk[18]


def test_a_too_long_lecture_fails_before_any_ai_call(client: TestClient, course_id: int) -> None:
    """The chunk count is checked before the radar and tasks calls start, so nothing is paid."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, [*TRANSCRIPT, *_long_rows(TOO_MANY_SEGMENTS)])
    ai = LectureAI([radar(HITS)], [], [])

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "failed"
    assert ai.calls == []


def test_a_radar_failure_skips_the_chunks_not_yet_started(
    client: TestClient, course_id: int
) -> None:
    """A radar call that fails stops the summary chunks still waiting for a slot."""
    engine = engine_of(client)
    lecture_id = add_transcript(engine, course_id, [*TRANSCRIPT, *_long_rows(MANY_SEGMENTS)])
    ai = EchoAI(before=lambda: time.sleep(SLOW_CHUNK_SECONDS))
    failed = {"type": "error", "detail": "bad", "code": FailureCode.VALIDATION}
    ai.queues[LECTURE_RADAR.path] = [ndjson(STARTED, failed)]
    threads = threading.active_count()

    job = analyze(client, lecture_id, ai)
    wait_for_threads(threads)

    assert job["status"] == "failed"
    assert job_events(engine, job["id"])[-1][1:] == ("failed", {"reason": "ai_bad_output"})
    # Six chunks; only those already in a slot when the radar failed may have started.
    assert len(ai.bodies(LECTURE_SUMMARY.path)) <= SUMMARY_PARALLEL_CALLS


class LateTasksAI(EchoAI):
    """Fake AI whose tasks call fails once the overview call is in, while the overview hangs."""

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Fail tasks after the overview call arrives; hold the overview until the test ends."""
        path = request.url.path
        if path == LECTURE_TASKS.path:
            self.overview_seen.wait(WAIT_SECONDS)
            failed = {"type": "error", "detail": "bad", "code": FailureCode.VALIDATION}
            return httpx.Response(200, content=ndjson(STARTED, failed))
        if path == LECTURE_OVERVIEW.path:
            self.overview_seen.set()
            time.sleep(WAIT_SECONDS)
        return super().__call__(request)


def test_a_late_tasks_failure_fails_the_job_without_waiting_for_the_overview(
    client: TestClient, course_id: int
) -> None:
    """Tasks failing while the overview runs fails the job at once.

    The calls still running stop before they record another event.
    """
    engine = engine_of(client)
    homework = (TRANSCRIPT[0][0], "תרגיל בית 3 להגשה עד יום ראשון בערב")
    lecture_id = add_transcript(engine, course_id, [*TRANSCRIPT, homework])
    ai = LateTasksAI()
    ai.queues[LECTURE_RADAR.path] = [radar(HITS)]
    threads = threading.active_count()

    started = time.monotonic()
    job = analyze(client, lecture_id, ai)
    elapsed = time.monotonic() - started
    wait_for_threads(threads)

    assert job["status"] == "failed"
    assert elapsed < WAIT_SECONDS
    assert job_events(engine, job["id"])[-1][1:] == ("failed", {"reason": "ai_bad_output"})
