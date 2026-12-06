import sqlite3
import pytest
from contextlib import contextmanager

from fastapi import FastAPI
from fastapi.testclient import TestClient
from itsdangerous import URLSafeSerializer

import study_plans

@pytest.fixture
def allow_memory_database(pytestconfig):
    allowed = pytestconfig.smartlearning_test_databases
    allowed.update((":memory:", b":memory:"))
    try:
        yield
    finally:
        allowed.difference_update((":memory:", b":memory:"))
@contextmanager
def memory_database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""
            CREATE TABLE study_plans (
                id INTEGER PRIMARY KEY, username TEXT NOT NULL, course_id TEXT NOT NULL,
                scope TEXT NOT NULL, chapter_id TEXT, history_id INTEGER NOT NULL,
                learning_path TEXT NOT NULL, created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL, tasks TEXT NOT NULL
            );
            CREATE TABLE study_plan_create_requests (
                username TEXT NOT NULL, request_key TEXT NOT NULL, payload_hash TEXT NOT NULL,
                plan_id INTEGER NOT NULL, PRIMARY KEY(username, request_key)
            );
        """)
        yield db
    finally:
        db.close()

def test_course_advice_plan_rejects_chapter_assessment_without_database_migration(
    monkeypatch, allow_memory_database
):
    monkeypatch.setattr(study_plans, "database", memory_database)
    source = {
        "course_id": "course-v1:test+demo+2026",
        "scope": "chapter",
        "chapter_id": "chapter-1",
        "learning_path": "Ôn tập nội dung chương.",
    }
    app = FastAPI()
    app.include_router(study_plans.make_study_plan_router(
        get_current_user=lambda: {"username": "student-test"},
        resolve_course=lambda user, course_id: course_id,
        get_assessment=lambda username, record_id: source,
        roadmap_secret="test-only-roadmap-secret",
    ))
    response = TestClient(app).post(
            "/api/me/study-plans",
            headers={"Idempotency-Key": "a" * 32},
            json={
                "course_id": source["course_id"],
                "scope": source["scope"],
                "chapter_id": source["chapter_id"],
                "history_id": 1,
                "plan_kind": "course_advice",
                "tasks": ["Ôn tập"],
                "roadmap_source": "signed-source-present",
                "step_ids": ["b" * 24],
            },
        )
    assert response.status_code == 422
    assert "toàn khóa" in response.json()["detail"]


def test_legacy_plan_payload_defaults_to_personal():
    payload = study_plans.NewPlan.model_validate({
        "course_id": "course-v1:test+demo+2026",
        "scope": "course",
        "history_id": 1,
        "tasks": ["Ôn tập"],
    })
    assert payload.plan_kind == "personal"
