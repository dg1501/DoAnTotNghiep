
from pathlib import Path
from urllib.parse import urlencode
import json
import os
import re
import hmac
import secrets
import subprocess
import time

import httpx

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from ai_engine.factory import get_ai_engine
from assessment_history import (
    record_assessment,
    list_assessments,
    get_assessment,
    find_cached_assessment,
    initialize,
    fingerprint_of,
    save_course_advice,
)
from smartlearning_assistant import (
    make_assistant_router,
    save_assessment_context,
    clear_assistant_session,
)


# ==========================================
# 1. CAU HINH
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / "smartlearning_ai" / ".env")

AUTH_MODE = os.getenv(
    "SMARTLEARNING_AUTH_MODE", "disabled"
).strip().lower()

OPENEDX_URL = os.getenv(
    "OPENEDX_URL", "http://local.openedx.io"
).rstrip("/")

OPENEDX_INTERNAL_URL = os.getenv("OPENEDX_INTERNAL_URL", OPENEDX_URL).rstrip("/")

CLIENT_ID = os.getenv("OPENEDX_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("OPENEDX_CLIENT_SECRET", "").strip()

REDIRECT_URI = os.getenv(
    "OPENEDX_REDIRECT_URI",
    "http://127.0.0.1:8000/auth/callback"
)

FRONTEND_URL = os.getenv(
    "SMARTLEARNING_FRONTEND_URL",
    "http://127.0.0.1:5173/"
)

SESSION_SECRET = os.getenv(
    "SMARTLEARNING_SESSION_SECRET", ""
).strip()

LMS_CONTAINER = "smartlearning_server-lms-1"

COURSE_ID_RE = re.compile(
    r"^course-v1:[^/?#&\s]+$"
)

QUESTION_RE = re.compile(
    r"\bC\d+-B\d+-Q\d+\b",
    re.IGNORECASE
)

START_MARKER = "===== SMARTLEARNING LIVE RESULTS ====="
END_MARKER = "===== END SMARTLEARNING RESULTS ====="


# ==========================================
# 2. KHOI TAO FASTAPI
# ==========================================

app = FastAPI(
    title="SmartLearning AI API",
    description="Danh gia va tu van hoc tap tu Open edX",
    version="1.4.0"
)

if AUTH_MODE != "openedx_oauth":
    raise RuntimeError(
        "Yeu cau SMARTLEARNING_AUTH_MODE=openedx_oauth"
    )

if not CLIENT_ID or not CLIENT_SECRET:
    raise RuntimeError("Thieu cau hinh Open edX OAuth")

if len(SESSION_SECRET) < 32:
    raise RuntimeError(
        "SMARTLEARNING_SESSION_SECRET phai co it nhat 32 ky tu"
    )

app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="smartlearning_session",
    same_site="lax",
    https_only=True,
    max_age=3600
)


from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(CORSMiddleware, allow_origins=["https://ai.ducduong.id.vn"], allow_credentials=True, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], allow_headers=["Content-Type", "Authorization"])

@app.middleware("http")
async def disable_cache(request: Request, call_next):

    response = await call_next(request)

    if request.url.path.startswith(("/api/me", "/api/teacher/", "/auth/")):
        response.headers["Cache-Control"] = "no-store"

    return response


@app.exception_handler(500)
async def unhandled_server_error(request: Request, exc: Exception):
    # Unhandled errors are rendered outside the response middleware.
    headers = {"Cache-Control": "no-store"} if request.url.path.startswith("/api/teacher/") else None
    return PlainTextResponse("Internal Server Error", status_code=500, headers=headers)


# ==========================================
# 3. QUAN LY PHIEN OAUTH
# ==========================================

# Demo local: access token chi luu trong RAM Backend.
# Khong dua access token vao cookie trinh duyet.

SESSION_STORE = {}


def get_current_user(request: Request):

    session_id = request.session.get("session_id")

    if not isinstance(session_id, str):
        raise HTTPException(
            status_code=401,
            detail="Ban chua dang nhap SmartLearning"
        )

    user = SESSION_STORE.get(session_id)

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Phien dang nhap khong ton tai"
        )

    if time.monotonic() >= user["expires_at"]:
        SESSION_STORE.pop(session_id, None)
        clear_assistant_session(session_id)

        raise HTTPException(
            status_code=401,
            detail="Phien dang nhap da het han"
        )

    return user


# ==========================================
# 4. DANG NHAP OPEN EDX
# ==========================================

@app.get("/auth/login")
def login_openedx(
    request: Request,
    course_id: str | None = None
):

    old_session = request.session.get("session_id")

    if old_session:
        SESSION_STORE.pop(old_session, None)
        clear_assistant_session(old_session)

    request.session.clear()

    state = secrets.token_urlsafe(32)

    request.session["oauth_state"] = state

    if course_id:

        if not COURSE_ID_RE.fullmatch(course_id):
            raise HTTPException(
                status_code=400,
                detail="Course ID khong hop le"
            )

        request.session["pending_course_id"] = course_id

    callback_uri = "https://teacher.ducduong.id.vn/auth/callback" if request.url.hostname == "teacher.ducduong.id.vn" else REDIRECT_URI
    request.session["oauth_redirect_uri"] = callback_uri

    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": callback_uri,
        "scope": "read profile",
        "state": state
    }

    url = (
        f"{OPENEDX_URL}/oauth2/authorize/"
        f"?{urlencode(params)}"
    )

    return RedirectResponse(url, status_code=302)


# ==========================================
# 5. LAY DANH SACH KHOA HOC OPEN EDX
# ==========================================

def fetch_enrollments(access_token):

    try:

        with httpx.Client(timeout=15.0, trust_env=False, headers={"Host": "smartlearning.ducduong.id.vn"}) as client:

            response = client.get(
                f"{OPENEDX_INTERNAL_URL}/api/enrollment/v1/enrollment",
                headers={
                    "Authorization": f"Bearer {access_token}"
                }
            )

            response.raise_for_status()
            enrollments = response.json()

    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Khong the xac minh ghi danh Open edX"
        ) from exc

    if not isinstance(enrollments, list):
        raise HTTPException(
            status_code=502,
            detail="Danh sach ghi danh khong hop le"
        )

    courses = []
    seen = set()

    for item in enrollments:

        if not isinstance(item, dict):
            continue

        if item.get("is_active") is not True:
            continue

        details = item.get("course_details") or {}

        if not isinstance(details, dict):
            details = {}

        course_id = (
            details.get("course_id")
            or item.get("course_id")
        )

        if (
            not isinstance(course_id, str)
            or not COURSE_ID_RE.fullmatch(course_id)
            or course_id in seen
        ):
            continue

        seen.add(course_id)

        courses.append({
            "course_id": course_id,
            "course_name": (
                details.get("course_name")
                or details.get("name")
                or course_id
            )
        })

    return courses


# ==========================================
# 6. OAUTH CALLBACK
# ==========================================

@app.get("/auth/callback")
def oauth_callback(
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None
):

    if error:
        raise HTTPException(
            status_code=400,
            detail="Open edX tu choi cap quyen"
        )

    expected_state = request.session.pop(
        "oauth_state", None
    )

    pending_course_id = request.session.pop(
        "pending_course_id", None
    )

    if (
        not expected_state
        or not state
        or not hmac.compare_digest(expected_state, state)
    ):
        raise HTTPException(
            status_code=400,
            detail="OAuth state khong hop le"
        )

    callback_uri = request.session.pop("oauth_redirect_uri", REDIRECT_URI)
    expected_uri = "https://teacher.ducduong.id.vn/auth/callback" if request.url.hostname == "teacher.ducduong.id.vn" else REDIRECT_URI
    if callback_uri != expected_uri:
        raise HTTPException(status_code=400, detail="OAuth callback khong hop le")

    if not code:
        raise HTTPException(
            status_code=400,
            detail="Khong nhan duoc authorization code"
        )

    try:

        with httpx.Client(timeout=20.0, trust_env=False, headers={"Host": "smartlearning.ducduong.id.vn"}) as client:

            token_response = client.post(
                f"{OPENEDX_INTERNAL_URL}/oauth2/access_token/",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": callback_uri
                },
                auth=(CLIENT_ID, CLIENT_SECRET)
            )

            token_response.raise_for_status()

            token_data = token_response.json()

            access_token = token_data.get("access_token")

            token_type = str(
                token_data.get("token_type", "Bearer")
            ).lower()

            if not access_token or token_type != "bearer":
                raise HTTPException(
                    status_code=502,
                    detail="Open edX khong tra Bearer token hop le"
                )

            response = client.get(
                f"{OPENEDX_INTERNAL_URL}/api/user/v1/me",
                headers={
                    "Authorization": f"Bearer {access_token}"
                }
            )

            response.raise_for_status()
            user_info = response.json()

    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=502,
            detail="Khong the xac thuc Open edX"
        ) from exc

    username = user_info.get("username")

    if not isinstance(username, str) or not username.strip():
        raise HTTPException(
            status_code=502,
            detail="Open edX khong tra username"
        )

    username = username.strip()

    if pending_course_id:

        courses = fetch_enrollments(access_token)

        if pending_course_id not in {
            course["course_id"] for course in courses
        }:
            raise HTTPException(
                status_code=403,
                detail="Ban khong ghi danh khoa hoc nay"
            )

    try:
        expires_in = int(token_data.get("expires_in", 3600))
    except (TypeError, ValueError):
        expires_in = 3600

    lifetime = min(3600, expires_in - 30)

    if lifetime <= 0:
        raise HTTPException(
            status_code=502,
            detail="Access token het han"
        )

    session_id = secrets.token_urlsafe(32)

    SESSION_STORE[session_id] = {
        "username": username,
        "access_token": access_token,
        "expires_at": time.monotonic() + lifetime
    }

    request.session.clear()
    request.session["session_id"] = session_id

    redirect_url = FRONTEND_URL

    if pending_course_id:

        separator = "&" if "?" in redirect_url else "?"

        redirect_url += separator + urlencode({
            "course_id": pending_course_id
        })

    return RedirectResponse(
        redirect_url,
        status_code=302
    )


# ==========================================
# 7. DANG XUAT
# ==========================================

@app.get("/auth/logout")
def logout(request: Request):

    session_id = request.session.get("session_id")

    if session_id:
        SESSION_STORE.pop(session_id, None)
        clear_assistant_session(session_id)

    request.session.clear()

    return RedirectResponse(
        FRONTEND_URL,
        status_code=302
    )


# ==========================================
# 8. KIEM TRA QUYEN KHOA HOC
# ==========================================

def resolve_course(user, course_id):

    courses = fetch_enrollments(
        user["access_token"]
    )

    active_ids = {
        course["course_id"] for course in courses
    }

    if course_id:

        if not COURSE_ID_RE.fullmatch(course_id):
            raise HTTPException(
                status_code=400,
                detail="Course ID khong hop le"
            )

        if course_id not in active_ids:
            raise HTTPException(
                status_code=403,
                detail="Ban khong co quyen xem khoa hoc nay"
            )

        return course_id

    if len(active_ids) == 1:
        return next(iter(active_ids))

    if not active_ids:
        raise HTTPException(
            status_code=403,
            detail="Ban chua ghi danh khoa hoc nao"
        )

    raise HTTPException(
        status_code=400,
        detail="Hay chon khoa hoc can danh gia"
    )


# ==========================================
# 9. CHUONG TRINH DOC TRUC TIEP TRONG LMS
# ==========================================

LIVE_QUERY_SCRIPT = r"""
import os
import json

from django.contrib.auth import get_user_model
from opaque_keys.edx.keys import CourseKey
from xmodule.modulestore.django import modulestore
from lms.djangoapps.courseware.models import StudentModule
from common.djangoapps.student.models.user import AnonymousUserId
from submissions.api import get_scores

username = os.environ["SL_USERNAME"]
course_id = os.environ["SL_COURSE_ID"]

course_key = CourseKey.from_string(course_id)

user = get_user_model().objects.get(
    username=username
)

problem_scores = {}

modules = StudentModule.objects.filter(
    student=user,
    course_id=course_key,
    module_type="problem"
)

for module in modules:
    problem_scores[str(module.module_state_key)] = {
        "earned": module.grade,
        "possible": module.max_grade
    }

ora_scores = {}

anonymous_ids = AnonymousUserId.objects.filter(
    user=user,
    course_id=course_key
).values_list("anonymous_user_id", flat=True)

for anonymous_id in anonymous_ids:

    scores = get_scores(course_id, anonymous_id)

    for block_id, score in scores.items():
        ora_scores[str(block_id)] = {
            "earned": score.get("points_earned"),
            "possible": score.get("points_possible")
        }

store = modulestore()
results = []

# Read course outline from the actual modulestore. A chapter has a stable
# usage key, unlike a display name that a teacher can change.
course = store.get_course(course_key)
chapters = []
block_chapters = {}
visited_global = set()

def walk_chapter(location, chapter_id):
    location_id = str(location)
    if location_id in visited_global:
        return
    visited_global.add(location_id)
    block = store.get_item(location)
    category = str(getattr(block, "category", ""))
    if category in ("problem", "openassessment"):
        block_chapters[location_id] = chapter_id
    for child in getattr(block, "children", ()):
        walk_chapter(child, chapter_id)

for chapter_key in getattr(course, "children", ()):
    chapter = store.get_item(chapter_key)
    if str(getattr(chapter, "category", "")) != "chapter":
        continue
    chapter_id = str(chapter_key)
    chapters.append({
        "chapter_id": chapter_id,
        "chapter_name": str(getattr(chapter, "display_name", "") or chapter_id),
    })
    walk_chapter(chapter_key, chapter_id)

chapter_names = {c["chapter_id"]: c["chapter_name"] for c in chapters}

for block_type in ("problem", "openassessment"):

    blocks = store.get_items(
        course_key,
        qualifiers={"category": block_type}
    )

    for block in blocks:

        block_id = str(block.location)

        title = str(
            getattr(block, "display_name", "")
            or block_id
        )

        if block_type == "problem":
            score = problem_scores.get(block_id, {})
        else:
            score = ora_scores.get(block_id, {})

        earned = score.get("earned")
        possible = score.get("possible")

        results.append({
            "block_id": block_id,
            "title": title,
            "chapter_id": block_chapters.get(block_id),
            "chapter_name": chapter_names.get(block_chapters.get(block_id)),
            "type": block_type,
            "earned": earned,
            "possible": possible,
            "status": (
                "da_co_diem"
                if earned is not None
                else "chua_co_diem"
            )
        })

print("===== SMARTLEARNING LIVE RESULTS =====")

print(json.dumps({
    "username": username,
    "course_id": course_id,
    "student_id": user.id,
    "chapters": chapters,
    "blocks": results
}, ensure_ascii=False, default=str))

print("===== END SMARTLEARNING RESULTS =====")
"""


# ==========================================
# 10. GOI DJANGO LMS QUA WSL2
# ==========================================

def read_live_openedx(username, course_id):

    # Khong noi username/course_id vao shell command.
    # Truyen bang docker exec -e de tranh shell injection.


    command = (["wsl.exe", "--exec"] if os.name == "nt" else []) + [
        "docker",
        "exec",
        "-i",
        "-e",
        f"SL_USERNAME={username}",
        "-e",
        f"SL_COURSE_ID={course_id}",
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
            input=LIVE_QUERY_SCRIPT,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=90,
            check=False
        )

    except (
        subprocess.TimeoutExpired,
        OSError
    ) as exc:

        raise HTTPException(
            status_code=503,
            detail="Khong the ket noi Django LMS qua Docker"
        ) from exc

    if process.returncode != 0:
        raise HTTPException(
            status_code=502,
            detail=(
                "Django LMS khong tra duoc ket qua. "
                "Kiem tra Terminal FastAPI."
            )
        )

    output = process.stdout

    if START_MARKER not in output or END_MARKER not in output:
        raise HTTPException(
            status_code=502,
            detail="Khong tim thay ket qua SmartLearning tu LMS"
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
            detail="Du lieu JSON tu LMS khong hop le"
        ) from exc


# ==========================================
# 11. CHUAN HOA DU LIEU LIVE CHO AI
# ==========================================

def load_student_data(username, course_id):

    raw = read_live_openedx(
        username=username,
        course_id=course_id
    )

    questions = []

    for block in raw.get("blocks", []):

        title = block.get("title") or ""

        match = QUESTION_RE.search(title)

        question_id = (
            match.group(0).upper()
            if match
            else block["block_id"]
        )

        question_title = (
            title[match.end():].lstrip(" -–: ")
            if match
            else title
        )

        earned = block.get("earned")
        possible = block.get("possible")

        scored = (
            earned is not None
            and possible is not None
        )

        ratio = None

        if scored and possible > 0:
            ratio = earned / possible

        questions.append({
            "question_id": question_id,
            "block_id": block["block_id"],
            "chapter_id": block.get("chapter_id"),
            "chapter_name": block.get("chapter_name"),
            "question_title": question_title,
            "topic": question_title,
            "difficulty": "",
            "question_type": block["type"],
            "attempted": True if scored else None,
            "grading_status": block["status"],
            "earned": earned,
            "possible": possible,
            "score_ratio": ratio
        })

    graded = [
        question for question in questions
        if question["earned"] is not None
    ]

    ungraded = [
        question for question in questions
        if question["earned"] is None
    ]

    return {
        "student_id": raw.get("student_id"),
        "username": username,
        "course_id": course_id,
        "data_source": "openedx_live",
        "course_grade": None,
        "total_questions": len(questions),
        "attempted_questions": len(graded),
        "not_attempted_questions": 0,
        "ungraded_questions": len(ungraded),
        "earned_on_attempted": sum(
            q["earned"] or 0 for q in graded
        ),
        "possible_on_attempted": sum(
            q["possible"] or 0 for q in graded
        ),
        "questions": questions,
        "chapters": raw.get("chapters", [])
    }


# ==========================================
# 12. API TRANG CHU VA HEALTH
# ==========================================

@app.get("/")
def home():

    return {
        "message": "SmartLearning AI Backend",
        "version": "1.4.0",
        "data_source": "openedx_live"
    }


@app.get("/api/health")
def health():

    return {
        "status": "OK",
        "data_source": "openedx_live"
    }


# ==========================================
# 13. API NGUOI DUNG
# ==========================================

@app.get("/api/me")
def get_me(user=Depends(get_current_user)):

    return {
        "username": user["username"],
        "auth_mode": "openedx_oauth",
        "course_name": None
    }


# ==========================================
# 14. API DANH SACH KHOA HOC
# ==========================================

@app.get("/api/me/courses")
def get_my_courses(
    user=Depends(get_current_user)
):

    courses = fetch_enrollments(
        user["access_token"]
    )

    return {
        "username": user["username"],
        "total_courses": len(courses),
        "courses": [
            item["course_id"] for item in courses
        ],
        "course_details": courses
    }


# ==========================================
# 15. API KET QUA HOC TAP TRUC TIEP
# ==========================================

@app.get("/api/me/learning-results")
def get_my_learning_results(
    course_id: str | None = None,
    scope: str = "course",
    chapter_id: str | None = None,
    user=Depends(get_current_user)
):

    selected_course = resolve_course(
        user,
        course_id
    )

    scoped_data = choose_learning_scope(
        load_student_data(user["username"], selected_course),
        scope,
        chapter_id,
    )
    # Lets the student UI compare a saved assessment with the exact current
    # Open edX snapshot without inferring freshness from the previous run.
    scoped_data["data_fingerprint"] = fingerprint_of(scoped_data)
    return scoped_data




# ==========================================
# 15A. PHAM VI DANH GIA KHOA HOC / CHUONG
# ==========================================

def choose_learning_scope(student_data, scope="course", chapter_id=None):
    if scope not in ("course", "chapter"):
        raise HTTPException(400, "Phạm vi đánh giá không hợp lệ")

    chapters = student_data.get("chapters", [])
    questions = student_data.get("questions", [])

    if scope == "course":
        return {
            **student_data,
            "scope": "course",
            "chapter_id": None,
            "chapter_name": None,
        }

    available = {c["chapter_id"]: c["chapter_name"] for c in chapters}
    if not chapter_id or chapter_id not in available:
        raise HTTPException(400, "Chương không thuộc khóa học này")

    # Fail closed instead of silently omitting unassigned questions.
    unassigned = [q for q in questions if not q.get("chapter_id")]
    if unassigned:
        raise HTTPException(
            409,
            "Một số bài tập chưa gắn được vào chương Open edX. "
            "Cần kiểm tra cấu trúc khóa học trước khi đánh giá theo chương.",
        )

    filtered = [q for q in questions if q.get("chapter_id") == chapter_id]
    if not filtered:
        raise HTTPException(409, "Chương được chọn chưa có bài tập để đánh giá")

    scored = [q for q in filtered if q.get("earned") is not None
              and q.get("possible") is not None]
    earned = sum(float(q["earned"]) for q in scored)
    possible = sum(float(q["possible"]) for q in scored)

    return {
        **student_data,
        "scope": "chapter",
        "chapter_id": chapter_id,
        "chapter_name": available[chapter_id],
        "course_grade": None,
        "questions": filtered,
        "total_questions": len(filtered),
        "attempted_questions": len(scored),
        "not_attempted_questions": len(filtered) - len(scored),
        "ungraded_questions": len(filtered) - len(scored),
        "earned_on_attempted": earned,
        "possible_on_attempted": possible,
    }


@app.get("/api/me/chapters")
def get_my_chapters(
    course_id: str,
    user=Depends(get_current_user),
):
    selected_course = resolve_course(user, course_id)
    data = load_student_data(user["username"], selected_course)
    counts = {}
    for q in data["questions"]:
        cid = q.get("chapter_id")
        if cid:
            counts[cid] = counts.get(cid, 0) + 1
    return {
        "course_id": selected_course,
        "chapters": [
            {**chapter, "question_count": counts.get(chapter["chapter_id"], 0)}
            for chapter in data["chapters"]
        ],
        "unassigned_questions": sum(
            not q.get("chapter_id") for q in data["questions"]
        ),
    }


# ==========================================
# 16. API AI DANH GIA VA TU VAN
# ==========================================

def create_assistant_context(session_id, user, course_id, result, student_data, ora_items=None):
    def session_is_active():
        return (
            session_id
            and SESSION_STORE.get(session_id) is user
            and time.monotonic() < user["expires_at"]
        )

    if not session_is_active():
        return None

    context_id = save_assessment_context(
        session_id, user["username"], course_id, result, student_data, ora_items,
    )
    # A worker may finish while the user is logging out.
    if not session_is_active():
        clear_assistant_session(session_id)
        return None
    return context_id


@app.get("/api/me/assessment")
def assess_me(
    request: Request,
    course_id: str | None = None,
    scope: str = "course",
    chapter_id: str | None = None,
    user=Depends(get_current_user)
):

    selected_course = resolve_course(
        user,
        course_id
    )

    student_data = choose_learning_scope(
        load_student_data(user["username"], selected_course),
        scope,
        chapter_id,
    )

    ai_engine = get_ai_engine()

    result = ai_engine.analyze(
        student_data
    )

    model_name = getattr(ai_engine, "model", None) or os.getenv("GEMINI_MODEL", "unknown")
    try:
        saved_history = record_assessment(
            user["username"], selected_course, student_data, result, model_name
        )
    except Exception as exc:
        # Do not claim successful history persistence when it failed.
        raise HTTPException(status_code=503, detail="Không lưu được lịch sử đánh giá vào cơ sở dữ liệu") from exc

    context_id = create_assistant_context(
        request.session.get("session_id"), user, selected_course, result, student_data,
    )

    return {
        "assessment_context_id": context_id,
        "history_id": saved_history["id"],
        "evaluated_at": saved_history["created_at"],
        "data_changed": saved_history["data_changed"],
        "course_id": selected_course,
        "scope": student_data["scope"],
        "chapter_id": student_data.get("chapter_id"),
        "chapter_name": student_data.get("chapter_name"),
        "data_fingerprint": fingerprint_of(student_data),
        "assessment": result["assessment"],
        "learning_path": result["learning_path"]
    }

# ==========================================
# 16A. LICH SU DANH GIA CUA SINH VIEN
# ==========================================

@app.get("/api/me/assessment-history")
def assessment_history(
    course_id: str,
    scope: str = "course",
    chapter_id: str | None = None,
    limit: int = 100,
    user=Depends(get_current_user),
):
    course = resolve_course(user, course_id)
    if scope not in ("course", "chapter") or (scope == "chapter" and not chapter_id):
        raise HTTPException(status_code=400, detail="Phạm vi lịch sử không hợp lệ")
    rows = list_assessments(user["username"], course, scope, chapter_id, limit)
    return {"course_id": course, "scope": scope, "chapter_id": chapter_id, "items": rows}


@app.get("/api/me/assessment-history/{record_id}")
def assessment_history_detail(record_id: int, user=Depends(get_current_user)):
    if record_id <= 0:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản đánh giá")
    row = get_assessment(user["username"], record_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản đánh giá")
    resolve_course(user, row["course_id"])
    return row


# =====================================================
# 17. THONG KE VA DANH GIA GIANG VIEN
# =====================================================

from teacher_statistics import make_teacher_router

app.include_router(
    make_teacher_router(get_current_user)
)


# ==========================================
# SMARTLEARNING STUDENT N8N ASSISTANT
# ==========================================

app.include_router(
    make_assistant_router(
        get_current_user,
        resolve_course
    )
)


from study_plans import make_study_plan_router

app.include_router(make_study_plan_router(get_current_user, resolve_course, get_assessment, roadmap_secret=SESSION_SECRET))

# BEGIN SMARTLEARNING STUDENT V3
import sys as _student_v3_sys
from student_v3_bridge import install as _install_student_v3
_install_student_v3(_student_v3_sys.modules[__name__])
# END SMARTLEARNING STUDENT V3
