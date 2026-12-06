
import json
import logging
import os
import re
import secrets
import time

from collections import deque
from threading import RLock
from urllib.parse import urlparse

import httpx

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field


# ==================================================
# 1. CAU HINH TRO LY SMARTLEARNING
# ==================================================

logger = logging.getLogger("smartlearning.assistant")

CONTEXT_STORE = {}
RATE_STORE = {}
LOCK = RLock()

CONTEXT_TTL = 3600
MAX_QUESTIONS = 8

ALLOWED_TERMS = (
    "đánh giá", "danh gia",
    "tư vấn", "tu van",
    "lộ trình", "lo trinh",
    "học", "hoc",
    "điểm", "diem",
    "bài", "bai",
    "kiến thức", "kien thuc",
    "tiến bộ", "tien bo",
    "kết quả", "ket qua",
    "ôn tập", "on tap",
    "tại sao", "tai sao",
    "vì sao", "vi sao",
    "kế hoạch", "ke hoach",
    "thời gian", "thoi gian",
    "phút", "phut",
    "ngày", "ngay",
    "tuần", "tuan",
    "yếu", "yeu",
    "cải thiện", "cai thien",
    "chủ đề", "chu de",
    "bắt đầu", "bat dau",
    "nên", "nen",
    "sao", "thế nào", "the nao",
)


# ==================================================
# 2. DU LIEU CAU HOI
# ==================================================

class AskRequest(BaseModel):
    assessment_context_id: str | None = None
    scope: str | None = None
    chapter_id: str | None = None
    course_id: str = Field(
        min_length=5,
        max_length=255
    )

    question: str = Field(
        min_length=3,
        max_length=800
    )


# ==================================================
# 3. XU LY DU LIEU AN TOAN
# ==================================================

def clean_text(value, maximum=7000):
    text = str(value or "")

    text = re.sub(
        r"[\x00-\x1f\x7f]",
        " ",
        text
    )

    return text[:maximum].strip()


def safe_practice_value(value, depth=0):
    if depth > 4:
        return None
    if isinstance(value, str):
        return clean_text(value, 3000)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, list):
        return [safe_practice_value(item, depth + 1) for item in value[:20]]
    if isinstance(value, dict):
        return {clean_text(key, 80): safe_practice_value(item, depth + 1)
                for key, item in list(value.items())[:30] if isinstance(key, str)}
    return None


def cleanup_expired():
    now = time.monotonic()

    for key, item in list(CONTEXT_STORE.items()):
        if now - item["created_at"] >= CONTEXT_TTL:
            CONTEXT_STORE.pop(key, None)
            RATE_STORE.pop(key, None)


# ==================================================
# 4. LUU NGU CANH DANH GIA
# ==================================================

def save_assessment_context(
    session_id,
    username,
    course_id,
    result,
    student_data,
    ora_items=None,
):
    """
    Duoc main.py goi sau khi AI danh gia thanh cong.

    Chi luu du lieu can thiet cho tro ly.
    Khong thay doi database Open edX.
    """

    scope = student_data.get("scope")
    chapter_id = student_data.get("chapter_id") if scope == "chapter" else None
    if scope not in ("course", "chapter") or (scope == "chapter" and not chapter_id):
        return None

    questions = student_data.get("questions", [])

    practice_items = []
    if scope == "chapter" and isinstance(ora_items, list):
        reports = {
            row.get("question_id"): row
            for envelope in result.get("ora_results", [])
            if isinstance(envelope, dict)
            for row in envelope.get("result", {}).get("danh_gia", [])
            if isinstance(row, dict)
        }
        roadmaps = {
            row.get("question_id"): row
            for envelope in result.get("ora_results", [])
            if isinstance(envelope, dict)
            for row in envelope.get("result", {}).get("lo_trinh", [])
            if isinstance(row, dict)
        }
        for item in ora_items[:20]:
            if not isinstance(item, dict) or item.get("status") != "evaluated":
                continue
            block_id = item.get("block_id")
            diagnosis = reports.get(block_id)
            roadmap = roadmaps.get(block_id)
            if not isinstance(block_id, str) or not diagnosis or not roadmap:
                continue
            practice_items.append({
                "block_id": block_id,
                "title": clean_text(item.get("title"), 200),
                "prompts": safe_practice_value(item.get("prompts", [])),
                "rubric": safe_practice_value(item.get("rubric", [])),
                "diagnosis": safe_practice_value(diagnosis),
                "steps": safe_practice_value(roadmap.get("steps", [])),
            })

    context = {
        "assessment": clean_text(
            result.get("assessment")
        ),
        "learning_path": clean_text(
            result.get("learning_path")
        ),
        "total_questions": student_data.get(
            "total_questions", 0
        ),
        "graded_questions": student_data.get(
            "attempted_questions", 0
        ),
        "earned_points": student_data.get(
            "earned_on_attempted", 0
        ),
        "possible_points": student_data.get(
            "possible_on_attempted", 0
        ),
        "graded_topics": [
            {
                "title": clean_text(
                    question.get("question_title"),
                    100
                ),
                "earned": question.get("earned"),
                "possible": question.get("possible"),
            }
            for question in questions
            if (
                isinstance(question, dict)
                and question.get("earned") is not None
            )
        ][:35],
        # Session-bound reference material only; never retain the submitted essay itself.
        "practice_items": practice_items[:20],
    }

    with LOCK:
        cleanup_expired()
        context_id = secrets.token_urlsafe(32)
        while context_id in CONTEXT_STORE:
            context_id = secrets.token_urlsafe(32)
        CONTEXT_STORE[context_id] = {
            "session_id": session_id,
            "username": username,
            "course_id": course_id,
            "scope": scope,
            "chapter_id": chapter_id,
            "created_at": time.monotonic(),
            "data": context,
        }
    return context_id


# ==================================================
# 5. XOA VA KIEM TRA NGU CANH
# ==================================================

def clear_assistant_session(session_id):
    if not session_id:
        return

    with LOCK:
        for context_id, entry in list(CONTEXT_STORE.items()):
            if entry["session_id"] == session_id:
                CONTEXT_STORE.pop(context_id, None)
                RATE_STORE.pop(context_id, None)


def require_assessment_context(context_id, session_id, username, course_id, scope, chapter_id):
    message = "Hãy tạo lại đánh giá AI cho phạm vi đang chọn để tiếp tục hỏi trợ lý."
    if not context_id:
        raise HTTPException(
            status_code=409,
            detail={"code": "assessment_context_required", "message": message},
        )

    with LOCK:
        cleanup_expired()
        entry = CONTEXT_STORE.get(context_id)
        if (
            entry is not None
            and entry["session_id"] == session_id
            and entry["username"] == username
            and entry["course_id"] == course_id
            and entry["scope"] == scope
            and entry["chapter_id"] == chapter_id
        ):
            return entry

    # Use one error for unavailable and foreign IDs without revealing ownership.
    raise HTTPException(
        status_code=409,
        detail={"code": "assessment_context_unavailable", "message": message},
    )


# ==================================================
# 6. DOC PHAN HOI N8N
# ==================================================

def extract_n8n_answer(response):
    """
    Ho tro cac dang phan hoi pho bien:

    {"answer": "...", "provider": "deepseek"}

    [{"answer": "..."}]

    {"data": {"answer": "..."}}

    JSON object duoc tra ve duoi dang chuoi.

    Neu n8n tra HTML, chuoi rong hoac JSON
    khong co answer thi bao loi.
    """

    try:
        data = response.json()
    except ValueError as error:
        raise ValueError(
            "n8n không trả về JSON hợp lệ."
        ) from error

    for _ in range(4):
        if isinstance(data, str):
            try:
                data = json.loads(data)
                continue
            except ValueError as error:
                raise ValueError(
                    "Phản hồi n8n là chuỗi, "
                    "không phải JSON có trường answer."
                ) from error

        if isinstance(data, list):
            if not data:
                raise ValueError(
                    "n8n trả về danh sách rỗng."
                )

            data = data[0]
            continue

        if isinstance(data, dict):
            answer = data.get("answer")

            if (
                isinstance(answer, str)
                and answer.strip()
            ):
                provider = data.get(
                    "provider",
                    "deepseek"
                )

                if not isinstance(provider, str):
                    provider = "deepseek"

                return {
                    "answer": answer.strip()[:5000],
                    "provider": provider[:40],
                }

            nested = data.get("data")

            if isinstance(nested, (dict, list)):
                data = nested
                continue

            nested = data.get("json")

            if isinstance(nested, (dict, list)):
                data = nested
                continue

        break

    raise ValueError(
        "n8n không trả về trường answer hợp lệ."
    )


# ==================================================
# 7. XU LY N8N HTTP ERROR
# ==================================================

def raise_n8n_http_error(response):
    status = response.status_code

    logger.warning(
        "SmartLearning n8n HTTP status=%s",
        status
    )

    if status in (401, 403):
        raise HTTPException(
            status_code=502,
            detail=(
                "n8n từ chối xác thực Webhook. "
                "Hãy kiểm tra SMARTLEARNING_N8N_WEBHOOK_SECRET "
                "trong .env và Header Auth của node Webhook."
            ),
        )

    if status == 404:
        raise HTTPException(
            status_code=502,
            detail=(
                "Không tìm thấy Production Webhook n8n. "
                "Kiểm tra workflow đã Published và "
                "đường dẫn smartlearning-explain."
            ),
        )

    if status == 429:
        raise HTTPException(
            status_code=503,
            detail=(
                "Trợ lý AI đang bị giới hạn số yêu cầu. "
                "Vui lòng thử lại sau."
            ),
        )

    if status in (502, 503, 504):
        raise HTTPException(
            status_code=503,
            detail=(
                "Dịch vụ trợ lý AI đang tạm thời "
                "không sẵn sàng. Kiểm tra execution "
                "mới nhất của n8n."
            ),
        )

    raise HTTPException(
        status_code=502,
        detail=(
            f"Workflow n8n trả lỗi HTTP {status}. "
            "Kiểm tra lần chạy mới nhất trong Executions."
        ),
    )


# ==================================================
# 8. KIEM TRA URL WEBHOOK
# ==================================================

def get_webhook_config():
    url = os.getenv(
        "SMARTLEARNING_N8N_WEBHOOK_URL", ""
    ).strip()

    secret = os.getenv(
        "SMARTLEARNING_N8N_WEBHOOK_SECRET", ""
    ).strip()

    parsed = urlparse(url)

    # Chi cho phep giao tiep toi n8n local.
    # Khong nhan URL ngoai de tranh SSRF.
    valid_url = (
        parsed.scheme == "http"
        and parsed.hostname in (
            "127.0.0.1",
            "localhost"
        )
        and parsed.port == 15678
        and parsed.path == "/webhook/smartlearning-explain"
        and not parsed.username
        and not parsed.password
        and not parsed.query
        and not parsed.fragment
    )

    if not valid_url or not secret:
        raise HTTPException(
            status_code=503,
            detail=(
                "Chưa cấu hình đúng Webhook n8n "
                "trong file .env."
            ),
        )

    return url, secret


# ==================================================
# 9. GIOI HAN SO CAU HOI
# ==================================================

def reserve_question(key):
    now = time.monotonic()

    with LOCK:
        recent = RATE_STORE.setdefault(
            key,
            deque()
        )

        while recent and now - recent[0] >= 3600:
            recent.popleft()

        if len(recent) >= MAX_QUESTIONS:
            raise HTTPException(
                status_code=429,
                detail=(
                    "Đã đạt giới hạn 8 câu hỏi "
                    "trong một giờ."
                ),
            )

        recent.append(now)

        remaining = MAX_QUESTIONS - len(recent)

    return now, remaining


def refund_question(key, marker):
    with LOCK:
        recent = RATE_STORE.get(key)

        if recent is not None:
            try:
                recent.remove(marker)
            except ValueError:
                pass


# ==================================================
# 10. ROUTER TRO LY SINH VIEN
# ==================================================

def make_assistant_router(
    get_current_user,
    resolve_course,
):
    router = APIRouter(
        prefix="/api/me/assistant",
        tags=["SmartLearning Student Assistant"],
    )

    @router.get("/status")
    def assistant_status(
        request: Request,
        course_id: str,
        assessment_context_id: str | None = None,
        scope: str | None = None,
        chapter_id: str | None = None,
        user=Depends(get_current_user),
    ):
        course = resolve_course(
            user,
            course_id
        )

        session_id = request.session.get(
            "session_id"
        )

        require_assessment_context(
            assessment_context_id, session_id, user["username"], course, scope, chapter_id,
        )

        return {"ready": True, "message": "Trợ lý đã sẵn sàng."}

    @router.post("/ask")
    async def assistant_ask(
        payload: AskRequest,
        request: Request,
        user=Depends(get_current_user),
    ):
        # Phai dang nhap va co quyen voi khoa hoc.
        course = resolve_course(
            user,
            payload.course_id,
        )

        session_id = request.session.get(
            "session_id"
        )

        context_entry = require_assessment_context(
            payload.assessment_context_id,
            session_id,
            user["username"],
            course,
            payload.scope,
            payload.chapter_id,
        )

        question = payload.question.strip()

        if not any(
            term in question.casefold()
            for term in ALLOWED_TERMS
        ):
            return {
                "answer": (
                    "Tôi chỉ hỗ trợ giải thích kết quả "
                    "đánh giá và lộ trình học tập của "
                    "khóa học đang chọn."
                ),
                "remaining": None,
                "out_of_scope": True,
                "provider": "smartlearning",
            }

        webhook_url, webhook_secret = (
            get_webhook_config()
        )

        key = payload.assessment_context_id

        marker, remaining = reserve_question(
            key
        )

        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(
                    50.0,
                    connect=10.0
                ),
                follow_redirects=False,
                trust_env=False,
            ) as client:

                response = await client.post(
                    webhook_url,
                    headers={
                        "X-SmartLearning-Key": webhook_secret
                    },
                    json={
                        "question": question,
                        "context": context_entry["data"],
                    },
                )

            if response.status_code >= 400:
                raise_n8n_http_error(response)

            try:
                parsed = extract_n8n_answer(
                    response
                )
            except ValueError as error:
                logger.warning(
                    "Invalid n8n response: %s",
                    str(error)
                )

                raise HTTPException(
                    status_code=502,
                    detail=(
                        "n8n đã nhận yêu cầu nhưng "
                        "phản hồi không có trường answer "
                        "hợp lệ. Kiểm tra node "
                        "Respond with answer."
                    ),
                ) from error

            return {
                "answer": parsed["answer"],
                "provider": parsed["provider"],
                "remaining": remaining,
                "out_of_scope": False,
            }

        except httpx.TimeoutException as error:
            refund_question(key, marker)

            logger.warning(
                "n8n request timed out"
            )

            raise HTTPException(
                status_code=504,
                detail=(
                    "Trợ lý AI phản hồi quá lâu. "
                    "Vui lòng gửi lại câu hỏi."
                ),
            ) from error

        except httpx.RequestError as error:
            refund_question(key, marker)

            logger.warning(
                "n8n request failed: %s",
                type(error).__name__
            )

            raise HTTPException(
                status_code=502,
                detail=(
                    "Không kết nối được n8n. "
                    "Kiểm tra dịch vụ tại "
                    "127.0.0.1:15678."
                ),
            ) from error

        except HTTPException:
            refund_question(key, marker)
            raise

        except Exception:
            refund_question(key, marker)

            logger.exception(
                "Unexpected SmartLearning assistant error"
            )

            raise HTTPException(
                status_code=500,
                detail=(
                    "Trợ lý gặp lỗi xử lý ngoài dự kiến."
                ),
            )

    return router
