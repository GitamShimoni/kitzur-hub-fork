"""A mock exam cut short by an outage or the time limit keeps its verified questions."""

from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import EXAM_GENERATE
from kitzur_contracts.mock_exams import ExamWarningCode
from sqlmodel import Session, col, select

from app import messages
from app.events import FailureReason
from app.job_payloads import GenerateMockExamInput
from app.models.job import JobKind
from app.models.mock_exam import MockExam, MockExamQuestion
from app.pipelines.mock_exam.pipeline import generate_mock_exam
from app.pipelines.registry import Context, JobError
from app.queue.enqueue import JobRequest, claim, enqueue
from app.queue.settings import QueueSettings
from app.queue.transitions import complete
from tests.conftest import FakeClock
from tests.fake_ai import fake
from tests.mock_exam_helpers import (
    SOLVED,
    ExamAI,
    drafts,
    generate,
    generated,
    happy_ai,
    setup_course,
    solved,
)
from tests.queue_helpers import job_events
from tests.test_search import engine_of

TIMEOUT_SECONDS = 300


class CutShortAI(ExamAI):
    """Fake AI service that runs ``at_call`` instead of answering generation call ``number``."""

    def __init__(
        self, ai: ExamAI, number: int, at_call: Callable[[], httpx.Response | None]
    ) -> None:
        """Take over the queues of ``ai``; a None from ``at_call`` lets the call be answered."""
        super().__init__(ai.queues[EXAM_GENERATE.path], ai.queues["/exams/solve-parts"])
        self.number = number
        self.at_call = at_call

    def __call__(self, request: httpx.Request) -> httpx.Response:
        """Interfere with the chosen generation call only."""
        response = super().__call__(request)
        if request.url.path == EXAM_GENERATE.path and self.generations == self.number:
            return self.at_call() or response
        return response

    @property
    def generations(self) -> int:
        """How many generation calls were made."""
        return len(self.bodies(EXAM_GENERATE.path))


def _saved(client: TestClient) -> tuple[list[MockExam], list[str]]:
    """Return every saved exam and the template ids of every saved question."""
    with Session(engine_of(client)) as session:
        exams = list(session.exec(select(MockExam)))
        rows = session.exec(select(MockExamQuestion).order_by(col(MockExamQuestion.id)))
        return exams, [row.template_question_id for row in rows]


def _context(client: TestClient, course_id: int, clock: FakeClock, ai: ExamAI) -> Context:
    """Queue and claim a generation job on a clock the test moves."""
    engine, settings = engine_of(client), QueueSettings()
    request = JobRequest(JobKind.GENERATE_MOCK_EXAM, GenerateMockExamInput(), course_id, True)
    enqueue(engine, request, settings, clock)
    lease = claim(engine, "w1", settings, clock)
    assert lease is not None
    return Context(engine, lease, lambda: fake(ai), settings, clock, TIMEOUT_SECONDS)


def test_outage_on_the_last_question_saves_the_verified_ones(
    client: TestClient, course_id: int
) -> None:
    """q4 gets a 503: q1 to q3 are saved in the same attempt with a warning naming q4."""
    lecture_id = setup_course(client, course_id)
    ai = CutShortAI(happy_ai(lecture_id), 4, lambda: httpx.Response(503))

    job = generate(client, course_id, ai)

    assert job["status"] == "done", job["error"]
    assert ai.generations == 4
    [exam], questions = _saved(client)
    assert questions == ["q1", "q2", "q3"]
    assert (exam.warnings[0].code, exam.warnings[0].question_id, exam.warnings[0].detail) == (
        ExamWarningCode.QUESTION_NOT_WRITTEN,
        "q4",
        messages.QUESTION_NOT_WRITTEN_OUTAGE,
    )
    assert exam.cap_points <= exam.total_points
    final = job_events(engine_of(client), job["id"])[-1]
    assert final[1] == "mock_exam_saved" and final[2]["questions_saved"] == 3


def test_outage_at_exactly_the_minimum_names_every_missing_question(
    client: TestClient, course_id: int
) -> None:
    """Two of four is enough: q3 and q4 each get a warning, though only q3 was tried."""
    lecture_id = setup_course(client, course_id)
    ai = CutShortAI(happy_ai(lecture_id), 3, lambda: httpx.Response(503))

    job = generate(client, course_id, ai)

    assert job["status"] == "done", job["error"]
    [exam], questions = _saved(client)
    assert questions == ["q1", "q2"]
    missing = [
        w.question_id for w in exam.warnings if w.code == ExamWarningCode.QUESTION_NOT_WRITTEN
    ]
    assert missing == ["q3", "q4"]


def test_a_question_already_dropped_is_not_warned_about_twice(
    client: TestClient, course_id: int
) -> None:
    """q3 fails its checks, then the AI goes down on q4: one warning each."""
    lecture_id = setup_course(client, course_id)
    valid = drafts(lecture_id)
    broken = generated({**valid["q3"], "choose_k": None})
    written = [
        generated(valid["q1"]),
        generated(valid["q2"]),
        *[broken] * 3,
        generated(valid["q4"]),
    ]
    ai = CutShortAI(ExamAI(written, [solved(SOLVED["q2"])]), 6, lambda: httpx.Response(503))

    job = generate(client, course_id, ai)

    assert job["status"] == "done", job["error"]
    [exam], _ = _saved(client)
    assert [(w.code, w.question_id) for w in exam.warnings][:2] == [
        (ExamWarningCode.QUESTION_DROPPED_VERIFICATION, "q3"),
        (ExamWarningCode.QUESTION_NOT_WRITTEN, "q4"),
    ]


def test_outage_below_the_minimum_retries_the_job(client: TestClient, course_id: int) -> None:
    """One verified question of four is not an exam: nothing is saved and the job is retried."""
    lecture_id = setup_course(client, course_id)
    ai = CutShortAI(happy_ai(lecture_id), 2, lambda: httpx.Response(503))

    job = generate(client, course_id, ai)

    assert job["status"] == "queued"
    assert job_events(engine_of(client), job["id"])[-1][1] == "retry_scheduled"
    assert _saved(client) == ([], [])


def test_time_running_out_on_the_last_question_saves_the_verified_ones(
    client: TestClient, course_id: int
) -> None:
    """The time limit passes during q4: q1 to q3 are still saved, by a job past its limit."""
    lecture_id = setup_course(client, course_id)
    clock = FakeClock()
    ai = CutShortAI(happy_ai(lecture_id), 4, lambda: clock.advance(TIMEOUT_SECONDS + 1) and None)
    ctx = _context(client, course_id, clock, ai)

    complete(ctx.engine, ctx.lease, generate_mock_exam(ctx), clock)

    [exam], questions = _saved(client)
    assert questions == ["q1", "q2", "q3"]
    assert (exam.warnings[0].question_id, exam.warnings[0].detail) == (
        "q4",
        messages.QUESTION_NOT_WRITTEN_TIMEOUT,
    )
    assert client.get(f"/jobs/{ctx.lease.job_id}").json()["status"] == "done"


def test_timeout_below_the_minimum_still_fails(client: TestClient, course_id: int) -> None:
    """With one verified question the time limit is the same final failure as before."""
    lecture_id = setup_course(client, course_id)
    clock = FakeClock()
    ai = CutShortAI(happy_ai(lecture_id), 2, lambda: clock.advance(TIMEOUT_SECONDS + 1) and None)
    ctx = _context(client, course_id, clock, ai)

    with pytest.raises(JobError) as failure:
        generate_mock_exam(ctx)

    assert failure.value.reason is FailureReason.TIMEOUT and not failure.value.retryable
    assert _saved(client) == ([], [])
