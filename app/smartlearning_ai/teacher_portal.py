
"""SmartLearning Teacher Dashboard.

Uses existing Open edX OAuth and live Django grade data.
Provides question-level correct, wrong, partial and ungraded counts.

Run:
    python -m uvicorn teacher_portal:app --reload \
        --host 127.0.0.1 --port 8000
"""

import json
import logging
import math
from collections import Counter
from fractions import Fraction
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

import main as base
from teacher_statistics import check_teacher_lms_result, teacher_lms_query_slot


app = base.app
log = logging.getLogger("smartlearning.teacher")

HERE = Path(__file__).resolve().parent

START = "=== SMARTLEARNING_TEACHER_JSON_START ==="
END = "=== SMARTLEARNING_TEACHER_JSON_END ==="


# Reuse the existing Open edX OAuth callback.
original_callback = base.oauth_callback

app.router.routes[:] = [
    route
    for route in app.router.routes
    if getattr(route, "path", None) != "/auth/callback"
]


@app.get("/auth/callback", include_in_schema=False)
def callback_with_teacher_destination(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    teacher_flow = (
        request.session.get("teacher_flow") is True
    )

    course_id = request.session.get(
        "teacher_course_id"
    )

    result = original_callback(
        request,
        code=code,
        state=state,
        error=error,
    )

    if teacher_flow and isinstance(
        result, RedirectResponse
    ):
        request.session[
            "teacher_oauth_callback_ready"
        ] = True

        target = "/teacher/dashboard"

        if (
            course_id
            and base.COURSE_ID_RE.fullmatch(course_id)
        ):
            target += "?" + urlencode(
                {"course_id": course_id}
            )

        result.headers["location"] = target

    return result


@app.get("/auth/teacher/login")
def teacher_login(
    request: Request,
    course_id: str | None = None,
):
    if (
        course_id
        and not base.COURSE_ID_RE.fullmatch(course_id)
    ):
        raise HTTPException(
            400,
            "Mã khóa học không hợp lệ",
        )

    result = base.login_openedx(
        request,
        course_id=None,
    )

    request.session["teacher_flow"] = True

    if course_id:
        request.session[
            "teacher_course_id"
        ] = course_id

    return result


# Executed inside the actual Open edX LMS container.
# It reads Django models and does not modify any grades.
LMS_SCRIPT = r'''
import json
import os

from django.contrib.auth import get_user_model

from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.models import (
    CourseAccessRole,
)

from common.djangoapps.student.roles import (
    CourseInstructorRole,
    CourseStaffRole,
)

from xmodule.modulestore.django import modulestore


username = os.environ["SL_TEACHER_USERNAME"]

requested = os.environ.get(
    "SL_TEACHER_COURSE",
    "",
)

def deny_teacher_access():
    print("=== SMARTLEARNING_TEACHER_JSON_START ===")
    print(json.dumps({"error": "teacher_access_denied"}))
    print("=== SMARTLEARNING_TEACHER_JSON_END ===")
    raise SystemExit(0)


User = get_user_model()
try:
    user = User.objects.get(username=username, is_active=True)
except User.DoesNotExist:
    deny_teacher_access()

store = modulestore()


roles = CourseAccessRole.objects.filter(
    user=user,
    role__in=["instructor", "staff"],
).exclude(course_id=None)


course_ids = sorted({
    str(role.course_id)
    for role in roles
    if role.course_id
})


def allowed(key):
    return (
        CourseInstructorRole(key).has_user(user)
        or CourseStaffRole(key).has_user(user)
    )


def course_info(course_id):
    key = CourseKey.from_string(course_id)

    course = store.get_course(key)

    if course is None:
        return None

    return {
        "course_id": course_id,
        "name": str(
            getattr(course, "display_name", "")
            or course_id
        ),
    }


if not requested:
    courses = []

    for course_id in course_ids:
        key = CourseKey.from_string(course_id)

        if allowed(key):
            info = course_info(course_id)

            if info:
                courses.append(info)

    output = {
        "username": username,
        "courses": courses,
    }

else:
    if requested not in course_ids:
        deny_teacher_access()

    course_key = CourseKey.from_string(
        requested
    )

    if not allowed(course_key):
        deny_teacher_access()

    info = course_info(requested)

    if not info:
        raise ValueError("Course not found")

    from common.djangoapps.student.models import (
        CourseEnrollment,
    )

    from common.djangoapps.student.models.user import (
        AnonymousUserId,
    )

    from lms.djangoapps.courseware.models import (
        StudentModule,
    )

    from submissions.api import get_scores

    questions = {}

    # Read actual course outline.
    # Current topic grouping follows Open edX chapters.
    def visit(location, topic, chapter_id, visited):
        block_id = str(location)

        if block_id in visited:
            return

        visited.add(block_id)

        block = store.get_item(location)

        category = str(
            getattr(block, "category", "")
        )

        if category in (
            "problem",
            "openassessment",
        ):
            title = str(
                getattr(
                    block,
                    "display_name",
                    None,
                )
                or getattr(
                    block,
                    "title",
                    None,
                )
                or block_id
            )

            questions[block_id] = {
                "block_id": block_id,
                "title": title,
                "type": category,
                "topic": topic,
                "chapter_id": chapter_id,
            }

        for child in getattr(
            block,
            "children",
            (),
        ):
            visit(
                child,
                topic,
                chapter_id,
                visited,
            )

    course = store.get_course(course_key)

    for chapter_key in getattr(
        course,
        "children",
        (),
    ):
        chapter = store.get_item(
            chapter_key
        )

        if str(
            getattr(
                chapter,
                "category",
                "",
            )
        ) != "chapter":
            continue

        chapter_title = str(
            getattr(
                chapter,
                "display_name",
                "",
            )
            or "Chủ đề khác"
        )

        visit(
            chapter_key,
            chapter_title,
            str(chapter_key),
            set(),
        )

    # Include any questions not reached
    # through the normal course outline.
    for kind in (
        "problem",
        "openassessment",
    ):
        blocks = store.get_items(
            course_key,
            qualifiers={
                "category": kind,
            },
        )

        for block in blocks:
            block_id = str(
                block.location
            )

            if block_id in questions:
                continue

            title = str(
                getattr(
                    block,
                    "display_name",
                    None,
                )
                or getattr(
                    block,
                    "title",
                    None,
                )
                or block_id
            )

            questions[block_id] = {
                "block_id": block_id,
                "title": title,
                "type": kind,
                "topic": "Chưa xác định chương",
            }

    # The outline walk inserts blocks in chapter and child order. Keep
    # fallback blocks after the outline, with a stable order of their own.
    question_list = [q for q in questions.values() if "chapter_id" in q]
    question_list.extend(sorted(
        (q for q in questions.values() if "chapter_id" not in q),
        key=lambda q: (q["title"], q["block_id"]),
    ))

    # Only active enrollments.
    enrollments = list(
        CourseEnrollment.objects.filter(
            course_id=course_key,
            is_active=True,
        )
        .select_related(
            "user",
            "user__profile",
        )
        .order_by(
            "user__username"
        )
    )

    # IMPORTANT:
    # Exclude instructor/staff accounts
    # enrolled in this same course.
    course_teacher_ids = set(
        CourseAccessRole.objects.filter(
            course_id=course_key,
            role__in=[
                "instructor",
                "staff",
            ],
        ).values_list(
            "user_id",
            flat=True,
        )
    )

    students = []
    student_ids = []
    id_to_student = {}

    for enrollment in enrollments:
        student = enrollment.user

        if student.id in course_teacher_ids:
            continue

        student_ids.append(
            student.id
        )

        profile = getattr(
            student,
            "profile",
            None,
        )

        item = {
            "id": student.id,
            "username": student.username,
            "name": str(
                getattr(
                    profile,
                    "name",
                    "",
                )
                or student.username
            ),
            "scores": {},
        }

        students.append(item)

        id_to_student[
            student.id
        ] = item

    # Read graded problem results.
    # A missing grade is NOT automatically 0.
    records = StudentModule.objects.filter(
        course_id=course_key,
        student_id__in=student_ids,
        module_type="problem",
    ).order_by("modified")

    for record in records:
        block_id = str(
            record.module_state_key
        )

        student = id_to_student.get(
            record.student_id
        )

        if student is None:
            continue

        student["scores"][block_id] = {
            "earned": record.grade,
            "possible": record.max_grade,
            "attempt_record": True,
        }

    # Read ORA scores.
    for user_id, anon_id in (
        AnonymousUserId.objects.filter(
            course_id=course_key,
            user_id__in=student_ids,
        ).values_list(
            "user_id",
            "anonymous_user_id",
        )
    ):
        student = id_to_student.get(
            user_id
        )

        if not student:
            continue

        entries = get_scores(
            requested,
            anon_id,
        )

        for block_id, grade in entries.items():
            if isinstance(grade, dict):
                earned = grade.get(
                    "points_earned"
                )

                possible = grade.get(
                    "points_possible"
                )

            elif (
                isinstance(
                    grade,
                    (list, tuple),
                )
                and len(grade) >= 2
            ):
                earned = grade[0]
                possible = grade[1]

            else:
                continue

            student["scores"][
                str(block_id)
            ] = {
                "earned": earned,
                "possible": possible,
                "attempt_record": True,
            }

    # Render one record for every student/question.
    for student in students:
        rendered = []

        for question in question_list:
            score = student[
                "scores"
            ].get(
                question["block_id"],
                {},
            )

            earned = score.get(
                "earned"
            )

            possible = score.get(
                "possible"
            )

            graded = (
                earned is not None
                and possible is not None
            )

            rendered.append({
                **question,
                "earned": (
                    earned if graded else None
                ),
                "possible": (
                    possible if graded else None
                ),
                "has_grade": graded,
                "has_attempt_record": bool(
                    score.get(
                        "attempt_record"
                    )
                ),
            })

        student[
            "questions"
        ] = rendered

        del student["scores"]

    output = {
        **info,
        "data_source": "openedx_live",
        "students": students,
        "questions": question_list,
        "question_count": len(
            question_list
        ),
        "student_count": len(
            students
        ),
    }


print("=== SMARTLEARNING_TEACHER_JSON_START ===")
print(json.dumps(
    output,
    ensure_ascii=False,
    default=str,
))
print("=== SMARTLEARNING_TEACHER_JSON_END ===")
'''


def django_query(
    username: str,
    course_id: str = "",
) -> dict:
    if (
        course_id
        and not base.COURSE_ID_RE.fullmatch(
            course_id
        )
    ):
        raise HTTPException(
            400,
            "Mã khóa học không hợp lệ",
        )

    if os.name == "nt":
        docker = [
            "wsl.exe",
            "--exec",
            "docker",
        ]
    else:
        docker = ["docker"]

    command = docker + [
        "exec",
        "-i",
        "-e",
        f"SL_TEACHER_USERNAME={username}",
        "-e",
        f"SL_TEACHER_COURSE={course_id}",
        "smartlearning_server-lms-1",
        "bash",
        "-lc",
        (
            "cd /openedx/edx-platform && "
            "python manage.py lms shell "
            "--no-imports -c "
            "'import sys; exec(sys.stdin.read())'"
        ),
    ]

    started = time.perf_counter()

    try:
        with teacher_lms_query_slot(username):
            process = subprocess.run(
                command,
                input=LMS_SCRIPT,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                text=True,
                timeout=120,
                check=False,
            )

    except (
        OSError,
        subprocess.TimeoutExpired,
    ) as exc:
        log.exception(
            "Cannot reach Open edX LMS"
        )

        raise HTTPException(
            503,
            "Không kết nối được Open edX LMS",
        ) from exc

    elapsed = (
        time.perf_counter() - started
    )

    log.info(
        "LMS query user=%s mode=%s elapsed=%.2fs",
        username,
        "report" if course_id else "courses",
        elapsed,
    )

    if process.returncode != 0:
        log.error(
            "Django teacher script failed: %s",
            process.stderr[-3500:],
        )

        raise HTTPException(
            502,
            (
                "Open edX chưa trả được thống kê; "
                "xem Terminal FastAPI"
            ),
        )

    raw = process.stdout

    if START not in raw or END not in raw:
        raise HTTPException(
            502,
            "Không tìm được dữ liệu báo cáo từ LMS",
        )

    try:
        result = json.loads(
            raw.split(
                START,
                1,
            )[1].split(
                END,
                1,
            )[0].strip()
        )

    except ValueError as exc:
        raise HTTPException(
            502,
            "Dữ liệu Open edX không hợp lệ",
        ) from exc

    return check_teacher_lms_result(result)


# Only cache course names briefly.
# Do not cache protected grade reports.
COURSE_LIST_CACHE = {}
COURSE_LIST_TTL_SECONDS = 8


def require_teacher_session(
    request: Request,
) -> dict:
    return base.get_current_user(
        request
    )


@app.get(
    "/teacher/dashboard",
    include_in_schema=False,
)
def teacher_dashboard(
    request: Request,
    course_id: str | None = None,
):
    if (
        course_id
        and not base.COURSE_ID_RE.fullmatch(
            course_id
        )
    ):
        raise HTTPException(
            400,
            "Mã khóa học không hợp lệ",
        )

    fresh_callback = (
        request.session.pop(
            "teacher_oauth_callback_ready",
            False,
        )
        is True
    )

    if fresh_callback:
        try:
            require_teacher_session(
                request
            )
        except HTTPException:
            fresh_callback = False

    if not fresh_callback:
        target = "/auth/teacher/login"

        if course_id:
            target += "?" + urlencode({
                "course_id": course_id
            })

        response = RedirectResponse(
            target,
            status_code=302,
        )

        response.headers[
            "Cache-Control"
        ] = "no-store"

        return response

    response = FileResponse(
        HERE / "teacher_dashboard.html",
        media_type="text/html",
    )

    response.headers[
        "Cache-Control"
    ] = "no-store"

    return response


@app.get("/api/teacher/courses")
def teacher_courses(
    request: Request,
):
    user = require_teacher_session(
        request
    )

    session_id = request.session.get(
        "session_id"
    )

    cache_key = (
        session_id,
        user["username"],
    )

    entry = COURSE_LIST_CACHE.get(
        cache_key
    )

    now = time.monotonic()

    if (
        entry is not None
        and now < entry[0]
    ):
        result = entry[1]

    else:
        result = django_query(
            user["username"]
        )

        if len(COURSE_LIST_CACHE) > 64:
            COURSE_LIST_CACHE.clear()

        if result.get("courses"):
            COURSE_LIST_CACHE[
                cache_key
            ] = (
                now + COURSE_LIST_TTL_SECONDS,
                result,
            )

    if not result.get("courses"):
        raise HTTPException(
            403,
            (
                "Tài khoản không có khóa học "
                "với vai trò giảng viên"
            ),
        )

    return result


REPORT_RULES = {
    "student": {"min_questions": 3, "min_coverage": 50, "score_thresholds": [50, 65, 80]},
    "class_chapter": {"min_students": 5, "min_student_coverage": 50, "min_observation_coverage": 50},
    "student_chapter": {"min_questions": 2, "min_coverage": 50},
    "min_chapters_for_comparison": 2,
}

CLASSIFICATION_LABELS = {
    "no_graded_results": "Chưa có kết quả chấm",
    "insufficient_data": "Chưa đủ dữ liệu",
    "needs_support": "Điểm thấp, cần xem xét hỗ trợ",
    "average": "Trung bình",
    "good": "Khá",
    "strong": "Tốt",
}


def classify_student(count, total, score, rounded_score):
    rules = REPORT_RULES["student"]
    evidence = f"Có điểm ở {count}/{total} câu."
    score_display = None
    if score is None:
        code = "no_graded_results"
        reason = f"{evidence} Kiểm tra trạng thái bài và tiến độ chấm."
    elif count < rules["min_questions"] or 100 * count < rules["min_coverage"] * total:
        code = "insufficient_data"
        reason = (
            f"{evidence} Cần ít nhất {rules['min_questions']} câu có điểm "
            f"và độ phủ từ {rules['min_coverage']}%."
        )
    else:
        support, good, strong = rules["score_thresholds"]
        if score < support:
            code = "needs_support"
        elif score < good:
            code = "average"
        elif score < strong:
            code = "good"
        else:
            code = "strong"
        reason = f"{evidence} Tỷ lệ điểm trên các câu đã chấm: {rounded_score:.1f}%."

    # Preserve a numeric score for API/CSV clients and supply a display label
    # only when rounding the numeric field would cross a classification boundary.
    if score is not None:
        next_threshold = next((limit for limit in rules["score_thresholds"] if score < limit), None)
        if next_threshold is not None and rounded_score >= next_threshold:
            score_display = f"Sát dưới {next_threshold}%"
            if code != "insufficient_data":
                reason = f"{evidence} Tỷ lệ điểm trên các câu đã chấm: sát dưới {next_threshold}%."
            else:
                reason += f" Tỷ lệ điểm đã chấm: sát dưới {next_threshold}%."
    return {
        "code": code,
        "label": CLASSIFICATION_LABELS[code],
        "reason": reason,
        "score_display": score_display,
    }


def score_pair(question):
    if not question["has_grade"]:
        return None
    try:
        earned, possible = float(question["earned"]), float(question["possible"])
    except (TypeError, ValueError, OverflowError):
        return None
    if math.isfinite(earned) and math.isfinite(possible) and possible > 0:
        return earned, possible
    return None


def lowest_comparable_chapter(chapters):
    eligible = [chapter for chapter in chapters if chapter["comparison_eligible"]]
    if len(eligible) < REPORT_RULES["min_chapters_for_comparison"]:
        return None
    lowest = min(chapter["score_percent"] for chapter in eligible)
    matches = [chapter for chapter in eligible if chapter["score_percent"] == lowest]
    return matches[0] if len(matches) == 1 else None


DISTRIBUTION_BIN_COUNT = 10
DISTRIBUTION_PASS_FROM_BIN = 5


def new_distribution_scope():
    return {
        "student": {"bins": [0] * DISTRIBUTION_BIN_COUNT},
        "record": {"bins": [0] * DISTRIBUTION_BIN_COUNT},
    }


def distribution_bin(earned, possible):
    # Floor the exact ratio, then map out-of-range scores to display bins only.
    index = DISTRIBUTION_BIN_COUNT * earned // possible
    return max(0, min(DISTRIBUTION_BIN_COUNT - 1, index))


@app.get("/api/teacher/report")
def teacher_report(
    request: Request,
    course_id: str,
):
    user = require_teacher_session(
        request
    )

    if not base.COURSE_ID_RE.fullmatch(course_id):
        raise HTTPException(400, "Mã khóa học không hợp lệ")

    raw = django_query(
        user["username"],
        course_id,
    )

    questions_by_block = {q["block_id"]: q for q in raw["questions"]}
    total_questions = len(questions_by_block)

    students = []
    topic_acc = {}
    question_acc = {}

    whole_earned = 0.0
    whole_possible = 0.0

    classifications = Counter()
    chapter_acc = {}

    # Initialize question and topic aggregations.
    for question in questions_by_block.values():
        block_id = question["block_id"]
        topic = question["topic"]

        question_acc[block_id] = {
            **question,
            "graded_students": 0,
            "earned": 0.0,
            "possible": 0.0,
            "correct_count": 0,
            "wrong_count": 0,
            "partial_count": 0,
            "ungraded_count": 0,
            "unattempted_or_unknown_count": 0,
        }

        chapter_id = question.get("chapter_id")
        chapter_acc.setdefault(chapter_id, {
            "chapter_id": chapter_id, "name": topic, "question_count": 0,
            "students_with_grades": 0, "graded_observations": 0,
            "earned": 0.0, "possible": 0.0,
        })["question_count"] += 1

        topic_acc.setdefault(
            topic,
            {
                "name": topic,
                "graded_records": 0,
                "earned": 0.0,
                "possible": 0.0,
                "question_count": 0,
            },
        )[
            "question_count"
        ] += 1

    course_distribution = new_distribution_scope()
    chapter_distributions = {key: new_distribution_scope() for key in chapter_acc}
    question_distributions = {key: new_distribution_scope() for key in questions_by_block}

    for student in raw["students"]:
        earned = 0.0
        possible = 0.0
        graded_count = 0
        exact_earned = Fraction()
        exact_possible = Fraction()

        chapter_scores = {}
        exact_chapter_scores = {}
        # Match the LMS snapshot: one result per student and block.
        results = {q["block_id"]: q for q in student["questions"]}
        student_questions = []
        for key, question in results.items():
            points = score_pair(question)
            student_questions.append({
                **question,
                "has_grade": points is not None,
                "earned": points[0] if points is not None else None,
                "possible": points[1] if points is not None else None,
            })
            if points is None:
                # There may be an attempted question
                # whose grade has not yet been recorded.
                if question.get(
                    "has_attempt_record"
                ):
                    question_acc[
                        key
                    ][
                        "ungraded_count"
                    ] += 1

                else:
                    question_acc[
                        key
                    ][
                        "unattempted_or_unknown_count"
                    ] += 1

                continue

            gained, maximum = points
            # Classification is based on score.
            # It is not answer-key matching.
            if abs(
                gained - maximum
            ) <= 1e-7:
                question_acc[
                    key
                ][
                    "correct_count"
                ] += 1

            elif gained <= 1e-7:
                question_acc[
                    key
                ][
                    "wrong_count"
                ] += 1

            else:
                question_acc[
                    key
                ][
                    "partial_count"
                ] += 1

            earned += gained
            possible += maximum
            # Preserve decimal source values for the threshold comparisons.
            source_earned = question["earned"]
            source_possible = question["possible"]
            exact_gained = Fraction(str(gained if isinstance(source_earned, bool) else source_earned))
            exact_maximum = Fraction(str(maximum if isinstance(source_possible, bool) else source_possible))
            exact_earned += exact_gained
            exact_possible += exact_maximum
            graded_count += 1

            question_acc[
                key
            ][
                "graded_students"
            ] += 1

            question_acc[
                key
            ][
                "earned"
            ] += gained

            question_acc[
                key
            ][
                "possible"
            ] += maximum

            topic = question["topic"]

            topic_acc[
                topic
            ][
                "graded_records"
            ] += 1

            topic_acc[
                topic
            ][
                "earned"
            ] += gained

            topic_acc[
                topic
            ][
                "possible"
            ] += maximum

            chapter_id = questions_by_block[key].get("chapter_id")
            bin_index = distribution_bin(exact_gained, exact_maximum)
            question_scope = question_distributions[key]
            for scope in (course_distribution, chapter_distributions[chapter_id], question_scope):
                scope["record"]["bins"][bin_index] += 1
            # In a single-question scope a student can contribute only one result.
            question_scope["student"]["bins"][bin_index] += 1
            chapter_earned, chapter_possible = exact_chapter_scores.get(chapter_id, (0, 0))
            exact_chapter_scores[chapter_id] = (
                chapter_earned + exact_gained, chapter_possible + exact_maximum,
            )

            chapter = chapter_acc[chapter_id]
            chapter["graded_observations"] += 1
            chapter["earned"] += gained
            chapter["possible"] += maximum
            scores = chapter_scores.setdefault(chapter_id, {
                "earned": 0.0, "possible": 0.0, "graded_count": 0,
            })
            scores["earned"] += gained
            scores["possible"] += maximum
            scores["graded_count"] += 1

        if exact_possible:
            course_distribution["student"]["bins"][distribution_bin(exact_earned, exact_possible)] += 1
        for chapter_id, (chapter_earned, chapter_possible) in exact_chapter_scores.items():
            bins = chapter_distributions[chapter_id]["student"]["bins"]
            bins[distribution_bin(chapter_earned, chapter_possible)] += 1

        raw_score = 100 * earned / possible if possible else None
        ratio = round(raw_score, 1) if raw_score is not None else None

        coverage = (
            round(
                100 * graded_count
                / total_questions,
                1,
            )
            if total_questions
            else 0
        )

        exact_score = 100 * exact_earned / exact_possible if exact_possible else None
        classification = classify_student(graded_count, total_questions, exact_score, ratio)
        classifications[classification["code"]] += 1

        student_chapters = []
        rules = REPORT_RULES["student_chapter"]
        for chapter_id, chapter in chapter_acc.items():
            scores = chapter_scores.get(chapter_id)
            count = scores["graded_count"] if scores else 0
            if count:
                chapter["students_with_grades"] += 1
            question_count = chapter["question_count"]
            student_chapters.append({
                "chapter_id": chapter_id,
                "name": chapter["name"],
                "graded_count": count,
                "question_count": question_count,
                "score_percent": (
                    round(100 * scores["earned"] / scores["possible"], 1) if scores else None
                ),
                "comparison_eligible": (
                    chapter_id is not None
                    and count >= rules["min_questions"]
                    and 100 * count >= rules["min_coverage"] * question_count
                ),
            })

        lowest = lowest_comparable_chapter(student_chapters)
        weakness = {**lowest, "percent": lowest["score_percent"]} if lowest else None

        students.append({
            "username": student["username"],
            "name": student["name"],
            "graded_count": graded_count,
            "question_count": total_questions,
            "coverage": coverage,
            "score_percent": ratio,
            "category": classification["label"],
            "classification": classification,
            "weakest_topic": weakness,
            "chapters": student_chapters,
            "questions": student_questions,
        })

        whole_earned += earned
        whole_possible += possible

    def finish(item):
        score_percent = (
            round(
                100
                * item["earned"]
                / item["possible"],
                1,
            )
            if item["possible"]
            else None
        )

        return {
            **item,
            "score_percent": score_percent,
        }

    topics = [
        finish(topic)
        for topic in topic_acc.values()
    ]

    questions = []

    for question in question_acc.values():
        item = finish(question)

        graded_n = item[
            "graded_students"
        ]

        item["not_graded_count"] = (
            item["ungraded_count"]
            + item[
                "unattempted_or_unknown_count"
            ]
        )

        item["correct_rate"] = (
            round(
                100
                * item["correct_count"]
                / graded_n,
                1,
            )
            if graded_n
            else None
        )

        item["wrong_rate"] = (
            round(
                100
                * item["wrong_count"]
                / graded_n,
                1,
            )
            if graded_n
            else None
        )

        questions.append(item)

    class_percent = (
        round(
            100
            * whole_earned
            / whole_possible,
            1,
        )
        if whole_possible
        else None
    )

    student_count = len(students)
    rules = REPORT_RULES["class_chapter"]
    chapters = []
    for chapter in chapter_acc.values():
        slots = student_count * chapter["question_count"]
        chapters.append({
            **finish(chapter),
            "student_count": student_count,
            "total_observation_slots": slots,
            "comparison_eligible": (
                chapter["chapter_id"] is not None
                and chapter["students_with_grades"] >= rules["min_students"]
                and 100 * chapter["students_with_grades"] >= rules["min_student_coverage"] * student_count
                and 100 * chapter["graded_observations"] >= rules["min_observation_coverage"] * slots
            ),
        })

    attention_summary = {
        code: classifications[code]
        for code in ("needs_support", "insufficient_data", "no_graded_results")
    }
    insights = [
        f"{CLASSIFICATION_LABELS[code]}: {count} sinh viên."
        for code, count in attention_summary.items() if count
    ]
    lowest = lowest_comparable_chapter(chapters)
    if lowest:
        lowest_label = lowest["name"]
        if sum(chapter["name"] == lowest_label for chapter in chapters) > 1:
            outline_chapters = [chapter for chapter in chapters if chapter["chapter_id"] is not None]
            position = next(
                index for index, chapter in enumerate(outline_chapters, 1)
                if chapter["chapter_id"] == lowest["chapter_id"]
            )
            lowest_label = f"{lowest_label} (mục {position} trong báo cáo)"
        insights.append(
            f"Trong các chương đủ dữ liệu, {lowest_label} có tỷ lệ điểm thấp nhất "
            f"({lowest['score_percent']}%; {lowest['students_with_grades']}/{student_count} "
            f"sinh viên có điểm; {lowest['graded_observations']}/"
            f"{lowest['total_observation_slots']} kết quả đã chấm)."
        )
    elif (
        sum(chapter["comparison_eligible"] for chapter in chapters)
        < REPORT_RULES["min_chapters_for_comparison"]
    ):
        insights.append("Chưa có hai chương đủ dữ liệu để so sánh.")
    else:
        insights.append("Nhiều chương đủ dữ liệu có cùng tỷ lệ điểm thấp nhất.")

    return {
        "course_id": raw["course_id"],
        "course_name": raw["name"],
        "data_source": "openedx_live",
        "student_count": student_count,
        "question_count": total_questions,
        "students_without_grade": attention_summary["no_graded_results"],
        "students_attention": attention_summary["needs_support"],
        "class_score_percent": class_percent,
        "scope": {"type": "course", "time_basis": "current_snapshot", "time_filter": None},
        "rules": REPORT_RULES,
        "classification_labels": CLASSIFICATION_LABELS,
        "attention_summary": attention_summary,
        "metrics": {
            "class_score": {
                "earned_points": whole_earned,
                "possible_points": whole_possible,
                "graded_observations": sum(q["graded_students"] for q in questions),
                "total_observation_slots": student_count * total_questions,
                "students_with_grades": student_count - attention_summary["no_graded_results"],
                "student_count": student_count,
            },
        },
        "chapters": chapters,
        "distribution": {
            "pass_from_bin": DISTRIBUTION_PASS_FROM_BIN,
            "course": course_distribution,
            "chapters": [
                {"chapter_id": chapter_id, **scope}
                for chapter_id, scope in chapter_distributions.items()
            ],
            "questions": question_distributions,
        },
        "students": students,
        "topics": topics,
        "questions": questions,
        "answer_summary": {
            "graded": sum(
                q["graded_students"]
                for q in questions
            ),
            "correct": sum(
                q["correct_count"]
                for q in questions
            ),
            "wrong": sum(
                q["wrong_count"]
                for q in questions
            ),
            "partial": sum(
                q["partial_count"]
                for q in questions
            ),
            "not_graded": sum(
                q["not_graded_count"]
                for q in questions
            ),
        },
        "insights": insights,
        "note": (
            "Tỷ lệ điểm chỉ tính trên câu đã "
            "có điểm, không phải điểm tổng kết "
            "chính thức của Gradebook. "
            "Phân bố theo mức điểm tối đa, điểm 0 và điểm một phần. "
            "Chưa có điểm ORA không có nghĩa "
            "là chưa nộp; trạng thái chưa nộp "
            "không được suy đoán."
        ),
    }


# SERVER_TEACHER_ROUTE_PRIORITY
_teacher_routes = [r for r in app.router.routes if getattr(getattr(r, "endpoint", None), "__module__", "") == __name__]
app.router.routes[:] = _teacher_routes + [r for r in app.router.routes if r not in _teacher_routes]
