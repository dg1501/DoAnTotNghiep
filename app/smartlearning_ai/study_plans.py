"""Student study plans, stored separately from assessment history."""

import hashlib
import re
import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from itsdangerous import BadSignature, URLSafeSerializer
from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request
from fastapi.responses import RedirectResponse
from course_content import CourseContentProvider, OpenEdxContentProvider, check_unit_key, provider_call
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

DB_PATH = Path(__file__).with_name("smartlearning_study_plans.sqlite3")
MAX_BODY = 32768
MAX_SQLITE_ID = 2**63 - 1
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Note = Annotated[str, StringConstraints(max_length=1000)]
Scope = Literal["course", "chapter"]


class GeneratePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=1, max_length=255)
    history_id: int = Field(gt=0, le=MAX_SQLITE_ID, strict=True)


class GeneratedPlanTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str
    title: Title


class GeneratedStudyPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[GeneratedPlanTask] = Field(min_length=1, max_length=20)


class NewPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=1, max_length=255)
    scope: Scope
    chapter_id: str | None = Field(default=None, min_length=1, max_length=512)
    history_id: int = Field(gt=0, le=MAX_SQLITE_ID, strict=True)
    plan_kind: Literal["personal", "course_advice"] = "personal"
    tasks: list[Title] = Field(min_length=1, max_length=20)
    roadmap_source: str | None = Field(default=None, max_length=24576)
    step_ids: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{24}$")] | None] | None = Field(
        default=None, max_length=20)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completed: bool | None = Field(default=None, strict=True)
    note: Note | None = None


class LearningLinkUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content_id: str | None = Field(min_length=1, max_length=512)


def task_in(plan, task_id):
    task = next((item for item in plan["tasks"] if item["id"] == task_id), None)
    if task is None:
        raise HTTPException(404, "Không tìm thấy nhiệm vụ.")
    return task


def validated_body(model):
    async def read(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
            raise HTTPException(415, "Gửi dữ liệu kế hoạch bằng JSON.")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BODY:
                raise HTTPException(413, "Nội dung kế hoạch quá lớn.")
            body.extend(chunk)
        try:
            return model.model_validate_json(body)
        except ValidationError:
            raise HTTPException(422, "Dữ liệu kế hoạch hoặc nhiệm vụ không hợp lệ.") from None

    return read


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def database():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS study_plans (
                    id INTEGER PRIMARY KEY,
                    username TEXT NOT NULL,
                    course_id TEXT NOT NULL,
                    scope TEXT NOT NULL CHECK (scope IN ('course', 'chapter')),
                    chapter_id TEXT,
                    history_id INTEGER NOT NULL,
                    learning_path TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    tasks TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE INDEX IF NOT EXISTS study_plans_owner_scope
                ON study_plans(username, course_id, scope, chapter_id, id)
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS study_plan_create_requests (
                    username TEXT NOT NULL,
                    request_key TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    plan_id INTEGER NOT NULL REFERENCES study_plans(id),
                    PRIMARY KEY (username, request_key)
                )
            """)
            yield db
    finally:
        db.close()


def public_plan(row):
    plan = dict(row)
    del plan["username"]
    plan["tasks"] = json.loads(plan["tasks"])
    return plan


def own_plan(db, username, plan_id):
    if not 0 < plan_id <= MAX_SQLITE_ID:
        raise HTTPException(404, "Không tìm thấy kế hoạch.")
    row = db.execute(
        "SELECT * FROM study_plans WHERE id = ? AND username = ?", (plan_id, username)
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Không tìm thấy kế hoạch.")
    return row


def check_scope(scope, chapter_id):
    if (scope == "chapter") != bool(chapter_id and chapter_id.strip()):
        raise HTTPException(400, "Phạm vi kế hoạch không hợp lệ.")
    if scope == "course" and chapter_id is not None:
        raise HTTPException(400, "Phạm vi toàn khóa không nhận mã chương.")


def make_study_plan_router(get_current_user, resolve_course, get_assessment, *,
                           content_provider: CourseContentProvider | None = None, roadmap_secret: str | None = None):
    provider = OpenEdxContentProvider() if content_provider is None else content_provider

    def require_provider():
        if content_provider is None:
            provider.unavailable()

    def accessible_unit(user, course_id, content_id):
        check_unit_key(course_id, content_id)
        unit = provider_call(provider.validate_content_access, user, course_id, content_id)
        if unit is None or unit.content_id != content_id or unit.course_id != course_id:
            raise HTTPException(503, "Không thể xác minh quyền xem bài học.")
        return unit
    router = APIRouter(prefix="/api/me", tags=["study plans"])

    @router.get("/study-plans")
    def list_plans(course_id: Annotated[str, Query(min_length=1, max_length=255)], scope: Scope = "course", chapter_id: str | None = None,
                   user=Depends(get_current_user)):
        check_scope(scope, chapter_id)
        resolve_course(user, course_id)
        with database() as db:
            rows = db.execute("""
                SELECT * FROM study_plans WHERE username = ? AND course_id = ?
                    AND scope = ? AND chapter_id IS ? ORDER BY id DESC
            """, (user["username"], course_id, scope, chapter_id)).fetchall()
        return {"items": [public_plan(row) for row in rows]}

    @router.post("/study-plans/generate")
    def generate_plan(payload=Depends(validated_body(GeneratePlanRequest)), user=Depends(get_current_user)):
        from ai_engine.course_qwen_provider import configured_course_provider
        from ai_engine.assessment_provider import ProviderError
        from course_learning import _gemini_json
        resolve_course(user, payload.course_id)
        source = get_assessment(user["username"], payload.history_id)
        if not source or source.get("course_id") != payload.course_id or source.get("scope") != "course":
            raise HTTPException(404, "Không tìm thấy đánh giá toàn khóa hợp lệ.")
        advice = (source.get("advice_variants") or {}).get("qwen")
        if not advice or advice.get("revision") != 2 or (advice.get("ai_metadata") or {}).get("provider") != "qwen":
            raise HTTPException(409, "Cần hoàn thành tư vấn Qwen trước khi tạo kế hoạch.")
        roadmap = advice.get("roadmap") or []
        components = (advice.get("ai_metadata") or {}).get("components") or {}
        if any(components.get(name, {}).get("provider") != "qwen" for name in ("direction", "methods", "roadmap")):
            raise HTTPException(409, "Cần cập nhật tư vấn bằng Qwen.")
        valid_ids = {phase["id"] for phase in roadmap}
        if not valid_ids or len(valid_ids) > 20:
            raise HTTPException(422, "Lộ trình tư vấn không hợp lệ.")
        try:
            gemini = configured_course_provider("gemini")
            generated = _gemini_json(gemini, "Bạn là trợ lý lập kế hoạch học tập. Chuyển từng giai đoạn trong lộ trình thành một nhiệm vụ cụ thể bằng tiếng Việt, tối đa 160 ký tự. Giữ nguyên step_id, không thêm kiến thức ngoài lộ trình, không bỏ sót giai đoạn. Chỉ trả JSON đúng schema.", {"roadmap": [{**phase, "step_id": phase["id"]} for phase in roadmap]}, GeneratedStudyPlan)
        except ProviderError as exc:
            raise HTTPException(exc.status, exc.detail) from None
        ids = [task.step_id for task in generated.tasks]
        if len(ids) != len(valid_ids) or set(ids) != valid_ids:
            raise HTTPException(502, "Kế hoạch AI chưa khớp lộ trình tư vấn.")
        return {"history_id": payload.history_id, "tasks": [task.model_dump() for task in generated.tasks], "ai_metadata": {"provider": "gemini", "model": gemini.model}}

    @router.post("/study-plans", status_code=201)
    def create_plan(
        request_key: Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-f0-9]{32}$")],
        user=Depends(get_current_user),
        payload=Depends(validated_body(NewPlan)),
    ):
        check_scope(payload.scope, payload.chapter_id)
        resolve_course(user, payload.course_id)
        username = user["username"]
        source = get_assessment(username, payload.history_id)
        exclude = {name for name in ("roadmap_source", "step_ids") if getattr(payload, name) is None}
        payload_hash = hashlib.sha256(payload.model_dump_json(exclude=exclude).encode("utf-8")).hexdigest()
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("""
                SELECT payload_hash, plan_id FROM study_plan_create_requests
                WHERE username = ? AND request_key = ?
            """, (username, request_key)).fetchone()
            if previous is not None and previous["payload_hash"] != payload_hash:
                raise HTTPException(409, "Yêu cầu lưu này đã được dùng với nội dung khác.")
            if source is None:
                raise HTTPException(404, "Không tìm thấy bản đánh giá.")
            if (source["course_id"], source["scope"], source["chapter_id"]) != (
                payload.course_id, payload.scope, payload.chapter_id
            ):
                raise HTTPException(400, "Bản đánh giá không thuộc phạm vi đã chọn.")
            path = source.get("learning_path")
            if payload.plan_kind == "course_advice":
                saved_advice = source.get("advice")
                if not isinstance(saved_advice, dict) or saved_advice.get("revision") != 2:
                    raise HTTPException(422, "Chưa có tư vấn toàn khóa hợp lệ cho kế hoạch AI.")
                path = saved_advice.get("direction")
            if not isinstance(path, str) or not path.strip():
                raise HTTPException(422, "Bản đánh giá chưa có lộ trình học tập.")
            if payload.plan_kind == "course_advice" and (
                payload.scope != "course" or payload.chapter_id is not None
                or not payload.roadmap_source or payload.step_ids is None
            ):
                raise HTTPException(422, "Kế hoạch AI cần lộ trình từ đánh giá toàn khóa hợp lệ.")
            if previous is not None:
                return public_plan(own_plan(db, username, previous["plan_id"]))
            links = {}
            if payload.roadmap_source is not None or payload.step_ids is not None:
                if (not roadmap_secret or not payload.roadmap_source or payload.step_ids is None
                        or len(payload.step_ids) != len(payload.tasks)):
                    raise HTTPException(422, "Nguồn nhiệm vụ từ lộ trình không hợp lệ.")
                try:
                    owner, history_id, links = URLSafeSerializer(
                        roadmap_secret, salt="study-plan-roadmap-v1").loads(payload.roadmap_source)
                except BadSignature:
                    raise HTTPException(422, "Nguồn lộ trình không xác thực được.") from None
                chosen = [step_id for step_id in payload.step_ids if step_id is not None]
                if (owner != username or history_id != payload.history_id
                        or len(chosen) != len(set(chosen)) or any(step_id not in links for step_id in chosen)):
                    raise HTTPException(422, "Nhiệm vụ không thuộc lộ trình của bản đánh giá này.")
            timestamp = now()
            tasks = [{"id": index, "title": title, "completed": False, "note": "", "updated_at": timestamp}
                     for index, title in enumerate(payload.tasks, start=1)]
            if payload.step_ids is not None:
                for task, step_id in zip(tasks, payload.step_ids, strict=True):
                    if step_id is not None:
                        task["roadmap"] = {"step_id": step_id, **links[step_id]}
            plan_id = db.execute("""
                INSERT INTO study_plans
                    (username, course_id, scope, chapter_id, history_id, learning_path, created_at, updated_at, tasks)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (username, payload.course_id, payload.scope, payload.chapter_id,
                  payload.history_id, path, timestamp, timestamp, json.dumps(tasks, ensure_ascii=False))).lastrowid
            db.execute("""
                INSERT INTO study_plan_create_requests (username, request_key, payload_hash, plan_id)
                VALUES (?, ?, ?, ?)
            """, (username, request_key, payload_hash, plan_id))
            return public_plan(own_plan(db, username, plan_id))

    @router.get("/study-plans/{plan_id}")
    def get_plan(plan_id: int, user=Depends(get_current_user)):
        with database() as db:
            plan = public_plan(own_plan(db, user["username"], plan_id))
        resolve_course(user, plan["course_id"])
        return plan

    @router.patch("/study-plans/{plan_id}/tasks/{task_id}")
    def update_task(plan_id: int, task_id: int, user=Depends(get_current_user),
                    payload=Depends(validated_body(TaskUpdate))):
        username = user["username"]
        updates = payload.model_dump(exclude_unset=True)
        if not updates or any(value is None for value in updates.values()):
            raise HTTPException(422, "Cần trạng thái hoàn thành hoặc ghi chú hợp lệ.")

        with database() as db:
            course_id = own_plan(db, username, plan_id)["course_id"]
        resolve_course(user, course_id)
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = public_plan(own_plan(db, username, plan_id))
            task = next((task for task in plan["tasks"] if task["id"] == task_id), None)
            if task is None:
                raise HTTPException(404, "Không tìm thấy nhiệm vụ.")
            timestamp = now()
            task.update(updates, updated_at=timestamp)
            plan["updated_at"] = timestamp
            db.execute("UPDATE study_plans SET tasks = ?, updated_at = ? WHERE id = ? AND username = ?",
                       (json.dumps(plan["tasks"], ensure_ascii=False), timestamp, plan_id, username))
        return plan

    @router.get("/course-content")
    def course_content(course_id: Annotated[str, Query(min_length=1, max_length=255)],
                       user=Depends(get_current_user)):
        require_provider()
        resolve_course(user, course_id)
        chapters = provider_call(provider.list_accessible_content, user, course_id)
        return {"course_id": course_id, "chapters": chapters}

    def read_task(user, plan_id, task_id):
        with database() as db:
            plan = public_plan(own_plan(db, user["username"], plan_id))
        require_provider()
        resolve_course(user, plan["course_id"])
        return plan["course_id"], task_in(plan, task_id)

    @router.patch("/study-plans/{plan_id}/tasks/{task_id}/learning-link")
    def update_link(plan_id: int, task_id: int, user=Depends(get_current_user),
                    payload=Depends(validated_body(LearningLinkUpdate))):
        course_id, _ = read_task(user, plan_id, task_id)
        metadata = None
        if payload.content_id is not None:
            metadata = asdict(accessible_unit(user, course_id, payload.content_id))
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            plan = public_plan(own_plan(db, user["username"], plan_id))
            task = task_in(plan, task_id)
            if task.get("learning_link") != metadata:
                timestamp = now()
                task.update(learning_link=metadata, updated_at=timestamp)
                plan["updated_at"] = timestamp
                db.execute("UPDATE study_plans SET tasks = ?, updated_at = ? WHERE id = ? AND username = ?",
                           (json.dumps(plan["tasks"], ensure_ascii=False), timestamp, plan_id, user["username"]))
            return plan

    @router.get("/study-plans/{plan_id}/tasks/{task_id}/learning-link/open")
    def open_link(plan_id: int, task_id: int, user=Depends(get_current_user)):
        course_id, task = read_task(user, plan_id, task_id)
        metadata = task.get("learning_link")
        if not metadata:
            raise HTTPException(404, "Nhiệm vụ chưa có bài học liên kết.")
        content_id = metadata["content_id"]
        accessible_unit(user, course_id, content_id)
        target = provider_call(provider.resolve_learning_url, user, course_id, content_id)
        # No external LMS origin is authorized until the sandbox work is complete.
        if not isinstance(target, str) or not re.fullmatch(r"/api/me/test-lessons/[a-zA-Z0-9_-]+", target):
            raise HTTPException(503, "Địa chỉ bài học chưa được xác minh.")
        return RedirectResponse(target, status_code=303, headers={"Cache-Control": "no-store"})

    return router

