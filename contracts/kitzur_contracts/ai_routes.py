"""Every AI service endpoint: its method, path and request model, defined once for both sides.

The backend client calls these and the AI service registers them, so a path, method or body
renamed on one side breaks a test on the other instead of a deployed call.
"""

from dataclasses import dataclass
from http import HTTPMethod

from pydantic import BaseModel

from kitzur_contracts.ai_mode import AIModeUpdate
from kitzur_contracts.ai_stream import GeneralAnswerRequest, LectureAnswerRequest
from kitzur_contracts.exam_stream import GenerateQuestionRequest, SolvePartsRequest
from kitzur_contracts.lecture_stream import (
    LectureSummaryRequest,
    LectureTasksRequest,
    PracticeCardsRequest,
    RadarClassifyRequest,
    SummaryOverviewRequest,
)
from kitzur_contracts.search import EmbedRequest, RerankRequest
from kitzur_contracts.template_stream import TemplateExtractRequest


@dataclass(frozen=True)
class AIRoute:
    """One AI service endpoint.

    Attributes:
        method: The HTTP method it takes.
        path: Its path, from the service root.
        request: The JSON body model, or None when it takes no body.
    """

    method: HTTPMethod
    path: str
    request: type[BaseModel] | None = None


HEALTH = AIRoute(HTTPMethod.GET, "/health")
MODE_READ = AIRoute(HTTPMethod.GET, "/mode")
MODE_SWITCH = AIRoute(HTTPMethod.PUT, "/mode", AIModeUpdate)
GENERAL_ANSWER = AIRoute(HTTPMethod.POST, "/answer/general", GeneralAnswerRequest)
LECTURE_ANSWER = AIRoute(HTTPMethod.POST, "/answer/lecture", LectureAnswerRequest)
TEMPLATE_EXTRACT = AIRoute(HTTPMethod.POST, "/templates/extract", TemplateExtractRequest)
EXAM_GENERATE = AIRoute(HTTPMethod.POST, "/exams/generate-question", GenerateQuestionRequest)
EXAM_SOLVE = AIRoute(HTTPMethod.POST, "/exams/solve-parts", SolvePartsRequest)
LECTURE_RADAR = AIRoute(HTTPMethod.POST, "/lecture/radar", RadarClassifyRequest)
LECTURE_SUMMARY = AIRoute(HTTPMethod.POST, "/lecture/summary", LectureSummaryRequest)
LECTURE_OVERVIEW = AIRoute(HTTPMethod.POST, "/lecture/summary/overview", SummaryOverviewRequest)
LECTURE_CARDS = AIRoute(HTTPMethod.POST, "/lecture/cards", PracticeCardsRequest)
LECTURE_TASKS = AIRoute(HTTPMethod.POST, "/lecture/tasks", LectureTasksRequest)
EMBEDDINGS = AIRoute(HTTPMethod.POST, "/embeddings", EmbedRequest)
RERANK = AIRoute(HTTPMethod.POST, "/rerank", RerankRequest)

AI_ROUTES: tuple[AIRoute, ...] = (
    HEALTH,
    MODE_READ,
    MODE_SWITCH,
    GENERAL_ANSWER,
    LECTURE_ANSWER,
    TEMPLATE_EXTRACT,
    EXAM_GENERATE,
    EXAM_SOLVE,
    LECTURE_RADAR,
    LECTURE_SUMMARY,
    LECTURE_OVERVIEW,
    LECTURE_CARDS,
    LECTURE_TASKS,
    EMBEDDINGS,
    RERANK,
)
