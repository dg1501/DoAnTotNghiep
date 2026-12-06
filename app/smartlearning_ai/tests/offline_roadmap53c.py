"""Integrate real Study Plans routes with parser/policy fixtures only."""
import ast
import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offline_roadmap22 as legacy
from offline_roadmap52 import (
    COURSE, CHAPTER, EVIDENCE, FUTURE, LOCKED, OPEN, ROOT, SECOND_CHAPTER,
    SECOND_SECTION, SEQUENTIAL, UNKNOWN, fixture_tree,
)
from course_blocks_parser import parse_course_blocks
from course_content import CourseUnit
from offline_link_policy import LinkPolicyError, require_linkable_unit, require_open_destination

store = legacy.study_plans
PLANS, CATALOG = legacy.PLANS, legacy.CATALOG
SECOND_UNIT = OPEN + "-second-chapter"
ANOTHER_UNIT = OPEN + "-same-chapter"
ORIGIN = "https://learning.invalid"
PATHS = {OPEN: "/learning/fixture/open", SECOND_UNIT: "/learning/fixture/second",
         ANOTHER_UNIT: "/learning/fixture/another"}


class IntegratedFixtureProvider:
    def __init__(self):
        self.tree = fixture_tree()
        for unit in (LOCKED, FUTURE, UNKNOWN):
            self.tree["blocks"][unit]["display_name"] = "Restricted fixture " + unit.rsplit("@", 1)[1]
        self.evidence = dict(EVIDENCE)
        self.chapter_map = {(COURSE, CHAPTER): CHAPTER, (COURSE, "legacy-chapter"): CHAPTER}
        self.destinations = {unit: ORIGIN + path for unit, path in PATHS.items()}
        self.validation_count = 0
        self.failed = False
        for unit, section in ((SECOND_UNIT, SECOND_SECTION), (ANOTHER_UNIT, SEQUENTIAL)):
            self.tree["blocks"][unit] = {"id": unit, "type": "vertical", "display_name": unit.rsplit("@", 1)[1]}
            self.tree["blocks"][section]["children"].append(unit)
            self.evidence[unit] = "allowed"

    def units(self, course_id):
        if self.failed:
            raise RuntimeError("fixture upstream detail")
        return parse_course_blocks(json.dumps(self.tree), course_id,
                                   source_api="fixture-v2", unit_evidence=self.evidence)

    def list_accessible_content(self, user, course_id):
        chapters = {}
        for unit in self.units(course_id):
            if unit.access_state == "allowed":
                chapter = chapters.setdefault(unit.chapter_id, {"chapter_id": unit.chapter_id,
                                             "chapter_name": "Fixture chapter", "lessons": []})
                chapter["lessons"].append({"content_id": unit.content_id, "lesson_title": unit.title})
        return list(chapters.values())

    def link_evidence(self, user, course_id, content_id):
        plan = user.get("fixture_plan")
        if plan is None or plan["course_id"] != course_id:
            raise HTTPException(404)
        return {"course_id": course_id, "scope": plan["scope"], "stored_chapter_id": plan["chapter_id"],
                "content_id": content_id, "chapter_map": self.chapter_map,
                "observations": [unit for unit in self.units(course_id) if unit.content_id == content_id]}

    def validate_content_access(self, user, course_id, content_id):
        self.validation_count += 1
        try:
            unit = require_linkable_unit(**self.link_evidence(user, course_id, content_id))
        except LinkPolicyError:
            raise HTTPException(404, "Fixture unit unavailable") from None
        return CourseUnit(unit.content_id, unit.course_id, unit.chapter_id, unit.title)

    def resolve_learning_url(self, user, course_id, content_id):
        require_open_destination(url=self.destinations.get(content_id), approved_origins={ORIGIN},
                                 verified_unit_path=PATHS.get(content_id),
                                 **self.link_evidence(user, course_id, content_id))
        # TestClient can follow only the local equivalent. Never send the HTTPS fixture URL.
        return "/api/me/test-lessons/" + PATHS[content_id].rsplit("/", 1)[1]


def authenticate(request: Request):
    user = legacy.authenticate(request)
    plan_id = request.path_params.get("plan_id")
    if plan_id is not None and request.url.path.endswith(("/learning-link", "/learning-link/open")):
        try:
            number = int(plan_id)
        except ValueError:
            return user
        if 0 < number <= store.MAX_SQLITE_ID:
            with store.database() as db:
                row = db.execute("SELECT course_id, scope, chapter_id FROM study_plans WHERE id=? AND username=?",
                                 (number, user["username"])).fetchone()
            if row is not None:
                user["fixture_plan"] = dict(row)
    return user


def history(username, record_id):
    if username != "student":
        return None
    if record_id == 1:
        return legacy.history(username, record_id)
    chapter = {2: CHAPTER, 3: "legacy-chapter", 4: "unmapped"}.get(record_id)
    if chapter:
        return {"course_id": COURSE, "scope": "chapter", "chapter_id": chapter, "learning_path": "Fixture"}


class IntegratedRoutes(unittest.TestCase):
    def setUp(self):
        path = Path.cwd() / f"roadmap53c-test-{uuid4().hex}.sqlite3"
        self.addCleanup(path.unlink, missing_ok=True)
        self.enterContext(patch.object(store, "DB_PATH", path))
        self.enterContext(patch.object(httpx.HTTPTransport, "handle_request",
                                       side_effect=AssertionError("External HTTP prohibited")))
        self.provider = IntegratedFixtureProvider()
        app = FastAPI()
        app.include_router(store.make_study_plan_router(authenticate, legacy.resolve_course, history,
                                                        content_provider=self.provider))

        @app.get("/api/me/test-lessons/{name}")
        def lesson(name: str):
            return {"fixture": name}

        self.client = self.enterContext(TestClient(app))
        self.client.headers["X-Fixture-User"] = "student"
        self.plan = self.create()
        self.task = self.plan + "/tasks/1"
        self.link = self.task + "/learning-link"

    def create(self, record=1, key=None):
        source = history("student", record)
        selector = {k: source[k] for k in ("course_id", "scope", "chapter_id")}
        response = self.client.post(PLANS, json={**selector, "history_id": record,
                                                "tasks": ["Check", "Keep"]},
                                    headers={"Idempotency-Key": key or uuid4().hex})
        self.assertEqual(response.status_code, 201, response.text)
        return PLANS + "/" + str(response.json()["id"])

    def bind(self, unit=OPEN, path=None, **extra):
        return self.client.patch(path or self.link, json={"content_id": unit, **extra})

    def open(self, path=None, **kwargs):
        return self.client.get((path or self.link) + "/open", follow_redirects=False, **kwargs)

    def test_01_catalog_and_valid_unit(self):
        rows = self.client.get(CATALOG, params={"course_id": COURSE}).json()["chapters"]
        ids = {item["content_id"] for chapter in rows for item in chapter["lessons"]}
        self.assertEqual(ids, set(PATHS))
        self.assertEqual(self.bind().status_code, 200)
        response = self.open(params={"url": "https://foreign.invalid/"})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/api/me/test-lessons/open")
        self.assertEqual(self.client.get(response.headers["location"]).json(), {"fixture": "open"})

    def test_02_wrong_course(self):
        self.assertEqual(self.bind(legacy.FOREIGN).status_code, 404)
        self.assertEqual(self.provider.validation_count, 0)
        self.assertEqual(self.client.get(CATALOG, params={"course_id": legacy.FOREIGN}).status_code, 403)
        self.assertEqual(self.client.get(CATALOG, params={"course_id": COURSE},
                                        headers={"X-Fixture-User": "unenrolled"}).status_code, 403)

    def test_03_wrong_chapter_and_moved_unit(self):
        path = self.create(2) + "/tasks/1/learning-link"
        self.assertEqual(self.bind(SECOND_UNIT, path).status_code, 404)
        self.assertEqual(self.bind(OPEN, path).status_code, 200)
        self.provider.tree["blocks"][SEQUENTIAL]["children"].remove(OPEN)
        self.provider.tree["blocks"][SECOND_SECTION]["children"].append(OPEN)
        self.assertEqual(self.open(path).status_code, 404)

    def test_04_verified_legacy_mapping(self):
        path = self.create(3) + "/tasks/1/learning-link"
        self.assertEqual(self.bind(OPEN, path).status_code, 200)
        self.assertEqual(self.open(path).status_code, 303)

    def test_05_unknown_mapping(self):
        path = self.create(4) + "/tasks/1/learning-link"
        self.assertEqual(self.bind(OPEN, path).status_code, 404)
        self.assertEqual(self.bind(OPEN, chapter_id=CHAPTER).status_code, 422)

    def test_06_unreleased(self):
        self.assertEqual(self.bind(FUTURE).status_code, 404)

    def test_07_locked_unknown_and_missing(self):
        for unit in (LOCKED, UNKNOWN, OPEN + "-missing"):
            with self.subTest(unit=unit):
                self.assertEqual(self.bind(unit).status_code, 404)
        catalog = self.client.get(CATALOG, params={"course_id": COURSE})
        for unit in (LOCKED, FUTURE, UNKNOWN):
            self.assertNotIn(unit, catalog.text)
            self.assertNotIn(self.provider.tree["blocks"][unit]["display_name"], catalog.text)

    def test_08_revoked(self):
        self.assertEqual(self.bind().status_code, 200)
        self.provider.evidence.pop(OPEN)
        response = self.open()
        self.assertEqual(response.status_code, 404)
        self.assertNotIn("location", response.headers)
        self.assertEqual(self.provider.validation_count, 2)

    def test_09_expired_session(self):
        self.assertEqual(self.open(headers={"X-Fixture-User": ""}).status_code, 401)
        self.assertEqual(self.provider.validation_count, 0)

    def test_10_ownership(self):
        headers = {"X-Fixture-User": "other"}
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN}, headers=headers).status_code, 404)
        self.assertEqual(self.open(headers=headers).status_code, 404)
        self.assertEqual(self.provider.validation_count, 0)

    def test_11_cycle(self):
        self.provider.tree["blocks"][OPEN]["children"].append(ROOT)
        self.assertEqual(self.client.get(CATALOG, params={"course_id": COURSE}).status_code, 503)

    def test_12_missing_node(self):
        self.provider.tree["blocks"].pop(FUTURE)
        self.assertEqual(self.bind().status_code, 503)

    def check_target_rejected(self, target):
        self.assertEqual(self.bind().status_code, 200)
        self.provider.destinations[OPEN] = target
        response = self.open()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("location", response.headers)

    def test_13_allowlist_and_arbitrary_url(self):
        self.assertEqual(self.bind(url="https://foreign.invalid/").status_code, 422)
        self.check_target_rejected("https://foreign.invalid" + PATHS[OPEN])

    def test_14_course_top_is_not_unit(self):
        self.check_target_rejected(ORIGIN + "/learning/fixture")

    def test_15_provider_failure(self):
        self.assertEqual(self.bind().status_code, 200)
        self.provider.failed = True
        response = self.open()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("upstream detail", response.text)
        self.assertNotIn("location", response.headers)

    def test_16_concurrent_checklist(self):
        before = self.client.get(self.plan).json()["tasks"][1]
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = [pool.submit(self.bind),
                    pool.submit(self.client.patch, self.task, json={"note": "Keep note"}),
                    pool.submit(self.client.patch, self.task, json={"completed": True})]
            self.assertEqual([job.result().status_code for job in jobs], [200, 200, 200])
        first, other = self.client.get(self.plan).json()["tasks"]
        self.assertEqual((first["learning_link"]["content_id"], first["note"], first["completed"]),
                         (OPEN, "Keep note", True))
        self.assertEqual(other, before)

    def test_17_replace_link(self):
        path = self.create(2) + "/tasks/1/learning-link"
        for unit, name in ((OPEN, "open"), (ANOTHER_UNIT, "another"), (OPEN, "open")):
            self.assertEqual(self.bind(unit, path).status_code, 200)
            self.assertEqual(self.open(path).headers["location"], "/api/me/test-lessons/" + name)

    def test_18_unlink(self):
        self.assertEqual(self.bind().status_code, 200)
        self.assertIsNone(self.bind(None).json()["tasks"][0]["learning_link"])
        self.assertEqual(self.open().status_code, 404)

    def test_19_existing_plan_and_idempotency(self):
        self.assertNotIn("learning_link", self.client.get(self.plan).json()["tasks"][0])
        key = uuid4().hex
        self.assertEqual(self.create(key=key), self.create(key=key))

    def test_20_production_boundary(self):
        self.assertEqual(self.bind().status_code, 200)
        def forbid_lms(*args):
            raise AssertionError("Disabled provider must not resolve enrollment")
        with TestClient(legacy.app_for(course_resolver=forbid_lms)) as client:
            client.headers["X-Fixture-User"] = "student"
            self.assertEqual(client.get(CATALOG, params={"course_id": COURSE}).status_code, 503)
            self.assertEqual(client.patch(self.link, json={"content_id": OPEN}).status_code, 503)
            response = client.get(self.link + "/open", follow_redirects=False)
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("location", response.headers)
        source = Path(store.__file__).with_name("main.py")
        tree = ast.parse(source.read_bytes())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Name) and node.func.id == "make_study_plan_router"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(calls[0].args), 3)
        self.assertFalse(calls[0].keywords)
        for name in ("main.py", "study_plans.py", "course_content.py"):
            production_code = source.with_name(name).read_text(encoding="utf-8-sig")
            self.assertNotIn("IntegratedFixtureProvider", production_code)
            self.assertNotIn("offline_roadmap53c", production_code)
            self.assertNotIn(ORIGIN, production_code)


if __name__ == "__main__":
    unittest.main(verbosity=2)

