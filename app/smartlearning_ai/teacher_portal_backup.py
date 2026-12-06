"""SmartLearning teacher dashboard: existing Open edX OAuth + live Django data.

Run from smartlearning_ai:
    python -m uvicorn teacher_portal:app --host 127.0.0.1 --port 8000 --reload

This imports the original `main.py` without modifying it. The teacher OAuth
flow reuses the already-registered /auth/callback redirect URI.
"""

import json
import logging
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlencode

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse

import main as base

app = base.app
log = logging.getLogger("smartlearning.teacher")
HERE = Path(__file__).resolve().parent
START = "=== SMARTLEARNING_TEACHER_JSON_START ==="
END = "=== SMARTLEARNING_TEACHER_JSON_END ==="

# Avoid changing Open edX OAuth application settings. The existing callback
# uses the redirect URI registered for the student SmartLearning application.
original_callback = base.oauth_callback
app.router.routes[:] = [
    route for route in app.router.routes
    if getattr(route, "path", None) != "/auth/callback"
]


@app.get("/auth/callback", include_in_schema=False)
def callback_with_teacher_destination(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    teacher_flow = request.session.get("teacher_flow") is True
    course_id = request.session.get("teacher_course_id")
    result = original_callback(request, code=code, state=state, error=error)
    if teacher_flow and isinstance(result, RedirectResponse):
        # The user has just completed Open edX OAuth. Permit exactly one
        # dashboard page load from this callback; ordinary future visits
        # must re-check the Open edX identity instead of trusting a stale
        # SmartLearning session left by a different account.
        request.session["teacher_oauth_callback_ready"] = True
        target = "/teacher/dashboard"
        if course_id and base.COURSE_ID_RE.fullmatch(course_id):
            target += "?" + urlencode({"course_id": course_id})
        result.headers["location"] = target
    return result


@app.get("/auth/teacher/login")
def teacher_login(request: Request, course_id: str | None = None):
    if course_id and not base.COURSE_ID_RE.fullmatch(course_id):
        raise HTTPException(400, "Mã khóa học không hợp lệ")
    result = base.login_openedx(request, course_id=None)
    request.session["teacher_flow"] = True
    if course_id:
        request.session["teacher_course_id"] = course_id
    return result


# Runs INSIDE the actual LMS container: Django permissions + grade records.
# No fabricated grades, no direct database credentials, no changing records.
LMS_SCRIPT = r'''
import json
import os
import re
from django.contrib.auth import get_user_model
from opaque_keys.edx.keys import CourseKey
from common.djangoapps.student.models import CourseAccessRole
from common.djangoapps.student.roles import CourseInstructorRole, CourseStaffRole
from xmodule.modulestore.django import modulestore

username = os.environ['SL_TEACHER_USERNAME']
requested = os.environ.get('SL_TEACHER_COURSE', '')
user = get_user_model().objects.get(username=username, is_active=True)
store = modulestore()

roles = CourseAccessRole.objects.filter(
    user=user, role__in=['instructor', 'staff']
).exclude(course_id=None)
course_ids = sorted({str(role.course_id) for role in roles if role.course_id})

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
        'course_id': course_id,
        'name': str(getattr(course, 'display_name', '') or course_id),
    }

if not requested:
    courses = []
    for course_id in course_ids:
        key = CourseKey.from_string(course_id)
        if allowed(key):
            info = course_info(course_id)
            if info:
                courses.append(info)
    output = {'username': username, 'courses': courses}
else:
    if requested not in course_ids:
        raise PermissionError('Teacher has no role for this course')
    course_key = CourseKey.from_string(requested)
    if not allowed(course_key):
        raise PermissionError('Teacher cannot access this course')
    info = course_info(requested)
    if not info:
        raise ValueError('Course not found')

    # Heavy grade/ORA imports are needed only for a selected course.
    from common.djangoapps.student.models import CourseEnrollment
    from common.djangoapps.student.models.user import AnonymousUserId
    from lms.djangoapps.courseware.models import StudentModule
    from submissions.api import get_scores

    # Topic mapping from the Open edX COURSE OUTLINE, not an invented label.
    topic_by_block = {}
    questions = {}

    def visit(location, topic, visited):
        block_id = str(location)
        if block_id in visited:
            return
        visited.add(block_id)
        block = store.get_item(location)
        category = str(getattr(block, 'category', ''))
        if category in ('problem', 'openassessment'):
            title = str(
                getattr(block, 'display_name', None)
                or getattr(block, 'title', None)
                or block_id
            )
            questions[block_id] = {
                'block_id': block_id,
                'title': title,
                'type': category,
                'topic': topic,
            }
            topic_by_block[block_id] = topic
        for child in getattr(block, 'children', ()):
            visit(child, topic, visited)

    course = store.get_course(course_key)
    for chapter_key in getattr(course, 'children', ()):
        chapter = store.get_item(chapter_key)
        if str(getattr(chapter, 'category', '')) != 'chapter':
            continue
        chapter_title = str(getattr(chapter, 'display_name', '') or 'Chủ đề khác')
        visit(chapter_key, chapter_title, set())

    # If course graph contains some non-chapter questions, include them too.
    for kind in ('problem', 'openassessment'):
        for block in store.get_items(course_key, qualifiers={'category': kind}):
            block_id = str(block.location)
            if block_id not in questions:
                title = str(
                    getattr(block, 'display_name', None)
                    or getattr(block, 'title', None)
                    or block_id
                )
                questions[block_id] = {
                    'block_id': block_id,
                    'title': title,
                    'type': kind,
                    'topic': 'Chưa xác định chương',
                }

    # Deterministic display order for C1-B1-Q01-like identifiers.
    def question_sort(q):
        m = re.search(r'C(\d+)-B(\d+)-Q(\d+)', q['title'], re.I)
        return (int(m[1]), int(m[2]), int(m[3])) if m else (999, 999, 999)
    question_list = sorted(questions.values(), key=lambda q: (q['topic'], question_sort(q), q['title']))

    enrollments = list(CourseEnrollment.objects.filter(
        course_id=course_key, is_active=True
    ).select_related('user', 'user__profile').order_by('user__username'))
    students = []
    student_ids = []
    id_to_student = {}
    for enrollment in enrollments:
        student = enrollment.user
        student_ids.append(student.id)
        profile = getattr(student, 'profile', None)
        item = {
            'id': student.id,
            'username': student.username,
            'name': str(getattr(profile, 'name', '') or student.username),
            'scores': {},
        }
        students.append(item)
        id_to_student[student.id] = item

    # MCQ: persisted StudentModule grades, which are live LMS data.
    for record in StudentModule.objects.filter(
        course_id=course_key,
        student_id__in=student_ids,
        module_type='problem',
    ).order_by('modified'):
        block_id = str(record.module_state_key)
        student = id_to_student.get(record.student_id)
        if student is not None:
            student['scores'][block_id] = {
                'earned': record.grade,
                'possible': record.max_grade,
                'attempt_record': True,
            }

    # ORA: latest score from edx-submissions. No score != zero points.
    for user_id, anon_id in AnonymousUserId.objects.filter(
        course_id=course_key,
        user_id__in=student_ids,
    ).values_list('user_id', 'anonymous_user_id'):
        student = id_to_student.get(user_id)
        if not student:
            continue
        entries = get_scores(requested, anon_id)
        for block_id, grade in entries.items():
            if isinstance(grade, dict):
                earned = grade.get('points_earned')
                possible = grade.get('points_possible')
            elif isinstance(grade, (list, tuple)) and len(grade) >= 2:
                earned, possible = grade[0], grade[1]
            else:
                continue
            student['scores'][str(block_id)] = {
                'earned': earned,
                'possible': possible,
                'attempt_record': True,
            }

    for student in students:
        rendered = []
        for question in question_list:
            score = student['scores'].get(question['block_id'], {})
            earned = score.get('earned')
            possible = score.get('possible')
            graded = earned is not None and possible is not None
            rendered.append({
                **question,
                'earned': earned if graded else None,
                'possible': possible if graded else None,
                'has_grade': graded,
                'has_attempt_record': bool(score.get('attempt_record')),
            })
        student['questions'] = rendered
        del student['scores']

    output = {
        **info,
        'data_source': 'openedx_live',
        'students': students,
        'questions': question_list,
        'question_count': len(question_list),
        'student_count': len(students),
    }

print('=== SMARTLEARNING_TEACHER_JSON_START ===')
print(json.dumps(output, ensure_ascii=False, default=str))
print('=== SMARTLEARNING_TEACHER_JSON_END ===')
'''


def django_query(username: str, course_id: str = "") -> dict:
    if course_id and not base.COURSE_ID_RE.fullmatch(course_id):
        raise HTTPException(400, "Mã khóa học không hợp lệ")
    docker = ["docker"] if os.name != "nt" else ["wsl.exe", "--exec", "docker"]
    command = docker + [
        "exec", "-i",
        "-e", f"SL_TEACHER_USERNAME={username}",
        "-e", f"SL_TEACHER_COURSE={course_id}",
        "tutor_local-lms-1", "bash", "-lc",
        "cd /openedx/edx-platform && python manage.py lms shell --no-imports -c 'import sys; exec(sys.stdin.read())'",
    ]
    started = time.perf_counter()
    try:
        process = subprocess.run(
            command, input=LMS_SCRIPT, capture_output=True,
            encoding="utf-8", errors="replace", text=True, timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.exception("Cannot reach Open edX LMS")
        raise HTTPException(503, "Không kết nối được Open edX LMS") from exc
    elapsed = time.perf_counter() - started
    log.info("LMS query user=%s mode=%s elapsed=%.2fs", username, "report" if course_id else "courses", elapsed)
    if process.returncode != 0:
        log.error("Django teacher script failed: %s", process.stderr[-3500:])
        if "PermissionError" in process.stderr:
            raise HTTPException(403, "Không có quyền giảng viên ở khóa học này")
        raise HTTPException(502, "Open edX chưa trả được thống kê; xem Terminal FastAPI")
    raw = process.stdout
    if START not in raw or END not in raw:
        raise HTTPException(502, "Không tìm được dữ liệu báo cáo từ LMS")
    try:
        return json.loads(raw.split(START, 1)[1].split(END, 1)[0].strip())
    except ValueError as exc:
        raise HTTPException(502, "Dữ liệu Open edX không hợp lệ") from exc


# Short lived, per-OAuth-session cache for the course picker only.
# Sensitive reports are NEVER cached: permission and grades are checked live.
COURSE_LIST_CACHE = {}
COURSE_LIST_TTL_SECONDS = 8


def require_teacher_session(request: Request) -> dict:
    # Uses the existing OAuth signed session and token store; no username form.
    return base.get_current_user(request)


@app.get("/teacher/dashboard", include_in_schema=False)
def teacher_dashboard(request: Request, course_id: str | None = None):
    if course_id and not base.COURSE_ID_RE.fullmatch(course_id):
        raise HTTPException(400, "Mã khóa học không hợp lệ")

    # Every new dashboard navigation (e.g., clicking the Studio button)
    # must re-authenticate against the current Open edX browser identity.
    # Opening /teacher/dashboard straight from a different LMS account
    # must not reuse the previous account's FastAPI session.
    fresh_callback = request.session.pop(
        "teacher_oauth_callback_ready", False
    ) is True

    if fresh_callback:
        try:
            require_teacher_session(request)
        except HTTPException:
            fresh_callback = False

    if not fresh_callback:
        target = "/auth/teacher/login"
        if course_id:
            target += "?" + urlencode({"course_id": course_id})
        response = RedirectResponse(target, status_code=302)
        response.headers["Cache-Control"] = "no-store"
        return response

    # HTML itself contains no protected data. API below checks course roles.
    response = FileResponse(
        HERE / "teacher_dashboard.html", media_type="text/html"
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/teacher/courses")
def teacher_courses(request: Request):
    user = require_teacher_session(request)
    session_id = request.session.get("session_id")
    cache_key = (session_id, user["username"])
    entry = COURSE_LIST_CACHE.get(cache_key)
    now = time.monotonic()
    if entry is not None and now < entry[0]:
        result = entry[1]
    else:
        result = django_query(user["username"])
        # Limit cache growth and avoid retaining old identities unnecessarily.
        if len(COURSE_LIST_CACHE) > 64:
            COURSE_LIST_CACHE.clear()
        if result.get("courses"):
            COURSE_LIST_CACHE[cache_key] = (now + COURSE_LIST_TTL_SECONDS, result)
    if not result.get("courses"):
        raise HTTPException(403, "Tài khoản không có khóa học với vai trò giảng viên")
    return result


@app.get("/api/teacher/report")
def teacher_report(request: Request, course_id: str):
    user = require_teacher_session(request)
    raw = django_query(user["username"], course_id)

    total_questions = len(raw["questions"])
    students = []
    topic_acc = {}
    question_acc = {}
    whole_earned = 0.0
    whole_possible = 0.0
    students_without_grade = 0
    students_attention = 0

    for question in raw["questions"]:
        question_acc[question["block_id"]] = {
            **question, "graded_students": 0,
            "earned": 0.0, "possible": 0.0,
        }
        topic_acc.setdefault(question["topic"], {
            "name": question["topic"], "graded_records": 0,
            "earned": 0.0, "possible": 0.0,
            "question_count": 0,
        })["question_count"] += 1

    for student in raw["students"]:
        earned = 0.0
        possible = 0.0
        graded_count = 0
        topic_scores = {}
        for question in student["questions"]:
            if not question["has_grade"] or not question["possible"]:
                continue
            gained = float(question["earned"])
            maximum = float(question["possible"])
            earned += gained
            possible += maximum
            graded_count += 1
            key = question["block_id"]
            question_acc[key]["graded_students"] += 1
            question_acc[key]["earned"] += gained
            question_acc[key]["possible"] += maximum
            topic = question["topic"]
            topic_acc[topic]["graded_records"] += 1
            topic_acc[topic]["earned"] += gained
            topic_acc[topic]["possible"] += maximum
            topic_scores.setdefault(topic, [0.0, 0.0])
            topic_scores[topic][0] += gained
            topic_scores[topic][1] += maximum
        ratio = round(100 * earned / possible, 1) if possible else None
        coverage = round(100 * graded_count / total_questions, 1) if total_questions else 0
        if ratio is None:
            category = "Chưa có dữ liệu điểm"
            students_without_grade += 1
        elif coverage < 50:
            category = "Chưa đủ dữ liệu"
        elif ratio < 50:
            category = "Cần hỗ trợ"
            students_attention += 1
        elif ratio < 65:
            category = "Trung bình"
        elif ratio < 80:
            category = "Khá"
        else:
            category = "Tốt"
        weakness = None
        if topic_scores:
            topic, scores = min(
                topic_scores.items(), key=lambda entry: entry[1][0] / entry[1][1]
            )
            weakness = {
                "name": topic,
                "percent": round(100 * scores[0] / scores[1], 1),
            }
        students.append({
            "username": student["username"],
            "name": student["name"],
            "graded_count": graded_count,
            "question_count": total_questions,
            "coverage": coverage,
            "score_percent": ratio,
            "category": category,
            "weakest_topic": weakness,
            "questions": student["questions"],
        })
        whole_earned += earned
        whole_possible += possible

    def finish(item):
        percent = (
            round(100 * item["earned"] / item["possible"], 1)
            if item["possible"] else None
        )
        return {**item, "score_percent": percent}

    topics = [finish(t) for t in topic_acc.values()]
    questions = [finish(q) for q in question_acc.values()]
    class_percent = (
        round(100 * whole_earned / whole_possible, 1)
        if whole_possible else None
    )
    insights = []
    if students_without_grade:
        insights.append(
            f"Có {students_without_grade} sinh viên chưa có điểm được ghi nhận; "
            "không xếp các sinh viên này vào nhóm yếu."
        )
    if students_attention:
        insights.append(
            f"Có {students_attention} sinh viên đạt dưới 50% trên những câu đã chấm "
            "và đã có điểm ở ít nhất một nửa số câu hỏi."
        )
    graded_topics = [t for t in topics if t["score_percent"] is not None]
    if graded_topics:
        worst = min(graded_topics, key=lambda x: x["score_percent"])
        insights.append(
            f"Chủ đề có tỷ lệ điểm thấp nhất trong dữ liệu đã chấm là "
            f"'{worst['name']}' ({worst['score_percent']}%)."
        )
    if not insights:
        insights.append("Chưa có đủ dữ liệu để đưa ra nhận xét đáng tin cậy.")

    return {
        "course_id": raw["course_id"],
        "course_name": raw["name"],
        "data_source": "openedx_live",
        "student_count": len(students),
        "question_count": total_questions,
        "students_without_grade": students_without_grade,
        "students_attention": students_attention,
        "class_score_percent": class_percent,
        "students": students,
        "topics": topics,
        "questions": questions,
        "insights": insights,
        "note": (
            "Tỷ lệ điểm chỉ tính trên câu đã có điểm, không phải điểm tổng kết chính thức "
            "của Gradebook. Chưa có điểm ORA không có nghĩa là chưa nộp."
        ),
    }
