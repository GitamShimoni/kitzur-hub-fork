"""``radar_moments``: one moment per flagged segment, in order, and stale indexes skipped.

Developer note: mutation testing found that dropping the de-duplication, or letting an index one
past the last segment through, broke no test; the second would raise IndexError on a lecture
that was re-imported shorter than its old radar hits.
"""

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.radar_weights import radar_moments
from tests.test_mock_exam_radar import _radar
from tests.test_search import add_lecture, engine_of

TOPIC = "knapsack table"
SEGMENTS = ["welcome", "the knapsack table is on the exam", "fill the table bottom up"]


def test_two_hits_on_one_segment_make_one_moment(client: TestClient, course_id: int) -> None:
    """The same segment flagged twice is listed once."""
    engine = engine_of(client)
    lecture_id = add_lecture(engine, course_id, SEGMENTS)
    _radar(engine, course_id, lecture_id, 1, TOPIC)
    _radar(engine, course_id, lecture_id, 1, TOPIC)
    with Session(engine) as session:
        moments = radar_moments(session, course_id, [TOPIC])
    assert [(m.lecture_id, m.segment_index) for m in moments] == [(lecture_id, 1)]


def test_moments_follow_lecture_then_segment_order(client: TestClient, course_id: int) -> None:
    """Hits saved out of order come back by lecture, then by segment."""
    engine = engine_of(client)
    first = add_lecture(engine, course_id, SEGMENTS)
    second = add_lecture(engine, course_id, [*SEGMENTS, "a different lecture"])
    for lecture_id, index in ((second, 2), (first, 2), (second, 1), (first, 1)):
        _radar(engine, course_id, lecture_id, index, TOPIC)
    with Session(engine) as session:
        moments = radar_moments(session, course_id, [TOPIC])
    expected = [(first, 1), (first, 2), (second, 1), (second, 2)]
    assert [(m.lecture_id, m.segment_index) for m in moments] == expected


def test_a_hit_one_past_the_last_segment_is_skipped(client: TestClient, course_id: int) -> None:
    """An index equal to the segment count names no segment: it is left out, and later hits stay."""
    engine = engine_of(client)
    first = add_lecture(engine, course_id, SEGMENTS)
    second = add_lecture(engine, course_id, [*SEGMENTS, "a different lecture"])
    _radar(engine, course_id, first, len(SEGMENTS), TOPIC)
    _radar(engine, course_id, second, 2, TOPIC)
    with Session(engine) as session:
        moments = radar_moments(session, course_id, [TOPIC])
    assert [(m.lecture_id, m.segment_index) for m in moments] == [(second, 2)]
