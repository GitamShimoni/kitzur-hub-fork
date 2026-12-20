"""FastAPI entry point: health, the runtime AI mode, streamed agent runs, and search calls."""

from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import StreamingResponse
from kitzur_contracts.ai_mode import AIModeStatus, AIModeUpdate
from kitzur_contracts.ai_routes import (
    EXAM_GENERATE,
    EXAM_SOLVE,
    GENERAL_ANSWER,
    HEALTH,
    LECTURE_ANSWER,
    LECTURE_CARDS,
    LECTURE_OVERVIEW,
    LECTURE_RADAR,
    LECTURE_SUMMARY,
    LECTURE_TASKS,
    MODE_READ,
    MODE_SWITCH,
    TEMPLATE_EXTRACT,
)
from kitzur_contracts.ai_stream import (
    GeneralAnswerRequest,
    LectureAnswerRequest,
)
from kitzur_contracts.exam_stream import GenerateQuestionRequest, SolvePartsRequest
from kitzur_contracts.lecture_stream import (
    LectureSummaryRequest,
    LectureTasksRequest,
    PracticeCardsRequest,
    RadarClassifyRequest,
    SummaryOverviewRequest,
)
from kitzur_contracts.template_stream import TemplateExtractRequest

from app import messages, mode, retrieval
from app.lecture_streams import (
    lecture_summary_events,
    lecture_tasks_events,
    practice_cards_events,
    radar_classify_events,
    summary_overview_events,
)
from app.settings import APP_VERSION, Settings, get_settings
from app.streams import (
    NDJSON,
    general_answer_events,
    generate_question_events,
    lecture_answer_events,
    solve_parts_events,
    template_extract_events,
)

app = FastAPI(title="Kitzur Hub AI service", version=APP_VERSION)
app.include_router(retrieval.router)

SettingsDep = Annotated[Settings, Depends(get_settings)]


@app.get(HEALTH.path, tags=["health"])
def health() -> dict[str, str]:
    """Report that the process is up.

    Returns:
        A fixed status payload used by Docker and the backend.
    """
    return {"status": "ok"}


@app.get(MODE_READ.path, tags=["mode"])
def get_mode(settings: SettingsDep) -> AIModeStatus:
    """Report the mode new runs use and whether live mode can be switched on.

    Args:
        settings: Service settings.

    Returns:
        The current mode status.
    """
    return mode.mode_status(settings)


@app.put(MODE_SWITCH.path, tags=["mode"])
def put_mode(body: AIModeUpdate, settings: SettingsDep) -> AIModeStatus:
    """Switch every new run to offline or live models, without a restart.

    Args:
        body: The mode to switch to.
        settings: Service settings.

    Returns:
        The mode status after the switch.

    Raises:
        HTTPException: 400 when live mode is requested without an OpenRouter key.
    """
    try:
        return mode.set_mode(body.mode, settings)
    except mode.LiveModeUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=messages.LIVE_MODE_UNAVAILABLE
        ) from exc


@app.post(GENERAL_ANSWER.path, tags=["agents"])
async def answer_general(body: GeneralAnswerRequest) -> StreamingResponse:
    """Stream a short general answer to a question the lectures did not cover.

    Args:
        body: The student question.

    Returns:
        An NDJSON stream of ``kitzur_contracts.ai_stream.StreamEvent`` lines.
    """
    return StreamingResponse(general_answer_events(body.question), media_type=NDJSON)


@app.post(LECTURE_ANSWER.path, tags=["agents"])
async def answer_lecture(body: LectureAnswerRequest) -> StreamingResponse:
    """Stream an answer grounded in the given lecture excerpts, with citations.

    Args:
        body: The student question and the retrieved lecture excerpts.

    Returns:
        An NDJSON stream of ``kitzur_contracts.ai_stream.LectureStreamEvent`` lines.
    """
    return StreamingResponse(lecture_answer_events(body), media_type=NDJSON)


@app.post(TEMPLATE_EXTRACT.path, tags=["agents"])
async def extract_template(body: TemplateExtractRequest) -> StreamingResponse:
    """Stream an exam template extracted from a course's past exams.

    Args:
        body: The course name and its past exams, newest first, with their weights.

    Returns:
        An NDJSON stream of ``kitzur_contracts.template_stream.TemplateStreamEvent`` lines.
    """
    return StreamingResponse(template_extract_events(body), media_type=NDJSON)


@app.post(EXAM_GENERATE.path, tags=["agents"])
async def generate_question(body: GenerateQuestionRequest) -> StreamingResponse:
    """Stream one mock exam question written from its template question.

    Args:
        body: The template question, a shared parent's context, lecture excerpts, a past exam
            style example and the previous attempt's feedback.

    Returns:
        An NDJSON stream of ``kitzur_contracts.exam_stream.GenerateQuestionStreamEvent`` lines.
    """
    return StreamingResponse(generate_question_events(body), media_type=NDJSON)


@app.post(EXAM_SOLVE.path, tags=["agents"])
async def solve_parts(body: SolvePartsRequest) -> StreamingResponse:
    """Stream an independent solution of a question's choice and final parts, without keys.

    Args:
        body: The question stem, stimuli, public parts and the parts to answer.

    Returns:
        An NDJSON stream of ``kitzur_contracts.exam_stream.SolvePartsStreamEvent`` lines.
    """
    return StreamingResponse(solve_parts_events(body), media_type=NDJSON)


@app.post(LECTURE_RADAR.path, tags=["agents"])
async def lecture_radar(body: RadarClassifyRequest) -> StreamingResponse:
    """Stream the exam hints confirmed among a lecture's regex candidate windows.

    Args:
        body: The course, the lecture title and the candidate windows.

    Returns:
        An NDJSON stream of ``kitzur_contracts.lecture_stream.RadarStreamEvent`` lines.
    """
    return StreamingResponse(radar_classify_events(body), media_type=NDJSON)


@app.post(LECTURE_SUMMARY.path, tags=["agents"])
async def lecture_summary(body: LectureSummaryRequest) -> StreamingResponse:
    """Stream Kitzur-style summary sections written from one transcript chunk.

    Args:
        body: The course, the lecture title and the chunk's segments.

    Returns:
        An NDJSON stream of ``kitzur_contracts.lecture_stream.LectureSummaryStreamEvent`` lines.
    """
    return StreamingResponse(lecture_summary_events(body), media_type=NDJSON)


@app.post(LECTURE_OVERVIEW.path, tags=["agents"])
async def lecture_summary_overview(body: SummaryOverviewRequest) -> StreamingResponse:
    """Stream one overview paragraph and a glossary written over all of a lecture's sections.

    Args:
        body: The course, the lecture title and every section in lecture order.

    Returns:
        An NDJSON stream of ``kitzur_contracts.lecture_stream.SummaryOverviewStreamEvent`` lines.
    """
    return StreamingResponse(summary_overview_events(body), media_type=NDJSON)


@app.post(LECTURE_CARDS.path, tags=["agents"])
async def lecture_cards(body: PracticeCardsRequest) -> StreamingResponse:
    """Stream grounded multiple-choice flashcards written from a lecture.

    Args:
        body: The course, the lecture title, its section gists, segments and radar hits.

    Returns:
        An NDJSON stream of ``kitzur_contracts.lecture_stream.PracticeCardsStreamEvent`` lines.
    """
    return StreamingResponse(practice_cards_events(body), media_type=NDJSON)


@app.post(LECTURE_TASKS.path, tags=["agents"])
async def lecture_tasks(body: LectureTasksRequest) -> StreamingResponse:
    """Stream grounded student assignments and deadlines extracted from a lecture.

    Args:
        body: The course, the lecture title, optional held-on date and candidate segments.

    Returns:
        An NDJSON stream of ``kitzur_contracts.lecture_stream.LectureTasksStreamEvent`` lines.
    """
    return StreamingResponse(lecture_tasks_events(body), media_type=NDJSON)
