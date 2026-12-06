"""Run with the backend virtualenv: python -B smartlearning_ai/tests/offline_roadmap22.py."""
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from itsdangerous import URLSafeSerializer
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import study_plans
from course_content import CourseUnit

COURSE = "course-v1:Fixture+Learn+Run"
OTHER = "course-v1:Fixture+Other+Run"
CHAPTER = "block-v1:Fixture+Learn+Run+type@chapter+block@chapter"
SEQUENTIAL = "block-v1:Fixture+Learn+Run+type@sequential+block@section"
OPEN, LOCKED, FUTURE = (
    "block-v1:Fixture+Learn+Run+type@vertical+block@" + name
    for name in ("open", "locked", "future")
)
FOREIGN = "block-v1:Fixture+Other+Run+type@vertical+block@open"
PLANS = "/api/me/study-plans"
CATALOG = "/api/me/course-content"


class FixtureContentProvider:
    """Test-only content and enrollment. URLs never point outside TestClient."""

    allowed = True
    failed = False
    target = "/api/me/test-lessons/open"

    def list_accessible_content(self, user, course_id):
        self.validate_content_access(user, course_id, OPEN)
        return [{"chapter_id": CHAPTER, "chapter_name": "Fixture chapter",
                 "lessons": [{"content_id": OPEN, "lesson_title": "Fixture unit", "sequential_id": SEQUENTIAL}]}]

    def validate_content_access(self, user, course_id, content_id):
        if self.failed:
            raise RuntimeError("Private fixture error")
        if not self.allowed or user["username"] == "unenrolled":
            raise HTTPException(403)
        if course_id != COURSE or content_id not in {OPEN, LOCKED, FUTURE}:
            raise HTTPException(404)
        if content_id in {LOCKED, FUTURE}:
            raise HTTPException(404)
        return CourseUnit(OPEN, COURSE, CHAPTER, "Fixture unit")

    def resolve_learning_url(self, user, course_id, content_id):
        return self.target


def authenticate(request: Request):
    username = request.headers.get("X-Fixture-User")
    if not username:
        raise HTTPException(401)
    return {"username": username}


def resolve_course(user, course_id):
    if user["username"] == "unenrolled" or course_id != COURSE:
        raise HTTPException(403)
    return course_id


def history(username, record_id):
    if username == "student" and record_id == 1:
        return {"course_id": COURSE, "scope": "course", "chapter_id": None, "learning_path": "Fixture roadmap"}
    return None


def app_for(provider=None, course_resolver=resolve_course):
    app = FastAPI()
    app.include_router(study_plans.make_study_plan_router(authenticate, course_resolver, history,
                                                         content_provider=provider, roadmap_secret="synthetic-roadmap-secret"))
    if provider is not None:
        @app.get("/api/me/test-lessons/open")
        def fixture_lesson():
            return {"title": "Fixture unit"}
    return app


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        scratch = Path.cwd() / f"roadmap22-test-{uuid4().hex}.sqlite3"
        self.addCleanup(scratch.unlink, missing_ok=True)
        self.enterContext(patch.object(study_plans, "DB_PATH", scratch))
        self.provider = FixtureContentProvider()
        self.client = self.enterContext(TestClient(app_for(self.provider)))
        self.client.headers["X-Fixture-User"] = "student"
        self.key = uuid4().hex
        self.body = {"course_id": COURSE, "scope": "course", "history_id": 1, "tasks": ["Fixture task"]}
        response = self.client.post(PLANS, json=self.body, headers={"Idempotency-Key": self.key})
        self.assertEqual(response.status_code, 201, response.text)
        self.plan = PLANS + "/" + str(response.json()["id"])
        self.task = self.plan + "/tasks/1"
        self.link = self.task + "/learning-link"

    def test_verified_roadmap_link_survives_retry_and_checklist_update(self):
        step = "a" * 24
        link = {"question_id": "synthetic", "finding_ids": ["finding-one", "finding-two"]}
        signer = URLSafeSerializer("synthetic-roadmap-secret", salt="study-plan-roadmap-v1")
        token = signer.dumps(["student", 1, {step: link}])
        payload = {**self.body, "roadmap_source": token, "step_ids": [step]}
        for invalid in ({**payload, "step_ids": ["b" * 24]},
                        {**payload, "roadmap_source": token + "invalid"},
                        {**payload, "roadmap_source": signer.dumps(["other", 1, {step: link}])},
                        {**payload, "tasks": ["A", "B"], "step_ids": [step, step]}):
            self.assertEqual(self.client.post(
                PLANS, json=invalid, headers={"Idempotency-Key": uuid4().hex}).status_code, 422)
        headers = {"Idempotency-Key": uuid4().hex}
        response = self.client.post(PLANS, json=payload, headers=headers)
        self.assertEqual(response.status_code, 201, response.text)
        plan = response.json()
        replay = self.client.post(PLANS, json=payload, headers=headers)
        self.assertEqual(replay.json()["id"], plan["id"])
        path = PLANS + "/" + str(plan["id"])
        self.assertEqual(self.client.patch(path + "/tasks/1", json={"completed": True}).status_code, 200)
        task = self.client.get(path).json()["tasks"][0]
        self.assertTrue(task["completed"])
        self.assertEqual(task["roadmap"], {"step_id": step, **link})

    def test_catalog_and_identity(self):
        params = {"course_id": COURSE}
        self.assertEqual(TestClient(app_for(self.provider)).get(CATALOG, params=params).status_code, 401)
        self.assertEqual(self.client.get(CATALOG, params=params, headers={"X-Fixture-User": "unenrolled"}).status_code, 403)
        chapters = self.client.get(CATALOG, params=params).json()["chapters"]
        self.assertEqual([unit["content_id"] for chapter in chapters for unit in chapter["lessons"]], [OPEN])
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN},
                                           headers={"X-Fixture-User": "other"}).status_code, 404)
        self.assertEqual(self.client.patch(PLANS + "/999/tasks/1/learning-link",
                                           json={"content_id": OPEN}).status_code, 404)

    def test_restricted_ids_and_url(self):
        for value in (FOREIGN, LOCKED, FUTURE, OPEN + "-missing"):
            with self.subTest(value=value):
                self.assertEqual(self.client.patch(self.link, json={"content_id": value}).status_code, 404)
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN, "url": "https://invalid.test"}).status_code, 422)

    def test_legacy_concurrent_patch_and_unlink(self):
        legacy = self.client.get(self.plan).json()["tasks"][0]
        self.assertNotIn("learning_link", legacy)
        updates = [(self.link, {"content_id": OPEN}), (self.task, {"note": "Keep"}), (self.task, {"completed": True})]
        with ThreadPoolExecutor(max_workers=3) as pool:
            statuses = list(pool.map(lambda args: self.client.patch(args[0], json=args[1]).status_code, updates))
        self.assertEqual(statuses, [200, 200, 200])
        task = self.client.get(self.plan).json()["tasks"][0]
        self.assertEqual((task["learning_link"]["content_id"], task["note"], task["completed"]), (OPEN, "Keep", True))
        self.assertNotIn("url", task["learning_link"])
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN}).json()["tasks"][0], task)
        task = self.client.patch(self.link, json={"content_id": None}).json()["tasks"][0]
        self.assertEqual((task["learning_link"], task["note"], task["completed"]), (None, "Keep", True))

    def test_open_rechecks_access_and_refuses_unsafe_destination(self):
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN}).status_code, 200)
        def open_link():
            return self.client.get(self.link + "/open", follow_redirects=False)
        self.assertEqual(open_link().headers["location"], "/api/me/test-lessons/open")
        self.assertEqual(self.client.get(self.link + "/open").json(), {"title": "Fixture unit"})
        self.provider.allowed = False
        self.assertEqual(open_link().status_code, 403)
        self.provider.allowed = True
        self.provider.target = "//external.invalid/lesson"
        response = open_link()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("location", response.headers)
        self.provider.failed = True
        response = open_link()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("Private fixture error", response.text)

    def test_default_production_fails_closed_and_plan_replay(self):
        headers = {"X-Fixture-User": "student"}
        def forbid_lms(*args):
            raise AssertionError("Disabled provider must fail before enrollment lookup")

        with TestClient(app_for(course_resolver=forbid_lms)) as default:
            self.assertEqual(default.get(CATALOG, params={"course_id": COURSE}, headers=headers).status_code, 503)
            self.assertEqual(default.patch(self.link, json={"content_id": OPEN}, headers=headers).status_code, 503)
            self.client.patch(self.link, json={"content_id": OPEN})
            response = default.get(self.link + "/open", headers=headers, follow_redirects=False)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("location", response.headers)
        again = self.client.post(PLANS, json=self.body, headers={"Idempotency-Key": self.key})
        self.assertEqual(again.status_code, 201)
        self.assertEqual(self.plan, PLANS + "/" + str(again.json()["id"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)

