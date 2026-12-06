"""Roadmap 5.2, run standalone without importing the production application."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offline_roadmap22 as legacy
from course_blocks_parser import InvalidCourseBlocks, parse_course_blocks, validate_unit_destination
from course_content import CourseUnit
from fastapi import HTTPException

COURSE, CHAPTER, SEQUENTIAL = legacy.COURSE, legacy.CHAPTER, legacy.SEQUENTIAL
OPEN, LOCKED, FUTURE = legacy.OPEN, legacy.LOCKED, legacy.FUTURE
PREFIX = "block-v1:Fixture+Learn+Run+type@"
ROOT = PREFIX + "course+block@course"
SECOND_CHAPTER = PREFIX + "chapter+block@second"
SECOND_SECTION = PREFIX + "sequential+block@second"
UNKNOWN = OPEN + "-unknown"
EVIDENCE = {OPEN: "allowed", LOCKED: "allowed", FUTURE: "allowed"}


def fixture_tree():
    def node(key, kind, children=None, **extra):
        return {"id": key, "type": kind, "display_name": "Fixture " + kind, "children": children or [], **extra}
    return {"root": ROOT, "blocks": {
        ROOT: node(ROOT, "course", [CHAPTER, SECOND_CHAPTER]),
        CHAPTER: node(CHAPTER, "chapter", [SEQUENTIAL]),
        SEQUENTIAL: node(SEQUENTIAL, "sequential", [OPEN, LOCKED, FUTURE, UNKNOWN]),
        OPEN: node(OPEN, "vertical", lms_web_url="https://unverified.invalid/path"),
        LOCKED: node(LOCKED, "vertical", authorization_denial_reason="fixture"),
        FUTURE: node(FUTURE, "vertical", released=False),
        UNKNOWN: node(UNKNOWN, "vertical"),
        SECOND_CHAPTER: node(SECOND_CHAPTER, "chapter", [SECOND_SECTION]),
        SECOND_SECTION: node(SECOND_SECTION, "sequential"),
    }}


def parse(tree=None, evidence=None):
    return parse_course_blocks(json.dumps(fixture_tree() if tree is None else tree), COURSE,
                               source_api="fixture-v2", unit_evidence=EVIDENCE if evidence is None else evidence)


class ParserTests(unittest.TestCase):
    def test_explicit_evidence_and_full_ancestry(self):
        data = {unit.content_id: unit for unit in parse()}
        self.assertEqual((data[OPEN].course_id, data[OPEN].chapter_id, data[OPEN].sequential_id),
                         (COURSE, CHAPTER, SEQUENTIAL))
        self.assertEqual([data[i].access_state for i in (OPEN, LOCKED, FUTURE, UNKNOWN)],
                         ["allowed", "denied", "unreleased", "unknown"])
        self.assertTrue(all(unit.destination_url is None for unit in data.values()))
        self.assertFalse(any(unit.access_state == "allowed" for unit in parse(evidence={})))
        tree = fixture_tree()
        tree["blocks"] = dict(reversed(list(tree["blocks"].items())))
        self.assertEqual(set(parse(tree)), set(data.values()))

    def test_denial_on_ancestor(self):
        tree = fixture_tree()
        tree["blocks"][CHAPTER]["visible"] = False
        self.assertTrue(all(unit.access_state == "denied" for unit in parse(tree)))

    def test_invalid_hierarchies(self):
        def change_parent(blocks):
            blocks[SECOND_SECTION]["children"].append(OPEN)

        for label, mutate in (
            ("missing ID", lambda blocks: blocks[OPEN].pop("id")),
            ("duplicate ID", lambda blocks: blocks[FUTURE].update(id=OPEN)),
            ("missing target", lambda blocks: blocks[SEQUENTIAL]["children"].append(OPEN + "-missing")),
            ("cycle", lambda blocks: blocks[OPEN]["children"].append(ROOT)),
            ("multiple chapters", change_parent),
            ("wrong chapter ancestry", lambda blocks: blocks[SECOND_CHAPTER]["children"].append(OPEN)),
            ("duplicate edge", lambda blocks: blocks[SEQUENTIAL]["children"].append(OPEN)),
            ("unreachable", lambda blocks: blocks[SEQUENTIAL]["children"].remove(OPEN)),
            ("foreign unit", lambda blocks: blocks.update({legacy.FOREIGN: {
                "id": legacy.FOREIGN, "type": "vertical", "display_name": "Foreign"}})),
        ):
            with self.subTest(label=label):
                tree = fixture_tree()
                mutate(tree["blocks"])
                with self.assertRaises(InvalidCourseBlocks):
                    parse(tree)

    def test_duplicate_raw_keys_and_source(self):
        for data in ('{"root":"a","root":"b","blocks":{}}', '{"blocks":{"a":{},"a":{}}}', "[]", "{"):
            with self.subTest(data=data), self.assertRaises(InvalidCourseBlocks):
                parse_course_blocks(data, COURSE, source_api="fixture-v1", unit_evidence={})
        with self.assertRaises(InvalidCourseBlocks):
            parse_course_blocks(json.dumps(fixture_tree()), COURSE, source_api="unverified", unit_evidence=EVIDENCE)


class DestinationTests(unittest.TestCase):
    def test_exact_destination_only(self):
        origin = "https://learning.invalid"
        path = "/learning/fixture-course/unit-a"
        self.assertTrue(validate_unit_destination(origin + path, approved_origins={origin}, verified_unit_path=path))
        for url in (
            "http://learning.invalid" + path, "https://wrong.invalid" + path, "https://learning.invalid:8443" + path,
            "https://user@learning.invalid" + path, "https://learning.invalid",
            origin + "/learning/fixture-course", origin + "/learning/other-course/unit-a",
            origin + "/learning/fixture-course/unit-b", origin + path + "?token=fixture",
            origin + path + "#anything", "javascript:noop", "data:text/plain,fixture", "file:///tmp/fixture",
        ):
            with self.subTest(url=url):
                self.assertFalse(validate_unit_destination(url, approved_origins={origin}, verified_unit_path=path))
        for ambiguous in ("/unit/%2e%2e", "/unit/%2f", "/unit/%252e", "/unit/%FF", "/unit//a", "/unit/%"):
            with self.subTest(ambiguous=ambiguous):
                self.assertFalse(validate_unit_destination(origin + ambiguous, approved_origins={origin},
                                                          verified_unit_path=ambiguous))


class ParsedFixtureProvider(legacy.FixtureContentProvider):
    def list_accessible_content(self, user, course_id):
        unit = self.validate_content_access(user, course_id, OPEN)
        return [{"chapter_id": unit.chapter_id, "chapter_name": "Fixture chapter",
                 "lessons": [{"content_id": unit.content_id, "lesson_title": unit.title}]}]

    def validate_content_access(self, user, course_id, content_id):
        if self.failed:
            raise RuntimeError("Private fixture error")
        if not self.allowed or user["username"] == "unenrolled":
            raise HTTPException(403)
        units = parse() if course_id == COURSE else ()
        unit = next((unit for unit in units if unit.content_id == content_id and unit.access_state == "allowed"), None)
        if unit is None:
            raise HTTPException(404)
        return CourseUnit(unit.content_id, unit.course_id, unit.chapter_id, unit.title)


class ParsedRouteTests(legacy.RoadmapTests):
    def setUp(self):
        self.enterContext(patch.object(legacy, "FixtureContentProvider", ParsedFixtureProvider))
        super().setUp()

    def test_expired_session_and_untrusted_chapter_and_unknown_access(self):
        response = self.client.get(self.link + "/open", headers={"X-Fixture-User": ""}, follow_redirects=False)
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("location", response.headers)
        self.assertEqual(self.client.patch(self.link, json={"content_id": OPEN, "chapter_id": SECOND_CHAPTER}).status_code, 422)
        self.assertEqual(self.client.patch(self.link, json={"content_id": UNKNOWN}).status_code, 404)
        self.assertNotIn("learning_link", self.client.get(self.plan).json()["tasks"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)

