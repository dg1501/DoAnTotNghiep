import pytest

from learning_scope import prepare_scoped_student_data, summarize_questions


def test_course_summary_distinguishes_zero_missing_and_unattempted_scores():
    questions = [
        {"attempted": True, "earned": 0, "possible": 2},
        {"attempted": True, "earned": "3", "possible": "4"},
        {"attempted": True, "earned": None, "possible": 4},
        {"attempted": True, "earned": 0, "possible": 0},
        {"attempted": False, "earned": 9, "possible": 9},
    ]

    summary = summarize_questions(questions)

    assert summary == {
        "total_questions": 5,
        "attempted_questions": 4,
        "graded_questions": 2,
        "not_attempted_questions": 1,
        "attempted_not_graded": 2,
        "earned_on_attempted": 3.0,
        "possible_on_attempted": 6.0,
        "completion_percent": 80.0,
        "score_percent": 50.0,
    }


def test_empty_course_has_zero_completion_and_no_score():
    result = prepare_scoped_student_data({"questions": []})

    assert result["scope"] == "course"
    assert result["completion_percent"] == 0
    assert result["score_percent"] is None
    assert result["topic_summary"] == []


def test_chapter_uses_explicit_metadata_before_fallback_mapping():
    data = {"course_grade": 95, "questions": [
        {"question_id": "q1", "chapter_id": "ch1", "topic": "Logic",
         "difficulty": "easy", "attempted": True, "earned": 2, "possible": 2},
        {"question_id": "q2", "topic": "Logic", "difficulty": "hard"},
        {"question_id": "q3", "chapter_id": "ch2"},
    ]}

    result = prepare_scoped_student_data(
        data, scope="chapter", chapter_id="ch1", chapter_mapping={"q1": "ch2", "q2": "ch1"}
    )

    assert [question["question_id"] for question in result["questions"]] == ["q1", "q2"]
    assert result["course_grade"] is None
    assert data["course_grade"] == 95
    assert result["chapter_id"] == "ch1"
    topic, = result["topic_summary"]
    assert topic["topic"] == "Logic"
    assert topic["difficulties"]["easy"]["score_percent"] == 100
    assert topic["difficulties"]["hard"]["score_percent"] is None


@pytest.mark.parametrize(("scope", "chapter_id", "questions", "message"), [
    ("lesson", None, [], "Pham vi"),
    ("chapter", None, [], "chapter_id"),
    ("chapter", "ch1", [{"question_id": "q1"}], "Chua anh xa"),
    ("chapter", "ch1", [{"chapter_id": "ch2"}], "Khong tim thay"),
    ("course", None, {}, "phai la danh sach"),
])
def test_invalid_learning_scope_is_rejected(scope, chapter_id, questions, message):
    with pytest.raises(ValueError, match=message):
        prepare_scoped_student_data({"questions": questions}, scope=scope, chapter_id=chapter_id)
