"""Strict offline parser for a scoped Course Blocks hierarchy.

Structural data alone never grants access. The caller supplies independent
per-unit evidence for the current learner. No network or URL resolution.
"""
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit


class InvalidCourseBlocks(ValueError):
    """The supplied tree cannot be safely interpreted."""


@dataclass(frozen=True)
class NormalizedUnit:
    course_id: str
    chapter_id: str
    sequential_id: str
    content_id: str
    title: str
    access_state: str
    source_api: str
    destination_url: str | None = None


TYPES = ("course", "chapter", "sequential", "vertical")
KEY = re.compile(r"block-v1:([^+]+\+[^+]+\+[^+]+)\+type@(\w+)\+block@([\w.-]+)", re.ASCII)
COURSE_KEY = re.compile(r"course-v1:([\w.-]+\+[\w.-]+\+[\w.-]+)", re.ASCII)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidCourseBlocks("duplicate JSON key")
        result[key] = value
    return result


def _validate_nodes(blocks, run):
    for key, node in blocks.items():
        if not isinstance(node, dict) or not isinstance(node.get("id"), str):
            raise InvalidCourseBlocks("missing node id")
        if key != node["id"]:
            raise InvalidCourseBlocks("block key does not match node id")
        match = KEY.fullmatch(key)
        if not match or match[1] != run or match[2] != node.get("type") or match[2] not in TYPES:
            raise InvalidCourseBlocks("invalid block key, type or course")
        children = node.get("children", [])
        if not isinstance(children, list) or any(not isinstance(child, str) or child not in blocks for child in children):
            raise InvalidCourseBlocks("invalid or missing child")
        if len(children) != len(set(children)):
            raise InvalidCourseBlocks("duplicate child")


def _parents_from_tree(blocks, root):
    parents = {}
    visited = {root}
    pending = [root]
    while pending:
        parent = pending.pop()
        for child in blocks[parent].get("children", []):
            if child in visited:
                raise InvalidCourseBlocks("cycle or multiple parents")
            if TYPES.index(blocks[child]["type"]) != TYPES.index(blocks[parent]["type"]) + 1:
                raise InvalidCourseBlocks("invalid chapter/sequential/vertical ancestry")
            visited.add(child)
            parents[child] = parent
            pending.append(child)
    if len(visited) != len(blocks):
        raise InvalidCourseBlocks("unreachable block")
    return parents


def _access_state(nodes, evidence):
    if any(node.get("authorization_denial_reason") or node.get("authorization_denial_message") or
           node.get("visible") is False for node in nodes):
        return "denied"
    if any(node.get("released") is False for node in nodes) or evidence == "unreleased":
        return "unreleased"
    return evidence if evidence in ("allowed", "denied") else "unknown"


def parse_course_blocks(payload: str, course_id: str, *, source_api: str,
                        unit_evidence: Mapping[str, str]) -> tuple[NormalizedUnit, ...]:
    """Parse JSON with an explicit root and a map of blocks, or reject it as a whole."""
    match = COURSE_KEY.fullmatch(course_id)
    if not match or source_api not in ("fixture-v1", "fixture-v2"):
        raise InvalidCourseBlocks("invalid course or unsupported evidence source")
    try:
        tree = json.loads(payload, object_pairs_hook=_unique_object)
    except (ValueError, TypeError, RecursionError) as exc:
        raise InvalidCourseBlocks("invalid or duplicate JSON") from exc
    if not isinstance(tree, dict) or not isinstance(tree.get("blocks"), dict):
        raise InvalidCourseBlocks("missing blocks map")
    if "course_id" in tree and tree["course_id"] != course_id:
        raise InvalidCourseBlocks("incorrect course")
    blocks = tree["blocks"]
    root = tree.get("root")
    _validate_nodes(blocks, match[1])
    if not isinstance(root, str) or root not in blocks or blocks[root]["type"] != "course":
        raise InvalidCourseBlocks("invalid course root")
    parents = _parents_from_tree(blocks, root)

    units = []
    for content_id, node in blocks.items():
        if node["type"] != "vertical":
            continue
        sequential_id = parents[content_id]
        chapter_id = parents[sequential_id]
        title = node.get("display_name")
        if not isinstance(title, str) or not title.strip():
            raise InvalidCourseBlocks("missing unit title")
        state = _access_state((node, blocks[sequential_id], blocks[chapter_id], blocks[root]),
                              unit_evidence.get(content_id))
        units.append(NormalizedUnit(course_id, chapter_id, sequential_id, content_id,
                                    title, state, source_api))
    return tuple(units)


def validate_unit_destination(url: str, *, approved_origins: set[str],
                              verified_unit_path: str) -> bool:
    """Validate a candidate against independently verified HTTPS origin and exact unit path.

    This checks syntax and identity constraints only. The trusted path must be
    bound to the requested course and unit by the caller using sandbox evidence.
    """
    if (not isinstance(url, str) or not url.startswith("https://") or
            any(ord(c) <= 32 or ord(c) >= 127 for c in url) or "\\" in url or
            "?" in url or "#" in url):
        return False
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if not parts.hostname or parts.username is not None or parts.password is not None:
        return False
    origin = f"https://{parts.hostname}"
    if port is not None and port != 443:
        origin += f":{port}"
    path = parts.path
    # Require a known final path and reject ambiguous normalized alternatives.
    try:
        decoded = unquote(path, errors="strict")
    except UnicodeDecodeError:
        return False
    return (origin in approved_origins and path.startswith("/") and path == verified_unit_path and
            not re.search(r"%(?![0-9A-Fa-f]{2})|%2f|%5c|%25", path, re.I) and
            not any(ord(c) <= 32 or ord(c) == 127 for c in decoded) and
            not any(part in (".", "..") for part in decoded.split("/")) and
            "//" not in decoded and not any(c in decoded for c in "\\?#"))

