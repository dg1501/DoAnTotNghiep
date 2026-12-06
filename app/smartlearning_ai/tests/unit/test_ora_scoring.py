import pytest

from smartlearning_ora_api import RubricCriterion, RubricOption, validate_and_score


@pytest.fixture
def rubric():
    return [
        RubricCriterion(name="accuracy", label="Accuracy", options=[
            RubricOption(name="incorrect", label="Incorrect", points=0),
            RubricOption(name="correct", label="Correct", points=2.5),
        ]),
        RubricCriterion(name="explanation", options=[
            RubricOption(name="missing", points=0),
            RubricOption(name="clear", points=1),
        ]),
    ]


def test_points_come_from_rubric_and_zero_is_a_valid_grade(rubric):
    result = validate_and_score({"criteria": [
        {"name": "explanation", "selected_option": "missing", "points": 100},
        {"name": "unknown", "selected_option": "clear", "points": 100},
        {"name": "accuracy", "selected_option": "correct", "points": 100},
    ]}, rubric)

    assert result["score_complete"] is True
    assert result["suggested_total"] == 2.5
    assert result["maximum_total"] == 3.5
    assert [(row["name"], row["points"]) for row in result["criteria"]] == [
        ("accuracy", 2.5), ("explanation", 0),
    ]
    assert result["grading_mode"] == "teacher_approval_required"
    assert result["saved_to_openedx"] is False


@pytest.mark.parametrize("criteria", [
    [],
    {"accuracy": "correct"},
    ["invalid", {"name": "accuracy", "selected_option": "unknown"}],
    [{"name": "accuracy", "selected_option": "correct"}],
], ids=["missing", "wrong-type", "unknown-option", "partial-score"])
def test_incomplete_provider_result_has_no_suggested_total(rubric, criteria):
    result = validate_and_score({"criteria": criteria}, rubric)

    assert result["score_complete"] is False
    assert result["suggested_total"] is None
    assert result["maximum_total"] == 3.5
    assert result["criteria"][1]["selected_option"] is None
    assert result["criteria"][1]["points"] is None


def test_feedback_accepts_only_strings_and_limits_list_length(rubric):
    ideas = [str(index) for index in range(25)]
    result = validate_and_score({
        "correct_ideas": [False, {}, *ideas],
        "suggestions": "wrong shape",
    }, rubric)

    assert result["correct_ideas"] == ideas[:20]
    assert result["suggestions"] == []
