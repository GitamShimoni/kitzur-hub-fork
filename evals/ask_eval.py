"""The ask-the-lecture suite: each question through the real ``ask_lecture`` pipeline."""

from app.job_payloads import AskLectureInput, AskLectureResult
from app.models.job import JobKind
from kitzur_contracts.ai_routes import LECTURE_ANSWER
from kitzur_contracts.ai_stream import LectureAnswerRequest, LectureSegmentInput

from evals import messages
from evals.datasets import load_cases
from evals.harness import (
    CaseFailed,
    CaseSetup,
    CourseDb,
    EvalEnv,
    attempt,
    case_transport,
    course_db,
    run_job,
)
from evals.recording_files import RecordingKey
from evals.scoring import AskEvidence, lectures_shown, score_ask
from evals.transport import CaseTransport
from evals.types import AskCase, CaseResult, CourseSpec, SuiteName

CASES_FILE = "ask_cases.json"
NOTHING_SHOWN: frozenset[str] = frozenset()


def excerpts_sent(transport: CaseTransport) -> list[LectureSegmentInput]:
    """Return the excerpts of every grounded answer request the pipeline sent."""
    return [
        segment
        for request in transport.sent
        if request.url.path == LECTURE_ANSWER.path
        for segment in LectureAnswerRequest.model_validate_json(request.content).segments
    ]


def _ask(
    env: EvalEnv, db: CourseDb, case: AskCase
) -> tuple[AskLectureResult, list[LectureSegmentInput]]:
    """Run the question as a job; return the answer and the excerpts the model was shown.

    Raises:
        CaseFailed: The job failed or produced no answer.
    """
    with case_transport(env, RecordingKey(SuiteName.ASK, case.id)) as transport:
        body = AskLectureInput(question=case.question)
        done = run_job(env, db, JobKind.ASK_LECTURE, body, transport)
    if not isinstance(done.result, AskLectureResult):
        raise CaseFailed(messages.NO_ASK_RESULT)
    return done.result, excerpts_sent(transport)


def _evidence(env: EvalEnv, course: CourseSpec, case: AskCase) -> AskEvidence:
    """Run one case on its own copy of the course and collect what the scorer reads."""
    with course_db(env, course, CaseSetup(case.id, exams=[])) as db:
        answer, excerpts = _ask(env, db, case)
        segments = db.segments()
        return AskEvidence(answer, lectures_shown(excerpts, segments, db.lecture_files), segments)


def run_ask(env: EvalEnv, course: CourseSpec) -> list[CaseResult]:
    """Run and score every ask-the-lecture case of a course.

    Args:
        env: How to reach the AI service.
        course: The course.

    Returns:
        One result per case; a case that failed scores zero on every metric it has.
    """
    results: list[CaseResult] = []
    for case in load_cases(course, CASES_FILE, AskCase):
        evidence, error = attempt(lambda case=case: _evidence(env, course, case))
        scores = score_ask(case, evidence or AskEvidence(None, NOTHING_SHOWN, {}))
        results.append(CaseResult(case.id, course.slug, scores, error))
    return results
