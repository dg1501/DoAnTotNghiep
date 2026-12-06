
"""
SmartLearning - Learning Scope

Chuc nang:
- Danh gia toan khoa hoc
- Danh gia theo chuong
- Tong hop diem so
- Tong hop nang luc theo chu de

Khong ket noi Gemini, n8n hoac database.
Khong thay doi ket qua cham diem Open edX.
"""

from collections import defaultdict
from typing import Any


def to_number(value):
    if value is None or value == "":
        return None

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def get_question_chapter(question, chapter_mapping=None):
    """
    Tra ve chapter_id cua cau hoi.

    Uu tien metadata da duoc xac minh.
    Khong suy doan chuong tu ten cau hoi.
    """

    chapter_id = question.get("chapter_id")

    if chapter_id is not None and str(chapter_id).strip():
        return str(chapter_id).strip()

    question_id = str(
        question.get("question_id") or ""
    ).strip()

    if chapter_mapping and question_id in chapter_mapping:
        return str(chapter_mapping[question_id])

    return None


def filter_questions(
    questions,
    scope="course",
    chapter_id=None,
    chapter_mapping=None,
):
    """
    Loc cau hoi theo pham vi.

    scope:
        course  - Toan khoa hoc
        chapter - Mot chuong

    Ket qua bao gom danh sach cau hoi va
    so cau chua duoc anh xa chuong.
    """

    if scope not in ("course", "chapter"):
        raise ValueError(
            "Pham vi chi duoc la course hoac chapter."
        )

    if scope == "chapter" and not chapter_id:
        raise ValueError(
            "Can cung cap chapter_id khi chon chuong."
        )

    selected = []
    unmapped = []

    for question in questions:
        if not isinstance(question, dict):
            continue

        current_chapter = get_question_chapter(
            question,
            chapter_mapping,
        )

        if scope == "course":
            selected.append(dict(question))
            continue

        if current_chapter is None:
            unmapped.append(
                str(question.get("question_id") or "")
            )
            continue

        if current_chapter == str(chapter_id):
            selected.append(dict(question))

    return {
        "questions": selected,
        "unmapped_question_ids": unmapped,
        "scope": scope,
        "chapter_id": (
            str(chapter_id)
            if scope == "chapter"
            else None
        ),
    }


def summarize_questions(questions):
    """
    Tong hop diem tren cac cau da lam.

    Cau chua lam:
    - Khong tinh vao diem trung binh
    - Van tinh vao so cau tong cong
    """

    total = len(questions)
    attempted = 0
    graded = 0
    earned = 0.0
    possible = 0.0

    for question in questions:
        if not question.get("attempted", False):
            continue

        attempted += 1

        current_earned = to_number(
            question.get("earned")
        )

        current_possible = to_number(
            question.get("possible")
        )

        if (
            current_earned is None
            or current_possible is None
            or current_possible <= 0
        ):
            continue

        graded += 1
        earned += current_earned
        possible += current_possible

    completion_percent = (
        round(attempted / total * 100, 2)
        if total > 0
        else 0.0
    )

    score_percent = (
        round(earned / possible * 100, 2)
        if possible > 0
        else None
    )

    return {
        "total_questions": total,
        "attempted_questions": attempted,
        "graded_questions": graded,
        "not_attempted_questions": total - attempted,
        "attempted_not_graded": attempted - graded,
        "earned_on_attempted": round(earned, 4),
        "possible_on_attempted": round(possible, 4),
        "completion_percent": completion_percent,
        "score_percent": score_percent,
    }


def summarize_topics(questions):
    """
    Tong hop du lieu theo chu de va do kho.

    Chi tinh diem khi da co ket qua cham.
    """

    groups = defaultdict(list)

    for question in questions:
        topic = str(
            question.get("topic") or "Chưa phân loại"
        ).strip()

        groups[topic].append(question)

    result = []

    for topic in sorted(groups):
        topic_questions = groups[topic]

        summary = summarize_questions(
            topic_questions
        )

        difficulties = defaultdict(list)

        for question in topic_questions:
            difficulty = str(
                question.get("difficulty")
                or "Chưa phân loại"
            )

            difficulties[difficulty].append(question)

        difficulty_summary = {}

        for difficulty in sorted(difficulties):
            difficulty_summary[difficulty] = (
                summarize_questions(
                    difficulties[difficulty]
                )
            )

        result.append({
            "topic": topic,
            **summary,
            "difficulties": difficulty_summary,
        })

    return result


def prepare_scoped_student_data(
    student_data: dict[str, Any],
    scope="course",
    chapter_id=None,
    chapter_mapping=None,
):
    """
    Tao student_data dung pham vi de gui AI.

    Khong tu dong goi Gemini.
    """

    questions = student_data.get("questions", [])

    if not isinstance(questions, list):
        raise ValueError(
            "student_data.questions phai la danh sach."
        )

    filtered = filter_questions(
        questions,
        scope=scope,
        chapter_id=chapter_id,
        chapter_mapping=chapter_mapping,
    )

    selected = filtered["questions"]

    if scope == "chapter":
        # Khong duoc danh gia chuong khi van con
        # cau hoi khong ro thuoc chuong nao.
        # Neu khong, thong ke de bi thieu du lieu.
        if filtered["unmapped_question_ids"]:
            raise ValueError(
                "Chua anh xa day du cau hoi vao chuong. "
                "Can bo sung metadata chapter_id."
            )

        if not selected:
            raise ValueError(
                "Khong tim thay cau hoi trong chuong da chon."
            )

    summary = summarize_questions(selected)

    result = {
        **student_data,
        **summary,
        "questions": selected,
        "scope": scope,
        "chapter_id": filtered["chapter_id"],
        "topic_summary": summarize_topics(selected),
    }

    # Khong giu diem tong khoa hoc trong mot
    # ban danh gia theo chuong, vi co the
    # khien AI hieu nham pham vi.
    if scope == "chapter":
        result["course_grade"] = None

    return result


if __name__ == "__main__":
    print(
        "SmartLearning learning_scope module is ready."
    )
