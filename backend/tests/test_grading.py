"""Server-side grading: each final format, rubric points, unknown answers and choose_k."""

import pytest
from kitzur_contracts.final_keys import (
    EdgeListFinalKey,
    ExactStringFinalKey,
    FinalFormat,
    NumberFinalKey,
    SequenceFinalKey,
)
from kitzur_contracts.questions import PartSpec
from pydantic import TypeAdapter

from app.final_answers import match_final, parse_edges
from app.grading import grade, grade_leaf, question_points
from app.grading_errors import GradingError, GradingErrorCode
from app.models.attempt import PartAnswer
from tests.question_bodies import CHOICE, NUMBER, RUBRIC, choice, final, rubric

ANSWER = TypeAdapter(PartAnswer)


def number(value: float, tolerance: float = 0.0) -> NumberFinalKey:
    """A number key."""
    return NumberFinalKey(format=FinalFormat.NUMBER, value=value, tolerance=tolerance)


def edges(pairs: list[tuple[str, str]], **rules: bool) -> EdgeListFinalKey:
    """An edge list key."""
    return EdgeListFinalKey(format=FinalFormat.EDGE_LIST, edges=pairs, **rules)


@pytest.mark.parametrize(
    ("text", "key", "right"),
    [
        ("9", number(9), True),
        ("9.0", number(9), True),
        ("9.5", number(9, 0.5), True),
        ("8.5", number(9, 0.5), True),
        ("9.51", number(9, 0.5), False),
        ("9.0001", number(9), False),
        ("-3", number(-3), True),
    ],
)
def test_number_tolerance(text: str, key: NumberFinalKey, right: bool) -> None:
    """A number is right within the tolerance, inclusive, and wrong just outside it."""
    assert match_final("p", text, key) is right


@pytest.mark.parametrize(
    "text", ["nine", "nan", "inf", "-inf", "1e999", "", "9 10", "1_000", "0x10", "9.0.1"]
)
def test_number_rejects_what_is_not_a_finite_number(text: str) -> None:
    """Text, NaN, infinities, overflow and Python-only forms are errors the student can fix."""
    with pytest.raises(GradingError, match="finite number") as raised:
        match_final("p", text, number(9))
    assert (raised.value.problem.code, raised.value.problem.part_id) == (
        GradingErrorCode.NUMBER_INVALID,
        "p",
    )


@pytest.mark.parametrize("text", ["1e3", "+1000", "1000.", ".5e4", " 1000 "])
def test_number_accepts_decimal_and_scientific_forms(text: str) -> None:
    """Plain decimal and scientific notation are numbers."""
    assert match_final("p", text, number(1000 if text != ".5e4" else 5000))


def test_bidi_marks_are_ignored_in_every_format() -> None:
    """Invisible direction marks from a Hebrew keyboard never change a grade."""
    marks = "\u200f\u200e\u202b\u2067"
    exact = ExactStringFinalKey(format=FinalFormat.EXACT_STRING, value="O(n)")
    sequence = SequenceFinalKey(format=FinalFormat.SEQUENCE, items=["0", "1"])
    assert match_final("p", f"{marks}1000", number(1000))
    assert match_final("p", f"{marks}O(n){marks}", exact)
    assert match_final("p", f"0,{marks}1", sequence)
    assert match_final("p", f"A{marks}-B", edges([("A", "B")]))


def test_sequence_order_and_case() -> None:
    """Order matters unless the key says not; case matters only when the key says so."""
    ordered = SequenceFinalKey(format=FinalFormat.SEQUENCE, items=["A", "C", "B"])
    unordered = SequenceFinalKey(format=FinalFormat.SEQUENCE, items=["2", "3"], ordered=False)
    strict = SequenceFinalKey(format=FinalFormat.SEQUENCE, items=["Ab"], case_sensitive=True)
    assert match_final("p", "a, c, b", ordered)
    assert match_final("p", "[A C B]", ordered)
    assert match_final("p", "(a, c, b)", ordered)
    assert not match_final("p", "A, B, C", ordered)
    assert match_final("p", "3,2", unordered)
    assert not match_final("p", "3, 3", unordered)
    assert not match_final("p", "ab", strict)
    with pytest.raises(GradingError, match="at least one item"):
        match_final("p", " , ", ordered)


@pytest.mark.parametrize(
    "text",
    [
        "A-B, C-D",
        "(A,B) (C,D)",
        "(a, b), (c, d)",
        "A->B; C->D",
        "[A-B C-D]",
        "B-A, D-C",
        "A - B, C - D",
        "A -> B  C ->D",
    ],
)
def test_edge_list_forms_and_undirected_normalization(text: str) -> None:
    """Dashes, arrows and pairs all parse; an undirected edge matches either way round."""
    assert match_final("p", text, edges([("A", "B"), ("C", "D")]))


def test_edge_list_direction_and_order() -> None:
    """A directed key tells B-A from A-B; an ordered key tells the order apart."""
    directed = edges([("A", "B")], directed=True)
    assert not match_final("p", "B-A", directed)
    assert match_final("p", "A-B", directed)
    ordered = edges([("A", "B"), ("C", "D")])
    unordered = edges([("A", "B"), ("C", "D")], ordered=False)
    assert not match_final("p", "C-D, A-B", ordered)
    assert match_final("p", "D-C, B-A", unordered)


@pytest.mark.parametrize("text", ["A", "A-B-C", "(A)", "A-B, C", ""])
def test_edge_list_rejects_broken_edges(text: str) -> None:
    """An edge with other than two ends is not an answer."""
    with pytest.raises(GradingError, match="edges like"):
        parse_edges("p", text)


@pytest.mark.parametrize("text", ["(A,B) X-Y Z-W", "(A,B), garbage!!", "(A,B) B-C", "x (A,B)"])
def test_edge_list_rejects_text_outside_pairs(text: str) -> None:
    """In the pair form, anything but separators outside the pairs is an error, not ignored."""
    with pytest.raises(GradingError, match="edges like") as raised:
        match_final("p", text, edges([("A", "B")]))
    assert raised.value.problem.code == GradingErrorCode.EDGE_INVALID


def test_exact_string_rules() -> None:
    """Whitespace and case are ignored by default, and respected when the key says so."""
    loose = ExactStringFinalKey(format=FinalFormat.EXACT_STRING, value="O(n log n)")
    strict = ExactStringFinalKey(
        format=FinalFormat.EXACT_STRING, value="aba", case_sensitive=True, ignore_whitespace=False
    )
    assert match_final("p", "o(nlogn)", loose)
    assert match_final("p", "  aba ", strict)
    assert not match_final("p", "ABA", strict)
    assert not match_final("p", "a ba", strict)


def test_rubric_points_and_pass_mark() -> None:
    """Earned points are the ticked items' points; half the part's points is a pass."""
    part = PartSpec.model_validate(RUBRIC)
    light = grade_leaf(part, ANSWER.validate_python(rubric("c", "light")))
    cut = grade_leaf(part, ANSWER.validate_python(rubric("c", "cut")))
    assert (light.earned, light.correct) == (3.0, True)
    assert (cut.earned, cut.correct) == (1.0, False)


def test_rubric_rejects_unknown_and_repeated_items() -> None:
    """A rubric item the part does not have, or ticked twice, is an error, not zero points."""
    part = PartSpec.model_validate(RUBRIC)
    with pytest.raises(GradingError, match="no rubric items x"):
        grade_leaf(part, ANSWER.validate_python(rubric("c", "x", "cut")))
    with pytest.raises(GradingError, match="twice"):
        grade_leaf(part, ANSWER.validate_python(rubric("c", "cut", "cut")))


def test_grade_rejects_unknown_parts_and_wrong_types() -> None:
    """Answers must name a leaf part and use its answer type."""
    parts = [PartSpec.model_validate(CHOICE)]
    with pytest.raises(GradingError, match="no answerable part"):
        grade(parts, None, [ANSWER.validate_python(choice("zz", 0))])
    with pytest.raises(GradingError, match="answered as choice"):
        grade(parts, None, [ANSWER.validate_python(final("a", "1"))])


def test_choose_k_caps_and_breaks_ties_by_order() -> None:
    """Only the best k parts count; equal scores keep the earlier part."""
    parts = [
        PartSpec.model_validate({**CHOICE, "points": 5}),
        PartSpec.model_validate({**NUMBER, "points": 5}),
        PartSpec.model_validate({**CHOICE, "id": "x", "points": 5}),
    ]
    assert question_points(parts, 2) == 10
    answers = [ANSWER.validate_python(item) for item in (choice("a", 2), choice("x", 2))]
    graded = grade(parts, 2, answers)
    counted = [r.part_id for r in graded.part_results if r.counted]
    assert (counted, graded.earned_points, graded.max_points) == (["a", "x"], 10.0, 10.0)
    tied = grade(parts, 1, [])
    assert [r.part_id for r in tied.part_results if r.counted] == ["a"]
    assert (tied.correct, tied.earned_points) == (False, 0.0)


def test_question_points_without_choose_k() -> None:
    """Every top-level part counts when choose_k is not set."""
    parts = [PartSpec.model_validate(CHOICE), PartSpec.model_validate(NUMBER)]
    assert question_points(parts, None) == 10


def test_a_wrong_choice_or_final_answer_earns_nothing() -> None:
    """Wrong answers score zero points, not the part's points and not one point.

    Developer note: mutation testing showed every test checked only ``correct``, so a grader
    that gave full or partial points to a wrong answer still passed.
    """
    wrong_choice = grade_leaf(
        PartSpec.model_validate(CHOICE), ANSWER.validate_python(choice("a", 0))
    )
    wrong_final = grade_leaf(
        PartSpec.model_validate(NUMBER), ANSWER.validate_python(final("b", "20"))
    )
    assert (wrong_choice.correct, wrong_choice.earned) == (False, 0.0)
    assert (wrong_final.correct, wrong_final.earned) == (False, 0.0)


def test_a_choice_index_one_past_the_options_is_an_error() -> None:
    """``chosen_index == len(options)`` names no option, so it is refused like any other."""
    part = PartSpec.model_validate(CHOICE)
    with pytest.raises(GradingError) as raised:
        grade_leaf(part, ANSWER.validate_python(choice("a", len(CHOICE["options"]))))
    assert raised.value.problem.code is GradingErrorCode.CHOICE_OUT_OF_RANGE


def test_a_rubric_exactly_at_the_pass_mark_passes() -> None:
    """Earning exactly half the part's points is a pass; the boundary is inclusive."""
    halves = [
        {"id": "first", "text": "First half", "points": 2},
        {"id": "second", "text": "Second half", "points": 2},
    ]
    part = PartSpec.model_validate({**RUBRIC, "rubric": halves})
    result = grade_leaf(part, ANSWER.validate_python(rubric("c", "first")))
    assert (result.earned, result.correct) == (2.0, True)
