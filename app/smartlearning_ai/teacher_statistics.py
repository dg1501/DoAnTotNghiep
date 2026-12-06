
"""
SmartLearning - Teacher Statistics
Open edX Tutor 22.0.2

API:
- GET /api/teacher/courses
- GET /api/teacher/courses/{course_id}/statistics
- GET /api/teacher/dashboard

Du lieu duoc lay truc tiep tu Open edX LMS.
Khong sua du lieu Open edX.
"""

import json
import math
import os
import re
import subprocess
import time
from collections import deque
from contextlib import contextmanager
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse


# ==================================================
# 1. CAU HINH
# ==================================================

LMS_CONTAINER = "smartlearning_server-lms-1"

COURSE_ID_RE = re.compile(
    r"^course-v1:[^/?#&\s]+$"
)

START_MARKER = "===== TEACHER_STATS_START ====="
END_MARKER = "===== TEACHER_STATS_END ====="

# Both teacher routers share these limits within the FastAPI process.
TEACHER_LMS_WINDOW_SECONDS = 10
TEACHER_LMS_STARTS_PER_USER = 4
TEACHER_LMS_STARTS_TOTAL = 12
TEACHER_LMS_MAX_ACTIVE = 2
_teacher_lms_lock = Lock()
_teacher_lms_starts = deque()
_teacher_lms_active = 0


@contextmanager
def teacher_lms_query_slot(username):
    global _teacher_lms_active
    with _teacher_lms_lock:
        now = time.monotonic()
        cutoff = now - TEACHER_LMS_WINDOW_SECONDS
        while _teacher_lms_starts and _teacher_lms_starts[0][0] <= cutoff:
            _teacher_lms_starts.popleft()
        user_starts = [t for t, user in _teacher_lms_starts if user == username]
        process_limited = len(_teacher_lms_starts) >= TEACHER_LMS_STARTS_TOTAL
        account_limited = len(user_starts) >= TEACHER_LMS_STARTS_PER_USER
        if process_limited or account_limited:
            earliest_retry = max(
                _teacher_lms_starts[0][0] if process_limited else -math.inf,
                user_starts[0] if account_limited else -math.inf,
            ) + TEACHER_LMS_WINDOW_SECONDS
            detail = (
                "Máy chủ đã đạt giới hạn tần suất xử lý yêu cầu thống kê."
                if process_limited else "Tài khoản đã đạt giới hạn tần suất yêu cầu thống kê."
            )
            raise HTTPException(
                429,
                detail + " Vui lòng thử lại sau.",
                headers={"Retry-After": str(max(1, math.ceil(earliest_retry - now)))},
            )
        if _teacher_lms_active >= TEACHER_LMS_MAX_ACTIVE:
            raise HTTPException(
                503,
                "Hệ thống đang bận xử lý thống kê. Vui lòng thử lại sau.",
            )
        _teacher_lms_starts.append((now, username))
        _teacher_lms_active += 1
    try:
        yield
    finally:
        with _teacher_lms_lock:
            _teacher_lms_active -= 1


def check_teacher_lms_result(result):
    if result == {"error": "teacher_access_denied"}:
        raise HTTPException(403, "Không có quyền giảng viên ở khóa học này")
    if not isinstance(result, dict):
        raise HTTPException(502, "Dữ liệu thống kê Open edX không hợp lệ")
    return result


# ==================================================
# 2. SCRIPT DOC DU LIEU OPEN EDX LMS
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

def deny_teacher_access():
    print("===== TEACHER_STATS_START =====")
    print(json.dumps({"error": "teacher_access_denied"}))
    print("===== TEACHER_STATS_END =====")
    raise SystemExit(0)


User = get_user_model()
try:
    teacher = User.objects.get(username=username)
except User.DoesNotExist:
    deny_teacher_access()

if not teacher.is_active:
    deny_teacher_access()

store = modulestore()

TEACHER_ROLES = ("instructor", "staff")


# ==================================================
# CAC HAM HO TRO
# ==================================================

def get_teacher_course_ids():

    # CourseKey khong ho tro course_id__isnull=False
    keys = CourseAccessRole.objects.filter(
        user=teacher,
        role__in=TEACHER_ROLES
    ).values_list("course_id", flat=True)

    return sorted({
        str(key)
        for key in keys
        if key and str(key).startswith("course-v1:")
    })


def has_teacher_permission(key):

    return CourseAccessRole.objects.filter(
        user=teacher,
        course_id=key,
        role__in=TEACHER_ROLES
    ).exists()


def get_course_name(key):

    course = store.get_course(key)

    if course is None:
        return None

    return str(
        getattr(course, "display_name", "")
        or key
    )


def get_staff_ids(key):

    return set(
        CourseAccessRole.objects.filter(
            course_id=key,
            role__in=TEACHER_ROLES
        ).values_list("user_id", flat=True)
    )


def get_student_enrollments(key):

    return list(
        CourseEnrollment.objects.filter(
            course_id=key,
            is_active=True
        )
        .exclude(user_id__in=get_staff_ids(key))
        .select_related("user")
        .order_by("user__username")
    )


def get_course_blocks(key):

    result = []

    for kind in ("problem", "openassessment"):

        blocks = store.get_items(
            key,
            qualifiers={"category": kind}
        )

        for block in blocks:

            result.append({
                "block_id": str(block.location),
                "title": str(
                    getattr(block, "display_name", "")
                    or block.location
                ),
                "type": kind
            })

    return result


def get_problem_scores(student, key):

    return {
        str(module.module_state_key): {
            "earned": module.grade,
            "possible": module.max_grade
        }
        for module in StudentModule.objects.filter(
            student=student,
            course_id=key,
            module_type="problem"
        )
    }


def get_ora_scores(student, key):

    result = {}

    anonymous_ids = AnonymousUserId.objects.filter(
        user=student,
        course_id=key
    ).values_list(
        "anonymous_user_id",
        flat=True
    )

    for anonymous_id in anonymous_ids:

        scores = get_scores(
            str(key),
            anonymous_id
        )

        for block_id, score in scores.items():

            if isinstance(score, dict):

                earned = score.get("points_earned")
                possible = score.get("points_possible")

            elif (
                isinstance(score, (tuple, list))
                and len(score) >= 2
            ):

                earned = score[0]
                possible = score[1]

            else:

                earned = None
                possible = None

            result[str(block_id)] = {
                "earned": earned,
                "possible": possible
            }

    return result


# ==================================================
# TINH DIEM TUNG SINH VIEN
# ==================================================

def calculate_student_result(student, key, blocks):

    problem_scores = get_problem_scores(
        student,
        key
    )

    ora_scores = get_ora_scores(
        student,
        key
    )

    questions = []

    total_earned = 0.0
    total_possible = 0.0
    graded_count = 0

    for block in blocks:

        source = (
            problem_scores
            if block["type"] == "problem"
            else ora_scores
        )

        score = source.get(
            block["block_id"],
            {}
        )

        earned = score.get("earned")
        possible = score.get("possible")

        graded = (
            earned is not None
            and possible is not None
        )

        percent = None

        if graded:

            earned = float(earned)
            possible = float(possible)

            graded_count += 1

            if possible > 0:

                total_earned += earned
                total_possible += possible

                percent = round(
                    earned / possible * 100,
                    2
                )

        questions.append({
            "block_id": block["block_id"],
            "title": block["title"],
            "type": block["type"],
            "earned": earned,
            "possible": possible,
            "score_percent": percent,
            "status": (
                "graded" if graded
                else "not_graded"
            )
        })

    average = None

    if total_possible > 0:

        average = round(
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
        "average_score": average,
        "questions": questions
    }


# ==================================================
# DANH SACH KHOA HOC CUA GIANG VIEN
# ==================================================

if mode == "courses":

    courses = []

    for cid in get_teacher_course_ids():

        key = CourseKey.from_string(cid)

        name = get_course_name(key)

        if name is None:
            continue

        count = (
            CourseEnrollment.objects.filter(
                course_id=key,
                is_active=True
            )
            .exclude(user_id__in=get_staff_ids(key))
            .count()
        )

        courses.append({
            "course_id": cid,
            "course_name": name,
            "student_count": count
        })

    result = {
        "username": username,
        "total_courses": len(courses),
        "courses": courses
    }


# ==================================================
# THONG KE CHI TIET KHOA HOC
# ==================================================

elif mode == "statistics":

    key = CourseKey.from_string(course_id)

    if not has_teacher_permission(key):

        deny_teacher_access()

    name = get_course_name(key)

    if name is None:
        raise ValueError("Khong tim thay khoa hoc")

    blocks = get_course_blocks(key)

    students = [
        calculate_student_result(
            enrollment.user,
            key,
            blocks
        )
        for enrollment in get_student_enrollments(key)
    ]

    averages = [
        student["average_score"]
        for student in students
        if student["average_score"] is not None
    ]

    course_average = None

    if averages:

        course_average = round(
            sum(averages) / len(averages),
            2
        )

    result = {
        "course_id": course_id,
        "course_name": name,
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
# 3. GIAO DIEN DASHBOARD GIANG VIEN
# ==================================================

DASHBOARD_HTML = r"""
<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">

<title>Thống kê & Đánh giá | SmartLearning</title>

<style>
:root {
    font-family: system-ui, -apple-system,
        "Segoe UI", sans-serif;
    color: #18304e;
    background: #f3f6fb;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
}

a {
    color: #175c9d;
    text-decoration: none;
}

.header {
    background: #123a70;
    color: white;
    padding: 24px max(20px, calc((100% - 1120px) / 2));
}

.header h1 {
    font-size: 26px;
    margin: 8px 0;
}

.header p {
    margin: 0;
    color: #dce8fa;
}

.wrap {
    max-width: 1120px;
    margin: 28px auto;
    padding: 0 16px;
}

.panel {
    background: white;
    border: 1px solid #e0e7ef;
    border-radius: 14px;
    padding: 20px;
    margin-bottom: 18px;
    box-shadow: 0 2px 9px #17365f08;
}

.toolbar {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 12px;
    align-items: center;
}

select, button, .linkbtn {
    font: inherit;
    padding: 10px 12px;
    border: 1px solid #ccd9e7;
    border-radius: 9px;
    background: #fff;
    color: #18304e;
}

select {
    max-width: 100%;
    min-width: 250px;
}

button, .linkbtn {
    cursor: pointer;
}

button.primary, .linkbtn.primary {
    background: #195ca6;
    color: white;
    border-color: #195ca6;
}

button:hover, .linkbtn:hover {
    filter: brightness(.96);
}

button:disabled {
    opacity: .55;
    cursor: not-allowed;
}

.controls {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
}

.cards {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
}

.metric {
    background: #f6f9ff;
    border: 1px solid #e3ecf7;
    border-radius: 12px;
    padding: 16px;
}

.metric span {
    font-size: 13px;
    color: #506885;
}

.metric strong {
    font-size: 28px;
    display: block;
    margin-top: 7px;
}

h2 {
    font-size: 18px;
    margin: 0 0 16px;
}

h3 {
    font-size: 15px;
    margin: 12px 0;
}

.muted {
    color: #66788e;
}

.small {
    font-size: 12px;
}

.notice {
    padding: 12px 14px;
    border-radius: 9px;
    background: #eef5ff;
    color: #244f80;
}

.err {
    background: #fff1ed;
    color: #9d351c;
}

.tablewrap {
    overflow-x: auto;
}

table {
    width: 100%;
    border-collapse: collapse;
    text-align: left;
}

th, td {
    padding: 12px;
    border-bottom: 1px solid #e9edf3;
    font-size: 14px;
}

th {
    background: #f6f8fc;
    color: #415974;
    white-space: nowrap;
}

td:last-child {
    white-space: nowrap;
}

.progress {
    height: 9px;
    background: #e8eef5;
    border-radius: 10px;
    overflow: hidden;
    margin-top: 7px;
}

.progress div {
    height: 100%;
    background: #288b79;
    border-radius: 10px;
}

.barlist {
    display: grid;
    gap: 13px;
}

.barlabel {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 14px;
}

.badge {
    display: inline-block;
    background: #e8f4ef;
    color: #17644e;
    border-radius: 20px;
    padding: 4px 9px;
    font-size: 12px;
}

.badge.wait {
    background: #fff3e2;
    color: #986013;
}

.hidden {
    display: none !important;
}

#detailHeading {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
}

@media (max-width: 700px) {
    .cards {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }

    .header {
        padding: 20px;
    }

    .metric strong {
        font-size: 24px;
    }

    .toolbar {
        align-items: stretch;
    }

    .controls {
        width: 100%;
    }
}
</style>
</head>

<body>

<header class="header">
    <div style="max-width:1120px;margin:auto">
        <div class="small">SmartLearning · Open edX</div>

        <h1>Thống kê &amp; Đánh giá học tập</h1>

        <p id="welcome">
            Bảng điều khiển dành cho giảng viên
        </p>
    </div>
</header>

<main class="wrap">

<section class="panel" id="loginBox" hidden>
    <h2>Cần đăng nhập SmartLearning</h2>

    <p>
        Bạn cần đăng nhập bằng tài khoản giảng viên Open edX.
        Sau khi đăng nhập, hãy mở lại mục Thống kê &amp;
        Đánh giá trong Studio.
    </p>

    <a class="linkbtn primary" href="/auth/login">
        Đăng nhập qua Open edX
    </a>
</section>

<section class="panel">
    <div class="toolbar">

        <div>
            <h2 style="margin-bottom:5px">
                Khóa học phụ trách
            </h2>

            <div class="muted small">
                Dữ liệu thực từ Open edX
            </div>
        </div>

        <div class="controls">

            <select id="courses" aria-label="Chọn khóa học">
                <option>Đang tải...</option>
            </select>

            <button id="refresh">
                Làm mới
            </button>

            <a id="studio"
               class="linkbtn"
               target="_blank"
               rel="noopener noreferrer"
               hidden>
                Về Studio
            </a>
        </div>
    </div>
</section>

<div id="message" class="notice">
    Đang kiểm tra tài khoản và tải dữ liệu...
</div>

<section id="content" class="hidden">

    <div class="cards" style="margin:18px 0">

        <div class="metric">
            <span>Tổng khóa phụ trách</span>
            <strong id="courseTotal">–</strong>
        </div>

        <div class="metric">
            <span>Sinh viên khóa này</span>
            <strong id="studentTotal">–</strong>
        </div>

        <div class="metric">
            <span>Bài tập / câu hỏi</span>
            <strong id="questionTotal">–</strong>
        </div>

        <div class="metric">
            <span>Điểm TB bài đã chấm</span>
            <strong id="average">–</strong>
        </div>

    </div>

    <section class="panel">

        <div class="toolbar">

            <h2>Danh sách sinh viên và điểm</h2>

            <button id="export" class="primary">
                Xuất CSV
            </button>

        </div>

        <div class="tablewrap">

            <table>
                <thead>
                    <tr>
                        <th>Sinh viên</th>
                        <th>Tài khoản</th>
                        <th>Đã chấm / Tổng</th>
                        <th>Điểm các bài đã chấm</th>
                        <th>Chi tiết</th>
                    </tr>
                </thead>

                <tbody id="students"></tbody>
            </table>

        </div>
    </section>

    <section class="panel">

        <h2>Biểu đồ điểm theo sinh viên</h2>

        <div class="barlist" id="bars"></div>

    </section>

    <section class="panel hidden" id="detail">

        <div id="detailHeading">

            <h2 id="detailName">
                Chi tiết sinh viên
            </h2>

            <button id="closeDetail">
                Đóng
            </button>

        </div>

        <p class="muted small">
            Điểm từng bài được lấy từ Open edX.
            Bài chưa có điểm không được tính vào
            điểm tổng hợp.
        </p>

        <div class="tablewrap">

            <table>
                <thead>
                    <tr>
                        <th>Bài tập</th>
                        <th>Loại</th>
                        <th>Điểm</th>
                        <th>Trạng thái</th>
                    </tr>
                </thead>

                <tbody id="questions"></tbody>
            </table>

        </div>

        <h3>
            Kết quả theo nhóm bài (dựa trên mã Cx-By)
        </h3>

        <div id="groups" class="barlist"></div>

        <p class="muted small">
            Nhóm mã bài chưa phải phân tích mục kiến thức
            chính thức. Khi ngân hàng câu hỏi có metadata
            chủ đề, có thể thay bằng thống kê theo kiến thức.
        </p>

    </section>

</section>
</main>

<script>
(() => {
'use strict';

const $ = id => document.getElementById(id);

const state = {
    courses: [],
    current: null,
    selected: null,
    reportRequest: 0
};

const fmt = value => {
    if (value === null || value === undefined) {
        return 'Chưa có';
    }

    return String(value).replace('.', ',');
};

const el = (tag, text, className) => {
    const node = document.createElement(tag);

    if (text !== undefined) {
        node.textContent = text;
    }

    if (className) {
        node.className = className;
    }

    return node;
};


function message(text, error = false) {

    $('message').textContent = text;

    $('message').className = (
        error ? 'notice err' : 'notice'
    );

    $('message').hidden = !text;
}


function retryAfterSeconds(response) {
  if (response.status !== 429 && response.status !== 503) return null;
  const value=response.headers.get("Retry-After")?.trim();
  if (!value) return null;
  const seconds=/^\d+$/.test(value) ? Number(value) : Math.ceil((Date.parse(value)-Date.now())/1000);
  return Number.isSafeInteger(seconds) && seconds>0 ? seconds : null;
}

async function api(url) {

    const response = await fetch(url, {
        credentials: 'same-origin',
        headers: {
            Accept: 'application/json'
        }
    });

    if (response.status === 401) {

        $('loginBox').hidden = false;

        throw Object.assign(new Error('Phiên đăng nhập chưa có hoặc đã hết hạn.'), {status:401});
    }

    if (!response.ok) {

        const data = await response.json().catch(() => ({}));
        const detail = typeof data.detail === 'string' ? data.detail : 'Lỗi API ' + response.status;
        const wait = retryAfterSeconds(response);
        const text = wait === null ? detail : detail.replace(/ Vui lòng thử lại sau\.$/u, '') + ' Đợi ít nhất ' + wait + ' giây trước khi thử lại.';
        throw Object.assign(new Error(text), {status:response.status});
    }

    return await response.json();
}


function cell(row, value) {

    row.appendChild(
        el('td', String(value))
    );
}


function clear(id) {

    $(id).replaceChildren();
}


function progress(parent, value) {

    const outer = el(
        'div',
        undefined,
        'progress'
    );

    const inner = el('div');

    inner.style.width = (
        Math.max(
            0,
            Math.min(100, Number(value) * 10)
        ) + '%'
    );

    outer.appendChild(inner);
    parent.appendChild(outer);
}


function renderStudents(data) {

    clear('students');
    clear('bars');

    if (!data.students.length) {

        const tr = el('tr');

        const td = el(
            'td',
            'Chưa có sinh viên ghi danh.'
        );

        td.colSpan = 5;

        tr.appendChild(td);

        $('students').appendChild(tr);
    }

    data.students.forEach(student => {

        const tr = el('tr');

        cell(
            tr,
            student.full_name || student.username
        );

        cell(
            tr,
            student.username
        );

        cell(
            tr,
            student.graded_questions
            + ' / '
            + student.total_questions
        );

        cell(
            tr,
            fmt(student.average_score)
        );

        const td = el('td');

        const btn = el(
            'button',
            'Xem điểm'
        );

        btn.addEventListener(
            'click',
            () => renderDetail(student)
        );

        td.appendChild(btn);
        tr.appendChild(td);

        $('students').appendChild(tr);

        const item = el('div');

        const label = el(
            'div',
            undefined,
            'barlabel'
        );

        label.appendChild(
            el(
                'span',
                student.full_name || student.username
            )
        );

        label.appendChild(
            el(
                'strong',
                student.average_score === null
                    ? 'Chưa có điểm'
                    : fmt(student.average_score) + '/10'
            )
        );

        item.appendChild(label);

        progress(
            item,
            student.average_score || 0
        );

        $('bars').appendChild(item);
    });
}


function groupName(title) {

    const match = (title || '').match(
        /C(\d+)-B(\d+)-Q\d+/i
    );

    return match
        ? 'Chương ' + match[1]
          + ' · Nhóm bài ' + match[2]
        : 'Chưa phân nhóm';
}


function renderDetail(student) {

    state.selected = student;

    $('detailName').textContent = (
        'Chi tiết: '
        + (student.full_name || student.username)
    );

    clear('questions');
    clear('groups');

    const groups = new Map();

    student.questions.forEach(q => {

        const tr = el('tr');

        cell(tr, q.title);

        cell(
            tr,
            q.type === 'openassessment'
                ? 'Tự luận'
                : 'Trắc nghiệm / Problem'
        );

        cell(
            tr,
            q.earned === null || q.possible === null
                ? '—'
                : fmt(q.earned) + ' / ' + fmt(q.possible)
        );

        const td = el('td');

        td.appendChild(
            el(
                'span',
                q.status === 'graded'
                    ? 'Đã có điểm'
                    : 'Chưa có điểm',
                'badge ' + (
                    q.status === 'graded'
                        ? ''
                        : 'wait'
                )
            )
        );

        tr.appendChild(td);

        $('questions').appendChild(tr);

        const key = groupName(q.title);

        if (!groups.has(key)) {

            groups.set(key, {
                earned: 0,
                possible: 0,
                graded: 0,
                total: 0
            });
        }

        const entry = groups.get(key);

        entry.total++;

        if (
            q.earned !== null
            && q.possible !== null
            && Number(q.possible) > 0
        ) {

            entry.earned += Number(q.earned);
            entry.possible += Number(q.possible);

            entry.graded++;
        }
    });

    groups.forEach((data, name) => {

        const box = el('div');

        const label = el(
            'div',
            undefined,
            'barlabel'
        );

        const score = (
            data.possible > 0
                ? Math.round(
                    data.earned / data.possible * 1000
                  ) / 100
                : null
        );

        label.appendChild(
            el(
                'span',
                name + ' ('
                + data.graded + '/'
                + data.total + ' đã chấm)'
            )
        );

        label.appendChild(
            el(
                'strong',
                score === null
                    ? 'Chưa có'
                    : fmt(score) + '/10'
            )
        );

        box.appendChild(label);

        progress(box, score || 0);

        $('groups').appendChild(box);
    });

    $('detail').classList.remove('hidden');

    $('detail').scrollIntoView({
        behavior: 'smooth',
        block: 'start'
    });
}


async function loadStatistics(id) {

    if (!id) {
        return;
    }

    const request = ++state.reportRequest;
    const previous = state.current?.course_id === id ? state.current : null;
    $('export').disabled = true;
    if (!previous) {
        state.current = null;
        $('content').classList.add('hidden');
        $('detail').classList.add('hidden');
        $('studio').hidden = true;
    }

    message(previous ? 'Đang cập nhật báo cáo. Hiện hiển thị dữ liệu lần tải trước.'
        : 'Đang tải điểm và danh sách sinh viên...');

    try {

        const data = await api(
            '/api/teacher/courses/'
            + encodeURIComponent(id)
            + '/statistics'
        );

        if (request !== state.reportRequest) return;
        if (data.course_id !== id) throw new Error('Báo cáo trả về không khớp khóa đã chọn.');
        state.current = data;
        $('detail').classList.add('hidden');

        $('courseTotal').textContent = (
            state.courses.length
        );

        $('studentTotal').textContent = (
            data.total_students
        );

        $('questionTotal').textContent = (
            data.total_questions
        );

        $('average').textContent = (
            data.course_average === null
                ? 'Chưa có'
                : fmt(data.course_average) + '/10'
        );

        $('studio').href = (
            'http://studio.local.openedx.io/course/'
            + encodeURIComponent(id)
        );

        $('studio').hidden = false;

        renderStudents(data);

        $('content').classList.remove('hidden');
        $('export').disabled = false;
        message('');

    } catch (error) {
        if (request !== state.reportRequest) return;
        if (previous && error.status !== 401 && error.status !== 403) {
            state.current = previous;
            $('export').disabled = false;
            message('Dữ liệu chưa được cập nhật. Đang hiển thị báo cáo lần tải trước. ' + error.message, true);
        } else {
            state.current = null;
            $('content').classList.add('hidden');
            $('detail').classList.add('hidden');
            $('studio').hidden = true;
            message(error.message, true);
        }
    }
}


async function loadCourses() {
    const request = ++state.reportRequest;
    const selected = $('courses').value;
    $('export').disabled = true;

    message(
        'Đang tải khóa học của giảng viên...'
    );

    try {

        const data = await api(
            '/api/teacher/courses'
        );

        if (request !== state.reportRequest) return;
        state.courses = data.courses || [];

        $('welcome').textContent = (
            'Giảng viên: ' + data.username
        );

        clear('courses');

        if (!state.courses.length) {
            state.current = null;
            $('content').classList.add('hidden');
            $('detail').classList.add('hidden');
            $('studio').hidden = true;

            $('courses').appendChild(
                el(
                    'option',
                    'Không có khóa học được phân quyền'
                )
            );

            message(
                'Tài khoản chưa được gán quyền '
                + 'Instructor/Staff cho khóa học nào.'
            );

            return;
        }

        state.courses.forEach(course => {

            const option = el(
                'option',
                course.course_name
                + ' (' + course.student_count + ' SV)'
            );

            option.value = course.course_id;

            $('courses').appendChild(option);
        });

        const requested = selected || new URLSearchParams(location.search).get('course_id');

        if (
            requested
            && state.courses.some(
                c => c.course_id === requested
            )
        ) {

            $('courses').value = requested;
        }

        await loadStatistics(
            $('courses').value
        );

    } catch (error) {
        if (request !== state.reportRequest) return;
        if (state.current?.course_id === selected && error.status !== 401 && error.status !== 403) {
            $('export').disabled = false;
            message('Dữ liệu chưa được cập nhật. Đang hiển thị báo cáo lần tải trước. ' + error.message, true);
        } else {
            state.current = null;
            $('content').classList.add('hidden');
            $('detail').classList.add('hidden');
            $('studio').hidden = true;
            message(error.message, true);
        }
    }
}


function exportCsv() {

    const data = state.current;

    if (!data || data.course_id !== $('courses').value || $('export').disabled) {
        return;
    }

    const rows = [[
        'Khóa học',
        'Sinh viên',
        'Tài khoản',
        'Bài tập',
        'Loại',
        'Điểm đạt',
        'Điểm tối đa',
        'Trạng thái'
    ]];

    data.students.forEach(student => {

        student.questions.forEach(q => {

            rows.push([
                data.course_name,
                student.full_name || student.username,
                student.username,
                q.title,
                q.type,
                q.earned === null ? '' : q.earned,
                q.possible === null ? '' : q.possible,
                q.status
            ]);
        });
    });

    // Chan cong thuc nguy hiem trong o CSV
    const safe = value => {

        let text = String(value);

        if (/^[\s]*[=+@\-]/.test(text)) {
            text = "'" + text;
        }

        return '"' + text.replace(/"/g, '""') + '"';
    };

    const csv = '\ufeff'
        + rows.map(
            row => row.map(safe).join(',')
          ).join('\r\n');

    const blob = new Blob(
        [csv],
        {type: 'text/csv;charset=utf-8;'}
    );

    const url = URL.createObjectURL(blob);

    const link = document.createElement('a');

    link.href = url;

    link.download = (
        'SmartLearning_'
        + data.course_id.replace(/[^\w.-]/g, '_')
        + '.csv'
    );

    document.body.appendChild(link);

    link.click();
    link.remove();

    URL.revokeObjectURL(url);
}


$('courses').addEventListener(
    'change',
    event => loadStatistics(event.target.value)
);

$('refresh').addEventListener(
    'click',
    loadCourses
);

$('export').addEventListener(
    'click',
    exportCsv
);

$('closeDetail').addEventListener(
    'click',
    () => $('detail').classList.add('hidden')
);

loadCourses();

})();
</script>
</body>
</html>
"""


# ==================================================
# 4. GOI DJANGO LMS QUA WSL2
# ==================================================

def execute_teacher_query(
    username: str,
    mode: str,
    course_id: str = ""
):


    if mode not in ("courses", "statistics"):

        raise HTTPException(
            status_code=400,
            detail="Che do thong ke khong hop le"
        )

    command = (["wsl.exe", "--exec"] if os.name == "nt" else []) + [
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

        with teacher_lms_query_slot(username):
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
            detail="Khong ket noi duoc Docker LMS"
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

        return check_teacher_lms_result(json.loads(json_text))

    except json.JSONDecodeError as exc:

        raise HTTPException(
            status_code=502,
            detail="Du lieu JSON thong ke khong hop le"
        ) from exc


# ==================================================
# 5. DANG KY FASTAPI ROUTER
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

    @router.get(
        "/dashboard",
        response_class=HTMLResponse,
        include_in_schema=False
    )
    def teacher_dashboard():

        # HTML chi la giao dien.
        # API thong ke van yeu cau dang nhap OAuth.

        return HTMLResponse(
            DASHBOARD_HTML,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff"
            }
        )

    return router
