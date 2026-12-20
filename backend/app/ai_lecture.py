"""The AI client's lecture analysis calls: radar, summary, overview, cards and tasks.

Developer note: a mixin of ``AIClient`` (kept in its own module so ``app/ai_client.py`` stays one
job per file under the length limit); it only builds requests and leaves transport, error
mapping and event validation to ``AIClient._stream``.
"""

from collections.abc import Iterator

from kitzur_contracts.ai_routes import (
    LECTURE_CARDS,
    LECTURE_OVERVIEW,
    LECTURE_RADAR,
    LECTURE_SUMMARY,
    LECTURE_TASKS,
    AIRoute,
)
from kitzur_contracts.ai_stream import Progress, Started, ValidatorRetry
from kitzur_contracts.lecture_stream import (
    LectureSummaryRequest,
    LectureSummaryResult,
    LectureSummaryStreamEvent,
    LectureTasksRequest,
    LectureTasksResult,
    LectureTasksStreamEvent,
    PracticeCardsRequest,
    PracticeCardsResult,
    PracticeCardsStreamEvent,
    RadarClassifyRequest,
    RadarClassifyResult,
    RadarStreamEvent,
    SummaryOverviewRequest,
    SummaryOverviewResult,
    SummaryOverviewStreamEvent,
)
from pydantic import BaseModel, TypeAdapter

RADAR_EVENTS: TypeAdapter[RadarStreamEvent] = TypeAdapter(RadarStreamEvent)
SUMMARY_EVENTS: TypeAdapter[LectureSummaryStreamEvent] = TypeAdapter(LectureSummaryStreamEvent)
OVERVIEW_EVENTS: TypeAdapter[SummaryOverviewStreamEvent] = TypeAdapter(SummaryOverviewStreamEvent)
CARDS_EVENTS: TypeAdapter[PracticeCardsStreamEvent] = TypeAdapter(PracticeCardsStreamEvent)
TASKS_EVENTS: TypeAdapter[LectureTasksStreamEvent] = TypeAdapter(LectureTasksStreamEvent)
LECTURE_RESULT_EVENTS = (
    RadarClassifyResult,
    LectureSummaryResult,
    SummaryOverviewResult,
    PracticeCardsResult,
    LectureTasksResult,
)


class LectureAnalysisCalls:
    """The five streaming lecture analysis endpoints of the AI service."""

    def _stream[E](self, route: AIRoute, body: BaseModel, events: TypeAdapter[E]) -> Iterator[E]:
        """Stream one endpoint's validated events; ``AIClient`` implements it.

        Raises:
            NotImplementedError: Used outside ``AIClient``.
        """
        raise NotImplementedError

    def stream_radar(
        self, body: RadarClassifyRequest
    ) -> Iterator[Started | Progress | ValidatorRetry | RadarClassifyResult]:
        """Ask which regex candidate windows are real exam hints.

        Args:
            body: The lecture's candidate windows.

        Yields:
            ``started``, ``progress`` and ``validator_retry`` events, then exactly one ``result``.
        """
        yield from self._stream(LECTURE_RADAR, body, RADAR_EVENTS)

    def stream_lecture_summary(
        self, body: LectureSummaryRequest
    ) -> Iterator[Started | Progress | ValidatorRetry | LectureSummaryResult]:
        """Ask for the Kitzur-style sections of one transcript chunk.

        Args:
            body: The chunk's segments.

        Yields:
            ``started``, ``progress`` and ``validator_retry`` events, then exactly one ``result``.
        """
        yield from self._stream(LECTURE_SUMMARY, body, SUMMARY_EVENTS)

    def stream_summary_overview(
        self, body: SummaryOverviewRequest
    ) -> Iterator[Started | Progress | ValidatorRetry | SummaryOverviewResult]:
        """Ask for one overview paragraph and a glossary over all summary sections.

        Args:
            body: Every chunk's sections, in lecture order.

        Yields:
            ``started``, ``progress`` and ``validator_retry`` events, then exactly one ``result``.
        """
        yield from self._stream(LECTURE_OVERVIEW, body, OVERVIEW_EVENTS)

    def stream_practice_cards(
        self, body: PracticeCardsRequest
    ) -> Iterator[Started | Progress | ValidatorRetry | PracticeCardsResult]:
        """Ask for grounded practice cards written from a lecture.

        Args:
            body: Compact summary sections, representative segments and radar hits.

        Yields:
            ``started``, ``progress`` and ``validator_retry`` events, then exactly one ``result``.
        """
        yield from self._stream(LECTURE_CARDS, body, CARDS_EVENTS)

    def stream_lecture_tasks(
        self, body: LectureTasksRequest
    ) -> Iterator[Started | Progress | ValidatorRetry | LectureTasksResult]:
        """Ask for grounded student tasks and deadlines mentioned in a lecture.

        Args:
            body: The lecture metadata and candidate transcript segments.

        Yields:
            ``started``, ``progress`` and ``validator_retry`` events, then exactly one ``result``.
        """
        yield from self._stream(LECTURE_TASKS, body, TASKS_EVENTS)
