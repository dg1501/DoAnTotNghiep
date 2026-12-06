"""Offline policy rehearsal. No runtime router or Open edX dependency."""
from collections.abc import Mapping, Sequence

from course_blocks_parser import NormalizedUnit, validate_unit_destination


class LinkPolicyError(ValueError):
    """A unit cannot be safely linked or opened."""


def require_linkable_unit(
    *, course_id: str, scope: str, stored_chapter_id: str | None, content_id: str,
    observations: Sequence[NormalizedUnit], chapter_map: Mapping[tuple[str, str], str],
) -> NormalizedUnit:
    """Require independent, explicit mapping for a chapter plan."""
    if not observations:
        raise LinkPolicyError("missing unit evidence")
    unit = observations[0]
    ancestry = (unit.chapter_id, unit.sequential_id)
    if any(item.course_id != course_id or item.content_id != content_id or
           not item.chapter_id or not item.sequential_id or
           (item.chapter_id, item.sequential_id) != ancestry or item.access_state != "allowed"
           for item in observations):
        raise LinkPolicyError("inconsistent unit ancestry or missing access evidence")
    if scope == "course" and stored_chapter_id is None:
        return unit
    if scope != "chapter" or not stored_chapter_id:
        raise LinkPolicyError("invalid plan scope")
    chapter_id = chapter_map.get((course_id, stored_chapter_id))
    if not chapter_id or chapter_id != unit.chapter_id:
        raise LinkPolicyError("missing or inconsistent chapter mapping")
    return unit


def require_open_destination(*, url: str, approved_origins: set[str],
                             verified_unit_path: str, **current_link_evidence) -> str:
    """Re-run link policy on fresh evidence before accepting a fixture URL."""
    require_linkable_unit(**current_link_evidence)
    if not validate_unit_destination(url, approved_origins=approved_origins,
                                     verified_unit_path=verified_unit_path):
        raise LinkPolicyError("unverified unit destination")
    return url

