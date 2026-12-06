"""Roadmap 5.3A offline schema and chapter-policy checks."""
import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from offline_roadmap52 import CHAPTER, COURSE, OPEN, SECOND_CHAPTER, SEQUENTIAL, fixture_tree, parse
from course_blocks_parser import InvalidCourseBlocks, parse_course_blocks
from offline_link_policy import LinkPolicyError, require_linkable_unit, require_open_destination


class SchemaPolicyTests(unittest.TestCase):
    def setUp(self):
        self.unit = next(unit for unit in parse() if unit.content_id == OPEN)

    def test_blocks_v1_v2_expected_shape_does_not_grant_permission(self):
        document = json.dumps(fixture_tree())
        for source in ("fixture-v1", "fixture-v2"):
            with self.subTest(source=source):
                result = parse_course_blocks(document, COURSE, source_api=source, unit_evidence={})
                unit = next(unit for unit in result if unit.content_id == OPEN)
                self.assertEqual((unit.chapter_id, unit.sequential_id), (CHAPTER, SEQUENTIAL))
                self.assertEqual(unit.access_state, "unknown")
                self.assertIsNone(unit.destination_url)

    def test_missing_children_and_navigation_unproven(self):
        tree = fixture_tree()
        tree["blocks"][SEQUENTIAL].pop("children")
        with self.assertRaises(InvalidCourseBlocks):
            parse(tree)
        for navigation in ({"sections": []}, fixture_tree()):
            with self.subTest(shape=list(navigation)), self.assertRaises(InvalidCourseBlocks):
                parse_course_blocks(json.dumps(navigation), COURSE, source_api="course-navigation",
                                    unit_evidence={})


class ChapterPolicyTests(unittest.TestCase):
    def setUp(self):
        self.unit = next(unit for unit in parse() if unit.content_id == OPEN)
        self.plan = {"course_id": COURSE, "scope": "chapter", "content_id": OPEN,
                     "stored_chapter_id": CHAPTER, "observations": [self.unit],
                     "chapter_map": {(COURSE, CHAPTER): CHAPTER}}

    def test_course_plan_and_verified_mapping(self):
        self.assertEqual(require_linkable_unit(**self.plan), self.unit)
        self.assertEqual(require_linkable_unit(**{**self.plan, "scope": "course",
                                                   "stored_chapter_id": None, "chapter_map": {}}), self.unit)
        old_key = "legacy-fixture-id"
        self.assertEqual(require_linkable_unit(**{**self.plan, "stored_chapter_id": old_key,
                                                   "chapter_map": {(COURSE, old_key): CHAPTER}}), self.unit)

    def test_unknown_or_wrong_chapter_does_not_link(self):
        for change in ({"chapter_map": {}}, {"chapter_map": {(COURSE, CHAPTER): SECOND_CHAPTER}},
                       {"stored_chapter_id": None}, {"stored_chapter_id": CHAPTER.lower()},
                       {"course_id": "course-v1:Fixture+Other+Run"}, {"scope": "invalid"}):
            with self.subTest(change=change), self.assertRaises(LinkPolicyError):
                require_linkable_unit(**{**self.plan, **change})

    def test_conflicting_sources_deny(self):
        other = replace(self.unit, source_api="fixture-v1")
        self.assertEqual(require_linkable_unit(**{**self.plan, "observations": [self.unit, other]}), self.unit)
        for change in ({"chapter_id": SECOND_CHAPTER}, {"access_state": "denied"},
                       {"sequential_id": "wrong"}, {"access_state": "unknown"}):
            with self.subTest(change=change), self.assertRaises(LinkPolicyError):
                require_linkable_unit(**{**self.plan, "observations": [self.unit, replace(other, **change)]})

    def test_open_rechecks_rights_chapter_and_destination(self):
        origin = "https://learning.invalid"
        path = "/learning/fixture/unit"
        arguments = self.plan | {"url": origin + path, "approved_origins": {origin},
                                 "verified_unit_path": path}
        self.assertEqual(require_open_destination(**arguments), origin + path)
        for change in ({"observations": []}, {"observations": [replace(self.unit, access_state="denied")]},
                       {"observations": [replace(self.unit, chapter_id=SECOND_CHAPTER)]},
                       {"url": origin + "/learning/fixture"}, {"url": "https://foreign.invalid" + path}):
            with self.subTest(change=change), self.assertRaises(LinkPolicyError):
                require_open_destination(**{**arguments, **change})


if __name__ == "__main__":
    unittest.main(verbosity=2)

