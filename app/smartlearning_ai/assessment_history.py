
"""Persistent, per-student SmartLearning assessment history (SQLite)."""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "smartlearning_history.sqlite3"


def connection():
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=20000")
    con.execute("PRAGMA journal_mode=WAL")
    return con


def initialize():
    with connection() as db:
        db.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_assessment_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                course_id TEXT NOT NULL,
                scope TEXT NOT NULL CHECK(scope IN ('course','chapter')),
                chapter_id TEXT,
                chapter_name TEXT,
                created_at TEXT NOT NULL,
                assessment TEXT NOT NULL,
                learning_path TEXT NOT NULL,
                model_name TEXT NOT NULL,
                total_questions INTEGER NOT NULL,
                attempted_questions INTEGER NOT NULL,
                earned_points REAL NOT NULL,
                possible_points REAL NOT NULL,
                completion_percent REAL NOT NULL,
                score_percent REAL,
                data_fingerprint TEXT NOT NULL,
                data_changed INTEGER NOT NULL
            )
            """
        )

        columns = {row[1] for row in db.execute("PRAGMA table_info(ai_assessment_history)")}
        if "result_json" not in columns:
            db.execute("ALTER TABLE ai_assessment_history ADD COLUMN result_json TEXT")
        if "advice_json" not in columns:
            db.execute("ALTER TABLE ai_assessment_history ADD COLUMN advice_json TEXT")

        db.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ai_history_owner
            ON ai_assessment_history(username, course_id, id DESC)
            """
        )


def fingerprint_of(data):
    questions = []

    for q in data.get("questions", []):
        questions.append(
            {
                "block_id": str(
                    q.get("block_id") or q.get("question_id") or ""
                ),
                "chapter_id": str(q.get("chapter_id") or ""),
                "earned": q.get("earned"),
                "possible": q.get("possible"),
                "attempted": q.get("attempted"),
            }
        )

    questions.sort(
        key=lambda q: (q["block_id"], q["chapter_id"])
    )

    raw = {
        "questions": questions,
        "scope": data.get("scope"),
        "chapter_id": data.get("chapter_id"),
    }

    serialized = json.dumps(
        raw,
        sort_keys=True,
        ensure_ascii=False,
        default=str,
    ).encode()

    return hashlib.sha256(serialized).hexdigest()


def record_assessment(
    username,
    course_id,
    data,
    result,
    model_name="unknown",
):
    initialize()

    assessment = result.get("assessment")
    learning_path = result.get("learning_path")

    if (
        not isinstance(assessment, str)
        or not assessment.strip()
        or not isinstance(learning_path, str)
        or not learning_path.strip()
    ):
        raise ValueError(
            "AI assessment and learning_path "
            "must be nonempty strings"
        )

    scope = data.get("scope", "course")

    if scope not in ("course", "chapter"):
        raise ValueError("Invalid scope")

    fingerprint = fingerprint_of(data)

    earned = float(
        data.get("earned_on_attempted") or 0
    )
    possible = float(
        data.get("possible_on_attempted") or 0
    )
    total = int(
        data.get("total_questions") or 0
    )
    attempted = int(
        data.get("attempted_questions") or 0
    )

    completed = (
        round(attempted * 100 / total, 2)
        if total
        else 0
    )

    score = (
        round(earned * 100 / possible, 2)
        if possible > 0
        else None
    )

    timestamp = datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")

    with connection() as db:
        row = db.execute(
            """
            SELECT data_fingerprint
            FROM ai_assessment_history
            WHERE username = ?
              AND course_id = ?
              AND scope = ?
              AND COALESCE(chapter_id, '') = COALESCE(?, '')
            ORDER BY id DESC
            LIMIT 1
            """,
            (
                username,
                course_id,
                scope,
                data.get("chapter_id"),
            ),
        ).fetchone()

        changed = (
            row is None
            or row["data_fingerprint"] != fingerprint
        )

        cursor = db.execute(
            """
            INSERT INTO ai_assessment_history (
                username,
                course_id,
                scope,
                chapter_id,
                chapter_name,
                created_at,
                assessment,
                learning_path,
                model_name,
                total_questions,
                attempted_questions,
                earned_points,
                possible_points,
                completion_percent,
                score_percent,
                data_fingerprint,
                data_changed,
                result_json
            )
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                username,
                course_id,
                scope,
                data.get("chapter_id"),
                data.get("chapter_name"),
                timestamp,
                assessment.strip(),
                learning_path.strip(),
                str(model_name),
                total,
                attempted,
                earned,
                possible,
                completed,
                score,
                fingerprint,
                int(changed),
                json.dumps(result, ensure_ascii=False, default=str),
            ),
        )

        return {
            "id": cursor.lastrowid,
            "created_at": timestamp,
            "data_changed": changed,
        }


def list_assessments(
    username,
    course_id,
    scope="course",
    chapter_id=None,
    limit=100,
):
    """
    Lấy lịch sử đánh giá của sinh viên.

    scope='course':
        Trả tất cả bản đánh giá của khóa học được chọn,
        bao gồm cả đánh giá toàn khóa và đánh giá từng chương.

    scope='chapter':
        Chỉ trả các bản đánh giá thuộc chapter_id cụ thể.

    Không thay đổi cơ chế lưu đánh giá theo scope.
    """

    initialize()

    if scope not in ("course", "chapter"):
        raise ValueError("Invalid scope")

    limit = max(
        1,
        min(int(limit), 300),
    )

    with connection() as db:

        if scope == "course":
            rows = db.execute(
                """
                SELECT
                    id,
                    course_id,
                    scope,
                    chapter_id,
                    chapter_name,
                    created_at,
                    model_name,
                    total_questions,
                    attempted_questions,
                    earned_points,
                    possible_points,
                    completion_percent,
                    score_percent,
                    data_changed,
                    result_json
                FROM ai_assessment_history
                WHERE username = ?
                  AND course_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (
                    username,
                    course_id,
                    limit,
                ),
            ).fetchall()

        else:
            rows = db.execute(
                """
                SELECT
                    id,
                    course_id,
                    scope,
                    chapter_id,
                    chapter_name,
                    created_at,
                    model_name,
                    total_questions,
                    attempted_questions,
                    earned_points,
                    possible_points,
                    completion_percent,
                    score_percent,
                    data_changed,
                    result_json
                FROM ai_assessment_history
                WHERE username = ?
                  AND course_id = ?
                  AND scope = 'chapter'
                  AND chapter_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (
                    username,
                    course_id,
                    chapter_id,
                    limit,
                ),
            ).fetchall()

    items = []
    for row in rows:
        item = dict(row)
        try:
            result = json.loads(item.pop("result_json", None) or "null")
        except (TypeError, ValueError):
            result = None
        if isinstance(result, dict):
            course_ai = result.get("course_ai") or (result.get("competency") or {}).get("ai_metadata")
            if isinstance(course_ai, dict):
                item["course_ai"] = {key: value for key, value in course_ai.items()
                                     if key in {"provider", "model", "checkpoint", "request_id"}}
        items.append(item)
    return items


def get_assessment(username, record_id):
    initialize()

    with connection() as db:
        row = db.execute(
            """
            SELECT *
            FROM ai_assessment_history
            WHERE username = ?
              AND id = ?
            """,
            (
                username,
                int(record_id),
            ),
        ).fetchone()

    if not row:
        return None
    item = dict(row)
    try:
        item["result"] = json.loads(item["result_json"]) if item.get("result_json") else None
    except (TypeError, ValueError):
        item["result"] = None
    if isinstance(item["result"], dict):
        # Internal cache metadata is never part of the history API response.
        if item["result"].pop("_assessment_cache_key", None) is not None:
            item["result_json"] = json.dumps(item["result"], ensure_ascii=False)
    try:
        item["advice"] = json.loads(item["advice_json"]) if item.get("advice_json") else None
    except (TypeError, ValueError):
        item["advice"] = None
    if isinstance(item["advice"], dict) and isinstance(item["advice"].get("_variants"), dict):
        latest_provider = item["advice"].get("_latest_provider")
        variants = item["advice"]["_variants"]
        item["advice_variants"] = {key: value for key, value in variants.items()
                                    if key in {"gemini", "qwen"} and isinstance(value, dict)}
        item["advice"] = item["advice_variants"].get(latest_provider) or item["advice_variants"].get("gemini") or next(
            iter(item["advice_variants"].values()), None)
    elif isinstance(item["advice"], dict):
        # Existing untagged records were produced by the legacy Gemini path.
        item["advice_variants"] = {"gemini": item["advice"]}
    else:
        item["advice_variants"] = {}
    return item


def find_cached_assessment(username, course_id, scope, chapter_id, model_name, cache_key):
    """Find an exact completed assessment snapshot already stored in history.

    This reuses existing history rows instead of creating a separate cache table.
    Only rows carrying the current internal cache key are eligible.
    """
    try:
        # Cache reads must never initialize or mutate the user's database. A
        # short read-only lookup also lets assessment proceed as a cache miss
        # instead of waiting behind a long-running SQLite writer.
        uri = f"{DB_PATH.resolve().as_uri()}?mode=ro"
        with sqlite3.connect(uri, uri=True, timeout=0.25) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute(
                """
                SELECT id, created_at, result_json
                FROM ai_assessment_history
                WHERE username = ?
                  AND course_id = ?
                  AND scope = ?
                  AND COALESCE(chapter_id, '') = COALESCE(?, '')
                  AND model_name = ?
                ORDER BY id DESC
                LIMIT 300
                """,
                (username, course_id, scope, chapter_id, str(model_name)),
            ).fetchall()
    except sqlite3.Error:
        return None

    for row in rows:
        try:
            result = json.loads(row["result_json"] or "null")
        except (TypeError, ValueError):
            continue
        if isinstance(result, dict) and result.get("_assessment_cache_key") == cache_key:
            result.pop("_assessment_cache_key", None)
            return {"id": row["id"], "created_at": row["created_at"], "result": result}
    return None


def save_course_advice(username, record_id, advice, provider="gemini"):
    if provider not in {"gemini", "qwen"}:
        raise ValueError("Invalid course advice provider")
    initialize()
    with connection() as db:
        row = db.execute("SELECT advice_json FROM ai_assessment_history WHERE username=? AND id=?",
                          (username, int(record_id))).fetchone()
        if row is None:
            return None
        variants = {}
        if row["advice_json"]:
            try:
                previous = json.loads(row["advice_json"])
                if isinstance(previous, dict) and isinstance(previous.get("_variants"), dict):
                    variants = {key: value for key, value in previous["_variants"].items()
                                if key in {"gemini", "qwen"} and isinstance(value, dict)}
                elif isinstance(previous, dict):
                    # Legacy advice is Gemini-produced and remains available.
                    variants["gemini"] = previous
            except (TypeError, ValueError):
                pass
        if variants.get(provider, {}).get("revision") == advice.get("revision"):
            return variants[provider]
        variants[provider] = advice
        envelope = {"_latest_provider": provider, "_variants": variants}
        db.execute("UPDATE ai_assessment_history SET advice_json=? WHERE username=? AND id=?",
                   (json.dumps(envelope, ensure_ascii=False), username, int(record_id)))
    return advice
