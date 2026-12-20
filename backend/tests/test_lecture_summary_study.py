"""Kitzur study parts: chunk admin, class Q&A and notes reach the overview call and the save."""

from fastapi.testclient import TestClient
from kitzur_contracts.ai_routes import LECTURE_OVERVIEW
from kitzur_contracts.limits import CHUNK_CLASS_QA_MAX, CLASS_QA_MAX

from tests.fake_ai import ndjson
from tests.lecture_analysis_helpers import (
    STARTED,
    TRANSCRIPT,
    LectureAI,
    add_transcript,
    analyze,
    section,
)
from tests.test_search import engine_of

# Two 1900-character segments fill most of one chunk's budget, so 20 split into three chunks.
LONG_TEXT_CHARS = 1900
LONG_SEGMENTS = 20
CHUNK_FIRSTS = (0, 9, 18)
ADMIN_LINE = "השיעור הבא: חוטים"
SELF_CHECK = [{"question": "מהי נוסחת נסיגה?", "answer": "נוסחה שמגדירה ערך לפי קודמיו."}]
NOTES = [{"heading": "טיפים", "items": ["לתרגל"]}]


def _chunk(first: int) -> bytes:
    """Stream one chunk's section with an admin line, a full set of questions and a note."""
    questions = [
        {"question": f"שאלה {first}-{i}", "answer": "תשובה"} for i in range(CHUNK_CLASS_QA_MAX)
    ]
    sections = {
        "sections": [section(first, f"נושא {first}")],
        "admin": [ADMIN_LINE],
        "class_qa": questions,
        "lecturer_notes": [f"הערה {first}"],
    }
    return ndjson(STARTED, {"type": "result", "sections": sections})


def _overview() -> bytes:
    """Stream an overview with deduped admin, grouped notes and self-check."""
    body = {
        "overview": "סקירה",
        "glossary": [],
        "admin": [ADMIN_LINE],
        "lecturer_notes": NOTES,
        "self_check": SELF_CHECK,
    }
    return ndjson(STARTED, {"type": "result", "overview": body})


def test_chunk_extras_reach_the_overview_and_the_saved_summary(
    client: TestClient, course_id: int
) -> None:
    """Admin and notes go to the overview call; Q&A keeps lecture order capped at the limit."""
    rows = [
        (TRANSCRIPT[0][0], f"קטע {i:02d} " + "א" * LONG_TEXT_CHARS) for i in range(LONG_SEGMENTS)
    ]
    lecture_id = add_transcript(engine_of(client), course_id, rows)
    ai = LectureAI(
        [], {first: _chunk(first) for first in CHUNK_FIRSTS}, [], overviews=[_overview()]
    )

    job = analyze(client, lecture_id, ai)

    assert job["status"] == "done", job["error"]
    [request] = ai.bodies(LECTURE_OVERVIEW.path)
    assert request["admin"] == [ADMIN_LINE] * len(CHUNK_FIRSTS)
    assert request["lecturer_notes"] == [f"הערה {first}" for first in CHUNK_FIRSTS]
    saved = client.get(f"/lectures/{lecture_id}/analysis").json()["summary"]
    expected = [f"שאלה {first}-{i}" for first in CHUNK_FIRSTS for i in range(CHUNK_CLASS_QA_MAX)][
        :CLASS_QA_MAX
    ]
    assert [qa["question"] for qa in saved["class_qa"]] == expected
    assert saved["admin"] == [ADMIN_LINE]
    assert saved["lecturer_notes"] == NOTES
    assert saved["self_check"] == SELF_CHECK
