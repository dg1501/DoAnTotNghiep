
"""
SmartLearning - Teacher Statistics
Open edX Tutor 22.0.2

Chuc nang:
1. Lay cac khoa hoc do giang vien phu trach
2. Lay sinh vien dang ghi danh
3. Doc diem trac nghiem va tu luan
4. Tong hop diem hoc tap tren thang 10
5. Kiem tra quyen Instructor/Staff trong LMS

Khong sua du lieu Open edX.
"""

import json
import os
import re
import subprocess

from fastapi import APIRouter, Depends, HTTPException


# ==================================================
# 1. CAU HINH
# ==================================================

LMS_CONTAINER = "tutor_local-lms-1"

COURSE_ID_RE = re.compile(
    r"^course-v1:[^/?#&\s]+$"
)

START_MARKER = "===== TEACHER_STATS_START ====="
END_MARKER = "===== TEACHER_STATS_END ====="


# ==================================================
# 2. SCRIPT CHAY TRONG DJANGO LMS
# ==================================================

LMS_TEACHER_SCRIPT = r"""
import os
import json

from django.contrib.auth import get_user_model

from opaque_keys.edx.keys import CourseKey
from xmodule.modulestore.django import modulestore

from common.djangoapps.student.models import CourseAccessRole
from common.djangoapps.student.models.course_enrollment import CourseEnrollment
from common.djangoapps.student.models.user import AnonymousUserId

from lms.djangoapps.courseware.models import StudentModule
from submissions.api import get_scores


username = os.environ["SL_TEACHER_USERNAME"]
mode = os.environ["SL_TEACHER_MODE"]
course_id = os.environ.get("SL_TEACHER_COURSE_ID", "")

User = get_user_model()
teacher = User.objects.get(username=username)

if not teacher.is_active:
    raise PermissionError("Tai khoan khong hoat dong")

store = modulestore()

TEACHER_ROLES = ("instructor", "staff")


# ==================================================
# 3. CAC HAM HO TRO
# ==================================================

def get_teacher_course_ids():

    # KHONG dung course_id__isnull voi CourseKey
    roles = CourseAccessRole.objects.filter(
        user=teacher,
        role__in=TEACHER_ROLES
    ).values_list("course_id", flat=True)

    course_ids = set()

    for key in roles:

        if not key:
            continue

        key_string = str(key)

        if not key_string.startswith("course-v1:"):
            continue

        course_ids.add(key_string)

    return sorted(course_ids)


def has_teacher_permission(course_key):

    return CourseAccessRole.objects.filter(
        user=teacher,
        course_id=course_key,
        role__in=TEACHER_ROLES
    ).exists()


def get_course_name(course_key):

    course = store.get_course(course_key)

    if course is None:
        return None

    return str(
        getattr(course, "display_name", "")
        or course_key
    )


def get_staff_ids(course_key):

    return set(
        CourseAccessRole.objects.filter(
            course_id=course_key,
            role__in=TEACHER_ROLES
        ).values_list(
            "user_id",
            flat=True
        )
    )


def get_student_enrollments(course_key):

    staff_ids = get_staff_ids(course_key)

    enrollments = (
        CourseEnrollment.objects.filter(
            course_id=course_key,
            is_active=True
        )
        .exclude(user_id__in=staff_ids)
        .select_related("user")
        .order_by("user__username")
    )

    return list(enrollments)


def get_course_blocks(course_key):

    blocks = []

    for block_type in ("problem", "openassessment"):

        items = store.get_items(
            course_key,
            qualifiers={"category": block_type}
        )

        for item in items:

            blocks.append({
                "block_id": str(item.location),
                "title": str(
                    getattr(item, "display_name", "")
                    or item.location
                ),
                "type": block_type
            })

    return blocks


def get_problem_scores(student, course_key):

    scores = {}

    modules = StudentModule.objects.filter(
        student=student,
        course_id=course_key,
        module_type="problem"
    )

    for module in modules:

        scores[str(module.module_state_key)] = {
            "earned": module.grade,
            "possible": module.max_grade
        }

    return scores


def get_ora_scores(student, course_key):

    results = {}

    anonymous_ids = AnonymousUserId.objects.filter(
        user=student,
        course_id=course_key
    ).values_list(
        "anonymous_user_id",
        flat=True
    )

    for anonymous_id in anonymous_ids:

        scores = get_scores(
            str(course_key),
            anonymous_id
        )

        for block_id, score in scores.items():

            earned = None
            possible = None

            if isinstance(score, dict):

                earned = score.get("points_earned")
                possible = score.get("points_possible")

            elif isinstance(score, (tuple, list)):

                if len(score) >= 2:
                    earned = score[0]
                    possible = score[1]

            results[str(block_id)] = {
                "earned": earned,
                "possible": possible
            }

    return results


# ==================================================
# 4. TINH KET QUA TUNG SINH VIEN
# ==================================================

def calculate_student_result(
    student,
    course_key,
    blocks
):

    problem_scores = get_problem_scores(
        student,
        course_key
    )

    ora_scores = get_ora_scores(
        student,
        course_key
    )

    questions = []

    total_earned = 0.0
    total_possible = 0.0
    graded_count = 0

    for block in blocks:

        block_id = block["block_id"]
        block_type = block["type"]

        if block_type == "problem":

            score = problem_scores.get(
                block_id, {}
            )

        else:

            score = ora_scores.get(
                block_id, {}
            )

        earned = score.get("earned")
        possible = score.get("possible")

        is_graded = (
            earned is not None
            and possible is not None
        )

        score_percent = None

        if is_graded:

            earned = float(earned)
            possible = float(possible)

            graded_count += 1

            if possible > 0:

                total_earned += earned
                total_possible += possible

                score_percent = round(
                    earned / possible * 100,
                    2
                )

        questions.append({
            "block_id": block_id,
            "title": block["title"],
            "type": block_type,
            "earned": earned,
            "possible": possible,
            "score_percent": score_percent,
            "status": (
                "graded"
                if is_graded
                else "not_graded"
            )
        })

    average_score = None

    if total_possible > 0:

        average_score = round(
            total_earned / total_possible * 10,
            2
        )

    return {
        "student_id": student.id,
        "username": student.username,
        "full_name": student.get_full_name(),
        "graded_questions": graded_count,
        "total_questions": len(blocks),
        "earned": round(total_earned, 2),
        "possible": round(total_possible, 2),
        "average_score": average_score,
        "questions": questions
    }


# ==================================================
# 5. DANH SACH KHOA HOC GIANG VIEN
# ==================================================

if mode == "courses":

    courses = []

    course_ids = get_teacher_course_ids()

    for cid in course_ids:

        course_key = CourseKey.from_string(cid)

        course_name = get_course_name(
            course_key
        )

        if course_name is None:
            continue

        staff_ids = get_staff_ids(course_key)

        student_count = (
            CourseEnrollment.objects.filter(
                course_id=course_key,
                is_active=True
            )
            .exclude(user_id__in=staff_ids)
            .count()
        )

        courses.append({
            "course_id": cid,
            "course_name": course_name,
            "student_count": student_count
        })

    result = {
        "username": username,
        "total_courses": len(courses),
        "courses": courses
    }


# ==================================================
# 6. THONG KE CHI TIET KHOA HOC
# ==================================================

elif mode == "statistics":

    course_key = CourseKey.from_string(
        course_id
    )

    if not has_teacher_permission(course_key):

        raise PermissionError(
            "Giang vien khong co quyen xem khoa hoc"
        )

    course_name = get_course_name(
        course_key
    )

    if course_name is None:

        raise ValueError(
            "Khong tim thay khoa hoc"
        )

    enrollments = get_student_enrollments(
        course_key
    )

    blocks = get_course_blocks(
        course_key
    )

    students = []

    for enrollment in enrollments:

        student = enrollment.user

        student_result = calculate_student_result(
            student,
            course_key,
            blocks
        )

        students.append(student_result)

    valid_averages = [
        item["average_score"]
        for item in students
        if item["average_score"] is not None
    ]

    course_average = None

    if valid_averages:

        course_average = round(
            sum(valid_averages) / len(valid_averages),
            2
        )

    result = {
        "course_id": course_id,
        "course_name": course_name,
        "teacher": username,
        "total_students": len(students),
        "total_questions": len(blocks),
        "course_average": course_average,
        "students": students
    }

else:

    raise ValueError(
        "Che do thong ke khong hop le"
    )


# ==================================================
# 7. XUAT JSON
# ==================================================

print("===== TEACHER_STATS_START =====")

print(
    json.dumps(
        result,
        ensure_ascii=False,
        default=str
    )
)

print("===== TEACHER_STATS_END =====")
"""


# ==================================================
# 8. GOI LMS QUA WSL2 VA DOCKER
# ==================================================

def execute_teacher_query(
    username: str,
    mode: str,
    course_id: str = ""
):

    if os.name != "nt":

        raise HTTPException(
            status_code=503,
            detail="Backend duoc cau hinh cho Windows WSL2"
        )

    if mode not in ("courses", "statistics"):

        raise HTTPException(
            status_code=400,
            detail="Che do thong ke khong hop le"
        )

    command = [
        "wsl.exe",
        "--exec",
        "docker",
        "exec",
        "-i",
        "-e",
        f"SL_TEACHER_USERNAME={username}",
        "-e",
        f"SL_TEACHER_MODE={mode}",
        "-e",
        f"SL_TEACHER_COURSE_ID={course_id}",
        LMS_CONTAINER,
        "bash",
        "-lc",
        (
            "cd /openedx/edx-platform && "
            "python manage.py lms shell "
            "-c 'import sys; exec(sys.stdin.read())'"
        )
    ]

    try:

        process = subprocess.run(
            command,
            input=LMS_TEACHER_SCRIPT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=180,
            check=False
        )

    except subprocess.TimeoutExpired as exc:

        raise HTTPException(
            status_code=504,
            detail="Open edX phan hoi qua cham"
        ) from exc

    except OSError as exc:

        raise HTTPException(
            status_code=503,
            detail="Khong ket noi duoc WSL2 Docker"
        ) from exc

    if process.returncode != 0:

        print(
            "\n========== TEACHER LMS ERROR ==========",
            flush=True
        )

        print(
            process.stderr[-8000:],
            flush=True
        )

        print(
            "========== END LMS ERROR ==========\n",
            flush=True
        )

        raise HTTPException(
            status_code=502,
            detail="LMS khong tra duoc thong ke"
        )

    output = process.stdout

    if (
        START_MARKER not in output
        or END_MARKER not in output
    ):

        print(
            "TEACHER LMS OUTPUT:",
            output[-3000:],
            flush=True
        )

        raise HTTPException(
            status_code=502,
            detail="Khong tim thay JSON thong ke tu LMS"
        )

    json_text = (
        output.split(START_MARKER, 1)[1]
        .split(END_MARKER, 1)[0]
        .strip()
    )

    try:

        return json.loads(json_text)

    except json.JSONDecodeError as exc:

        raise HTTPException(
            status_code=502,
            detail="Du lieu JSON thong ke khong hop le"
        ) from exc


# ==================================================
# 9. FASTAPI ROUTER
# ==================================================

def make_teacher_router(get_current_user):

    router = APIRouter(
        prefix="/api/teacher",
        tags=["Teacher Statistics"]
    )

    @router.get("/courses")
    def teacher_courses(
        user=Depends(get_current_user)
    ):

        return execute_teacher_query(
            username=user["username"],
            mode="courses"
        )

    @router.get("/courses/{course_id}/statistics")
    def teacher_statistics(
        course_id: str,
        user=Depends(get_current_user)
    ):

        if not COURSE_ID_RE.fullmatch(course_id):

            raise HTTPException(
                status_code=400,
                detail="Ma khoa hoc khong hop le"
            )

        return execute_teacher_query(
            username=user["username"],
            mode="statistics",
            course_id=course_id
        )

    return router
