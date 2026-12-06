from student_v3_bridge import build_course_evidence


def test_course_evidence_keeps_zero_missing_invalid_and_unassigned_separate():
    data = {
        "questions": [
            {"question_type": "problem", "block_id": "zero", "question_title": "Điểm 0",
             "chapter_id": "ch1", "earned": 0, "possible": 10, "grading_status": "da_co_diem"},
            {"question_type": "problem", "block_id": "missing", "question_title": "Chưa có điểm",
             "chapter_id": "ch1", "earned": None, "possible": 10, "grading_status": "chua_co_diem"},
            {"question_type": "problem", "block_id": "invalid", "question_title": "Điểm tối đa 0",
             "chapter_id": "ch2", "earned": 2, "possible": 0, "grading_status": "da_co_diem"},
            {"question_type": "problem", "block_id": "unassigned", "question_title": "Chưa gắn chương",
             "chapter_id": None, "earned": 6, "possible": 10, "grading_status": "da_co_diem"},
            {"question_type": "openassessment", "block_id": "ora", "earned": 10, "possible": 10},
        ],
        "chapters": [{"chapter_id": "ch1", "chapter_name": "Chương 1"},
                     {"chapter_id": "ch2", "chapter_name": "Chương 2"},
                     {"chapter_id": "ch3", "chapter_name": "Chương rỗng"}],
    }
    items = [{"block_id": "ora", "chapter_id": "ch2", "status": "insufficient_evidence"}]

    result = build_course_evidence(data, items, "Ôn lại câu chưa đạt.")

    assert result["auto_graded"] == {
        "total": 4, "observed": 2, "unobserved": 1, "invalid_possible": 1,
        "earned": 6, "possible": 20, "advice": "Ôn lại câu chưa đạt.",
        "items": result["auto_graded"]["items"],
    }
    assert result["auto_graded"]["items"][0]["earned"] == 0
    chapters = {chapter["chapter_id"]: chapter for chapter in result["chapters"]}
    assert chapters["ch1"]["auto_graded"] == {
        "total": 2, "observed": 1, "unobserved": 1, "invalid_possible": 0,
        "earned": 0, "possible": 10,
    }
    assert chapters["ch2"]["auto_graded"]["invalid_possible"] == 1
    assert chapters["ch2"]["ora"]["insufficient_evidence"] == 1
    assert chapters["ch3"]["auto_graded"]["total"] == 0
    assert result["unassigned"]["auto_graded_observed"] == 1


def test_empty_course_evidence_returns_zero_observations_without_division():
    result = build_course_evidence({"questions": [], "chapters": []}, [], "Chưa đủ dữ liệu.")

    assert result["scope"] == "course"
    assert result["auto_graded"]["total"] == 0
    assert result["auto_graded"]["observed"] == 0
    assert result["auto_graded"]["earned"] == 0
    assert result["auto_graded"]["possible"] == 0
    assert result["chapters"] == []
