"""Run student assessment jobs through the configured ORA provider."""
import hashlib
import os
from ai_engine.ora_runtime_cache import load as ora_cache_load, save as ora_cache_save
import json
import math
from collections import OrderedDict
from itsdangerous import URLSafeSerializer
import logging
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from fastapi import Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from course_learning import assess_course, advise_course, advise_course_with_qwen, REVISION
from ai_engine.course_qwen_provider import configured_course_provider

from ai_engine.assessment_provider import AssessmentProvider, ProviderError, configured_provider
from ai_engine.ora_evidence import declaration_feedback, declaration_only
from smartlearning_assistant import require_assessment_context
from student_v3_lms import load_student_data

PREFIX = "/api/me/assessment"
LOG = logging.getLogger(__name__)
STATUS = {"has_error": "Có lỗi cần sửa", "incomplete": "Còn thiếu ý",
          "not_met": "Chưa đáp ứng yêu cầu",

          "correct_complete": "Đã đáp ứng yêu cầu",

          "insufficient_evidence": "Chưa đủ căn cứ để đánh giá"}

INVALID = "Phản hồi AI sai cấu trúc hoặc thiếu căn cứ."

# Mã lý do do provider gắn vào ngoại lệ; provider không gắn mã sẽ dùng "invalid_response".

REASONS = {

    "too_long": "Bài làm vượt quá độ dài hệ thống hỗ trợ.",

    "no_candidate": "AI không trả nội dung cho bài này.",

    "stopped": "AI dừng giữa chừng (ví dụ do bộ lọc nội dung).",

    "truncated": "Phản hồi AI bị cắt do quá dài.",

    "schema": "Phản hồi AI không đúng cấu trúc dữ liệu.",

    "wrong_item": "Phản hồi AI trỏ sai bài tự luận.",

    "inconsistent": "Phản hồi AI tự mâu thuẫn giữa trạng thái và nội dung.",
    "unsupported_complete": "Chưa xác minh được kết luận của AI theo đề bài và tiêu chí chấm.",

    "quote": "AI đưa ra trích dẫn không có trong bài làm.",

    "advice": "Nội dung tư vấn của AI không hợp lệ (trống hoặc chứa đường dẫn).",

}
EVALUATION_REVISION = 3

TTL = 1800
MAX_PENDING = 3


def persistent_assessment_cache_key(owner, provider, data, block_id):
    """Fingerprint every input that can affect this assessment result."""
    source = {
        "revision": EVALUATION_REVISION,
        "course_learning_revision": REVISION,
        "owner": owner,
        "provider": provider.name,
        "model": provider.model,
        "provider_url": getattr(provider, "url", None),
        "selected_block_id": block_id,
        "data": data,
    }
    serialized = json.dumps(source, sort_keys=True, ensure_ascii=False, default=str,
                            separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def reusable_assessment_state(data, result):
    """Rebuild the public per-ORA metadata only for a complete cached result."""
    if (not isinstance(result, dict)
            or not isinstance(result.get("assessment"), str)
            or not isinstance(result.get("learning_path"), str)):
        return None
    submissions = [q for q in data.get("questions", [])
                   if q.get("question_type") == "openassessment"
                   and ("ora_answer" in q or q.get("earned") is not None)]
    envelopes = result.get("ora_results")
    if not isinstance(envelopes, list):
        return None
    diagnoses = {}
    for envelope in envelopes:
        if not isinstance(envelope, dict) or not isinstance(envelope.get("result"), dict):
            return None
        rows = envelope["result"].get("danh_gia")
        if not isinstance(rows, list):
            return None
        for diagnosis in rows:
            if not isinstance(diagnosis, dict):
                return None
            question_id = diagnosis.get("question_id")
            if not question_id or diagnosis.get("status") == "insufficient_evidence":
                return None
            diagnoses[question_id] = diagnosis
    if len(diagnoses) != len(submissions) or any(q["block_id"] not in diagnoses for q in submissions):
        return None

    # A chapter report without ORA has no AI work to cache. Course reports may
    # still contain the separate course competency inference.
    if not submissions and not result.get("competency"):
        return None

    items = [{
        "block_id": row["block_id"],
        "title": row["question_title"],
        "status": "evaluated",
        "reason_code": None,
        "message": None,
        "prompts": row.get("ora_prompts", []),
        "rubric": row.get("ora_rubric", []),
        "answer": row.get("ora_answer"),
        "chapter_id": row.get("chapter_id"),
        "chapter_name": row.get("chapter_name"),
        "earned": row.get("earned"),
        "possible": row.get("possible"),
    } for row in submissions]
    count = len(submissions)
    coverage = {"submitted": count, "evaluated": count, "skipped": 0,
                "failed": 0, "insufficient": 0, "not_processed": 0,
                "complete": bool(count)}
    return items, coverage


class PracticeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=5, max_length=255)
    scope: str = Field(default="chapter", pattern=r"^chapter$")
    chapter_id: str = Field(min_length=1, max_length=512)
    assessment_context_id: str = Field(min_length=32, max_length=128)
    block_id: str = Field(min_length=1, max_length=512)
    step_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    attempt_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    answer: str = Field(min_length=3, max_length=16000)


class CourseAdviceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    course_id: str = Field(min_length=5, max_length=255)
    history_id: int = Field(gt=0, strict=True)
    course_ai_provider: str = Field(default="qwen", pattern=r"^(gemini|qwen)$")

def quiz_summary(questions):
    # Open edX exposes generic problem blocks, not whether each is MCQ.
    rows = [q for q in questions if q.get("question_type") == "problem"]
    scored = [q for q in rows if isinstance(q.get("earned"), (int, float))
              and isinstance(q.get("possible"), (int, float)) and q["possible"] > 0]
    if not scored:
        return ("Câu hỏi chấm tự động: chưa có điểm hợp lệ trong phạm vi này.",
                "Chưa đủ điểm để xác định câu hỏi chấm tự động cần ôn.")
    points = sum(q["earned"] for q in scored)
    total = sum(q["possible"] for q in scored)
    review = [q for q in scored if q["earned"] < q["possible"]]
    text = f"Câu hỏi chấm tự động: {len(scored)}/{len(rows)} câu có điểm, tổng {points:g}/{total:g} điểm."
    if not review:
        return text, "Các câu chấm tự động đã có điểm đều đạt điểm tối đa."
    return (text, "Xem lại các câu chấm tự động chưa đạt điểm tối đa: " +
            "; ".join(q["question_title"] for q in review) +
            ". Đối chiếu phản hồi của từng câu, sau đó làm lại. Điểm số không cho biết lý do sai.")


def build_course_evidence(data, items, quiz_advice):
    """Return a factual, course-wide snapshot without inferring proficiency scores."""
    questions = [q for q in data.get("questions", []) if q.get("question_type") == "problem"]
    def finite_number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    valid = [q for q in questions
             if finite_number(q.get("earned"))
             and finite_number(q.get("possible")) and q["possible"] > 0]
    invalid_possible = [q for q in questions
                        if finite_number(q.get("earned"))
                        and finite_number(q.get("possible")) and q["possible"] <= 0]

    chapters = []
    chapter_defs = data.get("chapters", [])
    chapter_ids = list(dict.fromkeys(
        [chapter.get("chapter_id") for chapter in chapter_defs if chapter.get("chapter_id")]
        + [q.get("chapter_id") for q in questions if q.get("chapter_id")]
    ))
    chapter_names = {chapter.get("chapter_id"): chapter.get("chapter_name")
                     for chapter in chapter_defs if chapter.get("chapter_id")}
    for chapter_id in chapter_ids:
        rows = [q for q in questions if q.get("chapter_id") == chapter_id]
        scored = [q for q in valid if q.get("chapter_id") == chapter_id]
        invalid = [q for q in invalid_possible if q.get("chapter_id") == chapter_id]
        ora_rows = [item for item in items if item.get("chapter_id") == chapter_id]
        chapters.append({
            "chapter_id": chapter_id,
            "chapter_name": chapter_names.get(chapter_id) or next(
                (q.get("chapter_name") for q in rows if q.get("chapter_name")), "Chương chưa xác định"),
            "auto_graded": {"total": len(rows), "observed": len(scored),
                            "unobserved": len(rows) - len(scored) - len(invalid),
                            "invalid_possible": len(invalid),
                            "earned": sum(q["earned"] for q in scored),
                            "possible": sum(q["possible"] for q in scored)},
            "ora": {status: sum(item.get("status") == status for item in ora_rows)
                    for status in ("evaluated", "failed", "insufficient_evidence", "not_processed")},
        })

    unassigned = [q for q in questions if not q.get("chapter_id")]
    observed_unassigned = [q for q in valid if not q.get("chapter_id")]
    invalid_unassigned = [q for q in invalid_possible if not q.get("chapter_id")]
    unassigned_ora = [item for item in items if not item.get("chapter_id")]
    return {
        "scope": "course",
        "auto_graded": {
            "total": len(questions), "observed": len(valid),
            "unobserved": len(questions) - len(valid) - len(invalid_possible),
            "invalid_possible": len(invalid_possible),
            "earned": sum(q["earned"] for q in valid),
            "possible": sum(q["possible"] for q in valid),
            "advice": quiz_advice,
            "items": [{"block_id": q.get("block_id"),
                       "title": q.get("question_title"),
                       "chapter_id": q.get("chapter_id"),
                       "chapter_name": q.get("chapter_name"),
                       "earned": q.get("earned"), "possible": q.get("possible"),
                       "grading_status": q.get("grading_status")}
                      for q in questions],
        },
        "chapters": chapters,
        "unassigned": {"auto_graded_total": len(unassigned),
                       "auto_graded_observed": len(observed_unassigned),
                       "auto_graded_invalid_possible": len(invalid_unassigned),
                       "ora": {status: sum(item.get("status") == status for item in unassigned_ora)
                               for status in ("evaluated", "failed", "insufficient_evidence", "not_processed")}},
    }

def format_ora(q, payload, provider):
    if payload["provider"] != provider.name:
        raise ValueError("wrong provider")
    diagnosis, = payload["result"]["danh_gia"]
    roadmap, = payload["result"]["lo_trinh"]
    if diagnosis["question_id"] != q["block_id"] or roadmap["question_id"] != q["block_id"]:
        raise ValueError("wrong item id")
    placeholder = declaration_only(q["ora_answer"])
    if placeholder:
        grounded = declaration_feedback(q["block_id"], q["ora_answer"])
        diagnosis, = grounded["danh_gia"]
        roadmap, = grounded["lo_trinh"]
    status = diagnosis["status"]
    if status not in STATUS:
        raise ValueError("invalid status")
    strength = diagnosis.get("strength", "")
    strength_quote = diagnosis.get("strength_quote", "")
    verified_strength = (provider.name == "gemini" and strength.strip() and strength_quote.strip()
                         and strength_quote in q["ora_answer"] and not declaration_only(strength_quote))
    if status == "insufficient_evidence" and (strength or diagnosis["errors"] or diagnosis["missing"] or roadmap["steps"]):
        raise ValueError("inconsistent insufficient evidence")
    label = STATUS[status]
    if status == "correct_complete" and provider.name != "gemini":
        label = "Phản hồi chưa xác nhận mức độ đáp ứng toàn bộ đề bài"
    parts = [label + "."]
    if verified_strength:
        parts.append(f'Điểm làm được: {strength} (Dẫn chứng: “{strength_quote}”)')
    errors = []
    for entry in diagnosis["errors"]:
        quote = entry["quote"]
        if not quote.strip() or quote not in q["ora_answer"]:
            raise ValueError("invalid quote")
        error = {key: entry[key] for key in ("quote", "why_wrong", "correction")}
        errors.append(error)
        parts.append(f'Đoạn sai: “{quote}”. Vì sao sai: {error["why_wrong"]} Cách sửa: {error["correction"]}')
    missing = list(diagnosis["missing"])
    parts.extend("Ý cần bổ sung: " + value for value in missing)
    if ((status == "correct_complete" and (errors or missing))
            or (status == "has_error" and not errors)
            or (status in {"incomplete", "not_met"} and not missing)):
        raise ValueError("inconsistent diagnosis")
    raw_steps = [] if status == "correct_complete" else roadmap["steps"]
    steps = [{key: step[key] for key in ("activity", "reason", "completion_check")} for step in raw_steps]
    plan = " ".join(f'{x["activity"]} Lý do: {x["reason"]} Cách kiểm tra: {x["completion_check"]}' for x in steps)
    qid = q["block_id"]
    variant = payload.get("model_variant", provider.model)
    if not isinstance(variant, str) or not variant.strip():
        raise ValueError("invalid model variant")
    def finding_id(kind, text):
        return hashlib.sha256(f"{qid}\0{kind}\0{text}".encode()).hexdigest()[:24]

    for error in errors:
        error["id"] = finding_id("error", error["quote"] + "\0" + error["why_wrong"])
    missing_items = [{"id": finding_id("missing", text), "text": text} for text in missing]
    if placeholder and diagnosis["missing_quotes"][0]:
        missing_items[0]["quote"] = diagnosis["missing_quotes"][0]
    references = {f"{kind}:{index}": item["id"]
                  for kind, findings in (("error", errors), ("missing", missing_items))
                  for index, item in enumerate(findings, 1)}
    used_step_ids = set()
    for raw, step in zip(raw_steps, steps, strict=True):
        refs = raw.get("finding_refs")
        if refs is not None and (not isinstance(refs, list)
                                 or any(not isinstance(ref, str) or ref not in references for ref in refs)):
            raise ValueError("invalid finding reference")
        ids = list(dict.fromkeys(references[ref] for ref in (refs or [])))
        step["finding_ids"] = ids
        step["id"] = finding_id("step", json.dumps([step, sorted(ids)], sort_keys=True, ensure_ascii=False))
        if step["id"] in used_step_ids:
            raise ValueError("duplicate roadmap step")
        used_step_ids.add(step["id"])
    result = {"provider": provider.name, "model_variant": variant, "result": {
        "danh_gia": [{"question_id": qid, "status": status, "label": label,
                      "strength": strength if verified_strength else "",
                      "strength_quote": strength_quote if verified_strength else "",
                      "errors": errors, "missing": missing, "missing_items": missing_items}],
        "lo_trinh": [{"question_id": qid, "steps": steps}],
    }}
    return result, " ".join(parts), plan


def log_provider_error(provider, request_id, error):
    LOG.warning("Assessment failure provider=%s model=%s request_id=%s upstream_status=%s exception=%s",
                provider.name, provider.model, request_id, error.upstream_status, error.kind)


def log_course_validation_failure(provider, request_id, error):
    """Log validation diagnostics without student data, prompts, or exception input values."""
    known_reasons = {
        "Qwen chapter IDs do not match the course source": "chapter_ids_mismatch_or_duplicate",
        "course assessment does not cover the full curriculum": "curriculum_coverage_mismatch",
        "course assessment exceeded output bounds": "output_bounds_exceeded",
        "priority points outside course": "priority_chapter_outside_course",
        "unsupported advice revision": "unsupported_revision",
    }
    if isinstance(error, ValidationError):
        safe_errors = []
        for item in error.errors(include_input=False)[:8]:
            loc = ".".join(str(part) for part in item.get("loc", ()))[:120]
            error_type = str(item.get("type", "unknown"))[:80]
            safe_errors.append(f"{loc}:{error_type}")
        LOG.warning("Course competency schema validation failed request_id=%s provider=%s model=%s fields=%s",
                    request_id, provider.name, provider.model, ",".join(safe_errors) or "unknown")
        return
    if isinstance(error, ValueError):
        reason = known_reasons.get(str(error), "unclassified_value_error")
        LOG.warning("Course competency validation failed request_id=%s provider=%s model=%s reason=%s",
                    request_id, provider.name, provider.model, reason)


def analyze(data, progress, provider: AssessmentProvider, request_id, cache=None, owner=None):
    questions = data["questions"]
    submissions = [q for q in questions if q.get("question_type") == "openassessment"
                   and ("ora_answer" in q or q.get("earned") is not None)]
    quiz_assessment, quiz_path = quiz_summary(questions)
    assessment, plans, missing, ora_results, items = [], [], [], [], []
    first_error = None
    failed = insufficient = not_processed = 0

    def record(row, status, reason=None, message=None):
        items.append({"block_id": row["block_id"], "title": row["question_title"],
                      "status": status, "reason_code": reason, "message": message,
                      "prompts": row.get("ora_prompts", []), "rubric": row.get("ora_rubric", []),
                      "answer": row.get("ora_answer"), "chapter_id": row.get("chapter_id"),
                      "chapter_name": row.get("chapter_name"), "earned": row.get("earned"),
                      "possible": row.get("possible")})
    # ORA_PARALLEL_BATCH
    workers = max(1, min(4, int(os.environ.get("ORA_PARALLEL_WORKERS", "3"))))
    if provider.name != "gemini":
        workers = 1
    prefetched = {}

    def prefetch_batch(start):
        pending = []
        for idx in range(start, min(start + workers, len(submissions))):
            row = submissions[idx]
            if not (row.get("ora_answer") or "").strip() or not row.get("ora_prompts"):
                continue
            k = None if cache is None else (
                EVALUATION_REVISION, owner, provider.name, provider.model,
                getattr(provider, "url", None), data["course_id"],
                hashlib.sha256(json.dumps(
                    row, sort_keys=True, ensure_ascii=False,
                    default=str).encode()).digest()
            )
            if k is not None and k in cache:
                continue
            saved = ora_cache_load(k) if owner is not None and k is not None else None
            if saved is not None:
                cache[k] = saved
                if len(cache) > 256:
                    cache.popitem(last=False)
                continue
            pending.append((idx, row))

        if pending:
            with ThreadPoolExecutor(
                max_workers=workers,
                thread_name_prefix="ora-gemini"
            ) as executor:
                for idx, row in pending:
                    prefetched[idx] = executor.submit(
                        provider.evaluate, data["course_id"], row
                    )

    for i, q in enumerate(submissions, 1):
        if workers > 1 and (i - 1) % workers == 0:
            progress(f"Đang phân tích nhóm bài tự luận {i}-{min(i + workers - 1, len(submissions))}/{len(submissions)}.")
            prefetch_batch(i - 1)

        progress(f"Đang phân tích bài tự luận {i}/{len(submissions)}.")
        title = q["question_title"]
        if not (q.get("ora_answer") or "").strip() or not q.get("ora_prompts"):
            missing.append(title + " (thiếu đề hoặc bài viết dạng văn bản)")
            insufficient += 1
            record(q, "insufficient_evidence", "no_text", "Thiếu đề hoặc bài viết dạng văn bản.")
            continue
        try:
            key = None if cache is None else (EVALUATION_REVISION, owner, provider.name, provider.model, getattr(provider, "url", None),
                data["course_id"], hashlib.sha256(json.dumps(q, sort_keys=True, ensure_ascii=False,
                                                            default=str).encode()).digest())
            disk_cached = ora_cache_load(key) if owner is not None and key is not None and key not in cache else None
            if disk_cached is not None:
                normalized, feedback, plan = disk_cached
                cache[key] = disk_cached
                if len(cache) > 256:
                    cache.popitem(last=False)
            elif key is not None and key in cache:
                normalized, feedback, plan = cache[key]
                cache.move_to_end(key)
            else:
                future = prefetched.pop(i - 1, None)
                payload = (future.result() if future is not None
                           else provider.evaluate(data["course_id"], q))
                normalized, feedback, plan = format_ora(q, payload, provider)
                if key is not None and normalized["result"]["danh_gia"][0]["status"] != "insufficient_evidence":
                    cache[key] = normalized, feedback, plan
                    if owner is not None:
                        ora_cache_save(key, (normalized, feedback, plan))
                    if len(cache) > 256:
                        cache.popitem(last=False)
        except ProviderError as exc:
            log_provider_error(provider, request_id, exc)
            first_error = first_error or exc
            missing.append(f"{title} ({exc.detail})")
            # Provider availability/configuration failure affects the remaining requests.
            failed += 1
            record(q, "failed", "provider_error", exc.detail)
            if exc.upstream_status == 400:
                continue
            not_processed += len(submissions[i:])
            missing.extend(row["question_title"] + " (chưa xử lý)" for row in submissions[i:])
            for row in submissions[i:]:
                record(row, "not_processed", "provider_error", "Chưa xử lý do dịch vụ AI gặp lỗi.")
            break
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reason = getattr(exc, "reason", None)
            if reason not in REASONS:
                reason = "invalid_response"
            detail = REASONS.get(reason, INVALID)
            failure = ProviderError(502, detail, kind=f"{type(exc).__name__}:{reason}")
            log_provider_error(provider, request_id, failure)
            first_error = first_error or failure
            missing.append(f"{title} ({detail})")
            failed += 1
            record(q, "failed", reason, detail)
            continue
        status = normalized["result"]["danh_gia"][0]["status"]
        insufficient += status == "insufficient_evidence"
        record(q, "insufficient_evidence" if status == "insufficient_evidence" else "evaluated")
        if status == "insufficient_evidence":
            missing.append(f"{title} ({feedback})")
            continue
        ora_results.append(normalized)
        assessment.append(title + " — " + feedback)
        if plan:
            plans.append(title + " — " + plan)
    # "evaluated" gồm cả bài AI kết luận chưa đủ căn cứ (đếm riêng ở "insufficient").
    coverage = {"submitted": len(submissions), "evaluated": len(assessment), "skipped": len(missing),
                "failed": failed, "insufficient": insufficient, "not_processed": not_processed,
                "complete": bool(submissions) and not missing}
    if first_error and not assessment and data.get("scope") != "course":
        first_error.coverage = coverage
        first_error.items = items
        raise first_error
    summary = (f"AI phân tích {len(assessment)}/{len(submissions)} bản ghi bài tự luận."
               if submissions else "Chưa tìm thấy bản ghi ORA có văn bản trong phạm vi này.")
    if missing:
        summary += " Chưa đánh giá: " + "; ".join(missing) + "."
    not_enough = ["Chưa có tư vấn tự luận đủ căn cứ cho phạm vi này."] if not plans else []
    result = {"assessment": "\n\n".join([summary, *assessment, quiz_assessment]),
              "learning_path": "\n\n".join([*plans, *not_enough, quiz_path]),
              "ora_results": ora_results}
    if data.get("scope") == "course":
        result["course_evidence"] = build_course_evidence(data, items, quiz_path)
        chapters = {}
        for item in items:
            chapter = chapters.setdefault(item["chapter_id"], {
                "chapter_id": item["chapter_id"], "title": item["chapter_name"] or "Chưa xác định chương",
                "evaluated": 0, "failed": 0, "insufficient_evidence": 0, "not_processed": 0,
            })
            chapter[item["status"]] += 1
        result["ora_chapters"] = list(chapters.values())
    if len(assessment) < 2:
        result["assessment"] += "\n\nChưa đủ bài tự luận đã phân tích để nhận xét xu hướng hoặc năng lực chung."
    return result, {**coverage, "items": items}


def install(base):
    app = base.app
    old = [r for r in app.router.routes if getattr(r, "path", None) == PREFIX
           and "GET" in getattr(r, "methods", ())]
    if len(old) != 1:
        raise RuntimeError("V3 setup expected one /api/me/assessment GET")
    app.router.routes.remove(old[0])
    app.openapi_schema = None
    jobs = {}
    cache = OrderedDict()  # Accessed only by this process’s single assessment worker.
    guard = threading.Lock()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="student-v3")

    @app.get("/api/me/course-ai/status")
    def course_ai_status(user=Depends(base.get_current_user)):
        del user
        try:
            gemini = configured_course_provider("gemini")
            gemini_state = {"configured": True, "available": True, "model": gemini.model, "default": True}
        except ProviderError:
            gemini_state = {"configured": False, "available": False, "model": None, "default": True}
        try:
            qwen = configured_course_provider("qwen")
            available = qwen.health()
            qwen_model = qwen.model
            configured = True
        except ProviderError:
            available, qwen_model, configured = False, None, False
        return {"providers": {"gemini": gemini_state,
                              "qwen": {"enabled": configured, "available": available, "model": qwen_model}}}

    def generate_course_advice(payload: CourseAdviceRequest, user):
        course_id = base.resolve_course(user, payload.course_id)
        source = base.get_assessment(user["username"], payload.history_id)
        if source is None or source.get("course_id") != course_id or source.get("scope") != "course":
            raise HTTPException(404, "Không tìm thấy đánh giá toàn khóa.")
        competency = (source.get("result") or {}).get("competency")
        if not isinstance(competency, dict) or competency.get("revision") != REVISION:
            raise HTTPException(409, "Đánh giá cũ cần được cập nhật trước khi nhận tư vấn cá nhân hóa.")
        fresh = load_student_data(user["username"], course_id, include_ora=True)
        safe = {**fresh, "scope": "course", "chapter_id": None}
        safe["questions"] = [{k: v for k, v in q.items() if k not in {"ora_answer", "ora_prompts", "ora_rubric"}}
                              for q in safe.get("questions", [])]
        if base.fingerprint_of(safe) != source.get("data_fingerprint"):
            raise HTTPException(409, "Dữ liệu học tập đã thay đổi. Hãy cập nhật đánh giá trước khi nhận tư vấn.")
        selected_advice_provider = payload.course_ai_provider
        saved_advice = (source.get("advice_variants") or {}).get(selected_advice_provider)
        if saved_advice and selected_advice_provider == "qwen":
            metadata = saved_advice.get("ai_metadata") or {}
            components = metadata.get("components") or {}
            if metadata.get("provider") != "qwen" or any(components.get(name, {}).get("provider") != "qwen" for name in ("direction", "methods", "roadmap")):
                saved_advice = None
        if saved_advice and saved_advice.get("revision") == REVISION:
            advice = saved_advice
        else:
            try:
                course_provider = configured_course_provider(selected_advice_provider)
                if selected_advice_provider == "qwen":
                    advice = advise_course_with_qwen(
                        competency, source.get("chapter_name") or course_id, course_provider)
                else:
                    advice = advise_course(competency, source.get("chapter_name") or course_id, course_provider)
                    advice["ai_metadata"] = {"provider": "gemini", "model": course_provider.model,
                                              "components": {name: {"provider": "gemini", "model": course_provider.model}
                                                             for name in ("direction", "methods", "roadmap")}}
            except ProviderError as exc:
                raise HTTPException(exc.status, exc.detail) from None
            except ValidationError as exc:
                LOG.warning("Course advice schema validation failed history_id=%s issue_count=%s",
                            payload.history_id, len(exc.errors()))
                raise HTTPException(502, "Tư vấn AI chưa đạt cấu trúc yêu cầu. Vui lòng thử lại.") from None
            except ValueError as exc:
                LOG.warning("Course advice validation failed history_id=%s reason=%s",
                            payload.history_id, str(exc))
                raise HTTPException(502, "Lộ trình AI chưa khớp chương hoặc kiến thức ưu tiên. Vui lòng thử lại.") from None
            advice = base.save_course_advice(user["username"], payload.history_id, advice,
                                             provider=selected_advice_provider)
        secret = getattr(base, "SESSION_SECRET", None)
        if not secret:
            raise HTTPException(503, "Không thể xác thực lộ trình tư vấn để chuyển thành kế hoạch.")
        links = {phase["id"]: {key: value for key, value in phase.items() if key != "id"}
                 for phase in advice["roadmap"]}
        roadmap_source = URLSafeSerializer(secret, salt="study-plan-roadmap-v1").dumps(
            [user["username"], payload.history_id, links])
        return {"course_id": course_id, "history_id": payload.history_id,
                "evaluated_at": source.get("created_at"), "competency_revision": REVISION,
                **advice, "roadmap_source": roadmap_source}


    def advice_work(job, payload, user):
        try:
            with guard:
                job["detail"] = "Đang xây dựng tư vấn và lộ trình học tập."

            response = generate_course_advice(payload, user)
            status = 200

        except HTTPException as exc:
            response = {"detail": exc.detail}
            status = exc.status_code

        except Exception as exc:
            LOG.error("Course advice job failed kind=%s", type(exc).__name__)
            response = {"detail": "Không thể tạo tư vấn học tập lúc này."}
            status = 502

        with guard:
            job.update(
                response=response,
                status=status,
                finished=time.monotonic(),
            )

    @app.post("/api/me/course-advice")
    def create_course_advice(
        payload: CourseAdviceRequest,
        request: Request,
        user=Depends(base.get_current_user),
    ):
        # Compatibility with existing clients.
        if request.headers.get("X-SmartLearning-Advice") != "poll-v1":
            return generate_course_advice(payload, user)

        username = user["username"]
        sid = request.session.get("session_id")

        if not sid:
            raise HTTPException(401, "Phiên đăng nhập không hợp lệ.")

        key = (
            sid,
            payload.course_id,
            payload.history_id,
            payload.course_ai_provider,
        )

        with guard:
            now = time.monotonic()

            for expired in [
                ref for ref, job in jobs.items()
                if job["status"] is not None
                and now - job["finished"] > TTL
            ]:
                del jobs[expired]

            pending = [
                (ref, job) for ref, job in jobs.items()
                if job["status"] is None
            ]

            existing = next(
                (
                    (ref, job) for ref, job in pending
                    if job.get("kind") == "course_advice"
                    and job["username"] == username
                    and job["key"] == key
                ),
                None,
            )

            if existing:
                ref, job = existing
            else:
                if any(j["username"] == username for _, j in pending):
                    raise HTTPException(
                        429,
                        "Tài khoản đang có tác vụ AI chưa hoàn tất.",
                    )

                if len(pending) >= MAX_PENDING:
                    raise HTTPException(503, "Hàng đợi AI đang đầy.")

                ref = secrets.token_urlsafe(24)
                job = jobs[ref] = {
                    "kind": "course_advice",
                    "username": username,
                    "session_id": sid,
                    "key": key,
                    "status": None,
                    "finished": None,
                    "detail": "Đang chờ đến lượt tư vấn.",
                }

                try:
                    pool.submit(advice_work, job, payload, user)
                except Exception:
                    del jobs[ref]
                    raise

            return JSONResponse(
                {
                    "advice_job": ref,
                    "detail": job["detail"],
                },
                status_code=202,
                headers={"Cache-Control": "no-store"},
            )

    @app.get("/api/me/course-advice/jobs/{advice_job}")
    def poll_course_advice(
        advice_job: str,
        request: Request,
        user=Depends(base.get_current_user),
    ):
        sid = request.session.get("session_id")

        with guard:
            now = time.monotonic()

            for expired in [
                ref for ref, job in jobs.items()
                if job["status"] is not None
                and now - job["finished"] > TTL
            ]:
                del jobs[expired]

            job = jobs.get(advice_job)

            if (
                not job
                or job.get("kind") != "course_advice"
                or job["username"] != user["username"]
                or job.get("session_id") != sid
            ):
                raise HTTPException(
                    404,
                    "Không tìm thấy lượt tư vấn trong phiên này.",
                )

            if job["status"] is None:
                return JSONResponse(
                    {
                        "advice_job": advice_job,
                        "detail": job["detail"],
                    },
                    status_code=202,
                    headers={"Cache-Control": "no-store"},
                )

            return JSONResponse(
                jsonable_encoder(job["response"]),
                status_code=job["status"],
                headers={"Cache-Control": "no-store"},
            )

    def work(job, user, course_id, scope, chapter_id, block_id, session, provider, course_provider=None):
        def progress(message):
            with guard:
                job["detail"] = message
        active_provider = provider
        try:
            progress("Đang đọc dữ liệu Open edX và xác minh ghi danh.")
            selected = base.resolve_course(user, course_id)
            data = base.choose_learning_scope(
                load_student_data(user["username"], selected, include_ora=True), scope, chapter_id,
            )
            analysis_data = data
            if block_id is not None:
                selected_question = next((question for question in data["questions"]
                    if question.get("block_id") == block_id
                    and question.get("question_type") == "openassessment"), None)
                if selected_question is None:
                    raise HTTPException(404, "Không tìm thấy bài tự luận trong khóa và chương đã chọn.")
                analysis_data = {**data, "questions": [selected_question], "selected_block_id": block_id}
            model = provider.model
            persistent_key = persistent_assessment_cache_key(
                user["username"], provider, analysis_data, block_id,
            )
            cached = None
            saved = None
            lookup = getattr(base, "find_cached_assessment", None)
            if callable(lookup):
                cached = lookup(user["username"], selected, scope, data.get("chapter_id"),
                                model, persistent_key)
            reusable = reusable_assessment_state(analysis_data, cached["result"]) if cached else None
            if reusable:
                result = cached["result"]
                ora_items, coverage = reusable
                saved = {"id": cached["id"], "created_at": cached["created_at"], "data_changed": False}
                progress("Đã dùng lại kết quả đánh giá hợp lệ của bộ dữ liệu không đổi.")
                existing_meta = (result.get("competency") or {}).get("ai_metadata") or {}
                if (scope == "course" and block_id is None and course_provider is not None and
                        (existing_meta.get("provider") != course_provider.name or
                         existing_meta.get("model") != course_provider.model)):
                    active_provider = course_provider
                    progress("Đang tạo lại phần đánh giá năng lực bằng provider đã chọn.")
                    try:
                        result["competency"] = assess_course(data, ora_items, result.get("ora_results", []),
                                                              course_provider, request_id=job["request_id"])
                    except ProviderError:
                        raise
                    except (ValueError, ValidationError) as exc:
                        log_course_validation_failure(course_provider, job["request_id"], exc)
                        raise ProviderError(502, "Đánh giá toàn khóa chưa đạt cấu trúc yêu cầu. Vui lòng thử lại.") from None
                    result["course_ai"] = result["competency"]["ai_metadata"]
                    result["course_learning_revision"] = REVISION
                    result["assessment"] = result["competency"]["overview"]
                    result["learning_path"] = "Tư vấn cá nhân hóa sẽ được tạo từ đánh giá toàn khóa hợp lệ."
                    history_safe = {**data, "questions": [
                        {k: v for k, v in q.items() if k not in {"ora_answer", "ora_prompts", "ora_rubric"}}
                        for q in data["questions"]]}
                    cache_state = reusable_assessment_state(analysis_data, result)
                    history_result = ({**result, "_assessment_cache_key": persistent_key}
                                      if cache_state else result)
                    saved = base.record_assessment(user["username"], selected, history_safe, history_result, model)
            else:
                result, coverage = analyze(analysis_data, progress, provider, job["request_id"], cache,
                                           user["username"])
                ora_items = coverage.pop("items")
                if scope == "course" and block_id is None:
                    if course_provider is None:
                        course_provider = configured_course_provider("gemini")
                    active_provider = course_provider
                    progress("Đang tổng hợp năng lực theo chương và toàn khóa.")
                    try:
                        result["competency"] = assess_course(data, ora_items, result.get("ora_results", []),
                                                              course_provider, request_id=job["request_id"])
                        result["course_ai"] = result["competency"]["ai_metadata"]
                        result["course_learning_revision"] = REVISION
                        result["assessment"] = result["competency"]["overview"]
                        result["learning_path"] = "Tư vấn cá nhân hóa sẽ được tạo từ đánh giá toàn khóa hợp lệ."
                    except ProviderError:
                        raise
                    except (ValueError, ValidationError) as exc:
                        log_course_validation_failure(course_provider, job["request_id"], exc)
                        raise ProviderError(502, "Đánh giá toàn khóa chưa đạt cấu trúc yêu cầu. Vui lòng thử lại.") from None
            history_safe = {**data, "questions": [
                {k: v for k, v in q.items() if k not in {"ora_answer", "ora_prompts", "ora_rubric"}}
                for q in data["questions"]]}
            if block_id is not None:
                history_safe["selected_block_id"] = block_id
            context_safe = {**analysis_data, "questions": [
                {k: v for k, v in q.items() if k not in {"ora_answer", "ora_prompts", "ora_rubric"}}
                for q in analysis_data["questions"]]}
            # Persist only a completed evaluation, not reports where all ORA calls failed.
            context_id = None
            if saved is not None:
                context_id = base.create_assistant_context(session, user, selected, result, context_safe, ora_items)
            elif ((scope == "course" and block_id is None and result.get("competency"))
                    or not coverage["submitted"] or coverage["evaluated"]):
                cache_state = reusable_assessment_state(analysis_data, result)
                history_result = ({**result, "_assessment_cache_key": persistent_key}
                                  if cache_state else result)
                saved = base.record_assessment(user["username"], selected, history_safe, history_result, model)
                context_id = base.create_assistant_context(session, user, selected, result, context_safe, ora_items)
            response = {"course_id": selected, "scope": scope, "chapter_id": data.get("chapter_id"),
                        "selected_block_id": block_id,
                        "chapter_name": data.get("chapter_name"), **result, "model": model,
                        "data_fingerprint": base.fingerprint_of(history_safe),
                        "provider": provider.name, "ora_coverage": coverage, "ora_items": ora_items,
                        "assessment_context_id": context_id, "history_id": saved["id"] if saved else None,
                        "evaluated_at": saved["created_at"] if saved else None,
                        "data_changed": saved["data_changed"] if saved else None}
            secret = getattr(base, "SESSION_SECRET", None)
            if saved and secret:
                steps = {step["id"]: {"question_id": row["question_id"], "finding_ids": step["finding_ids"]}
                         for envelope in result["ora_results"] for row in envelope["result"]["lo_trinh"]
                         for step in row["steps"]}
                if steps:
                    response["roadmap_source"] = URLSafeSerializer(secret, salt="study-plan-roadmap-v1").dumps(
                        [user["username"], saved["id"], steps])
            status = 200
        except ProviderError as exc:
            response, status = {"detail": exc.detail, "request_id": job["request_id"],
                                "provider": active_provider.name, "model": active_provider.model,
                                "upstream_status": exc.upstream_status}, exc.status
            if hasattr(exc, "coverage"):
                response.update(ora_coverage=exc.coverage, ora_items=[
                    {key: item[key] for key in ("block_id", "title", "status", "reason_code", "message")}
                    for item in exc.items
                ])
        except HTTPException as exc:
            response, status = {"detail": exc.detail}, exc.status_code
        except Exception as exc:
            log_provider_error(active_provider, job["request_id"],
                               ProviderError(502, "", kind=type(exc).__name__))
            response, status = {"detail": "Lỗi xử lý đánh giá V3. Kiểm tra terminal cổng 8000."}, 502
        with guard:
            job.update(response=response, status=status, finished=time.monotonic())

    def practice_work(job, course_id, provider, baseline, step, target_findings, answer):
        block_id = baseline["block_id"]
        activity = str(step.get("activity", "")).strip()
        completion_check = str(step.get("completion_check", "")).strip()
        baseline_text = [str(item.get("text", "")).strip() for item in target_findings]
        practice_prompt = [
            "Đề bài ORA gốc: " + "; ".join(str(value) for value in baseline.get("prompts", [])),
            "Rubric ORA gốc: " + "; ".join(
                value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                for value in baseline.get("rubric", [])
            ),
            "Mục tiêu luyện tập: " + activity,
            "Tiêu chí tự kiểm tra: " + completion_check,
            "Phát hiện được chọn từ lần đánh giá gốc: " + "; ".join(baseline_text),
            "Chỉ đánh giá câu trả lời mới theo mục tiêu đã chọn; không suy ra điểm chính thức hoặc năng lực toàn chương.",
        ]
        question = {
            "block_id": block_id,
            "question_title": "Thực hành cải thiện: " + str(baseline.get("title") or block_id),
            "ora_prompts": practice_prompt,
            "ora_rubric": [
                "Đánh giá câu trả lời luyện tập theo đúng mục tiêu và tiêu chí nêu trong đề luyện tập.",
                "Chỉ xác nhận đáp ứng khi câu trả lời có nội dung chuyên môn cụ thể làm bằng chứng.",
            ],
            "ora_answer": answer.strip(),
        }
        try:
            with guard:
                job["detail"] = "AI đang đối chiếu bài luyện tập với nhận xét gốc."
            payload = provider.evaluate(course_id, question)
            normalized, feedback, _ = format_ora(question, payload, provider)
            diagnosis = normalized["result"]["danh_gia"][0]
            status = diagnosis["status"]
            if status == "insufficient_evidence":
                level, label = "insufficient_evidence", "Chưa đủ căn cứ để so sánh"
            elif status == "correct_complete" and provider.name == "gemini":
                level, label = "improved", "Đã đáp ứng mục tiêu luyện tập"
            elif status == "correct_complete":
                level, label = "needs_review", "Có dấu hiệu đáp ứng; cần kiểm tra thêm"
            else:
                level, label = "needs_more_practice", "Còn nội dung cần cải thiện"
            response = {
                "course_id": course_id,
                "block_id": block_id,
                "step_id": step["id"],
                "provider": provider.name,
                "model": provider.model,
                "comparison": {
                    "level": level,
                    "label": label,
                    "baseline_status": baseline["diagnosis"].get("status"),
                    "target_finding_ids": [item["id"] for item in target_findings],
                    "baseline_findings": target_findings,
                    "practice_status": status,
                    "practice_feedback": feedback,
                    "practice_diagnosis": diagnosis,
                },
            }
            result_status = 200
        except ProviderError as exc:
            response = {"detail": exc.detail, "provider": provider.name, "model": provider.model}
            result_status = exc.status
            log_provider_error(provider, job["request_id"], exc)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            reason = getattr(exc, "reason", None)
            if reason not in REASONS:
                reason = "invalid_response"
            detail = REASONS.get(reason, INVALID)
            response = {"detail": detail, "provider": provider.name, "model": provider.model}
            result_status = 502
            log_provider_error(provider, job["request_id"], ProviderError(502, detail, kind=reason))
        except Exception as exc:
            response = {"detail": "Không thể đối chiếu bài luyện tập lúc này."}
            result_status = 502
            log_provider_error(provider, job["request_id"], ProviderError(502, "", kind=type(exc).__name__))
        with guard:
            job.update(response=response, status=result_status, finished=time.monotonic())

    @app.post(PREFIX + "/practice")
    def create_practice_job(payload: PracticeRequest, request: Request,
                            user=Depends(base.get_current_user)):
        if payload.scope != "chapter" or not base.COURSE_ID_RE.fullmatch(payload.course_id):
            raise HTTPException(400, "Phạm vi hoặc mã khóa học không hợp lệ.")
        if not payload.answer.strip():
            raise HTTPException(422, "Nhập câu trả lời luyện tập trước khi gửi.")
        selected = base.resolve_course(user, payload.course_id)
        session_id = request.session.get("session_id")
        context_entry = require_assessment_context(
            payload.assessment_context_id, session_id, user["username"], selected,
            payload.scope, payload.chapter_id,
        )
        practice_items = context_entry["data"].get("practice_items", [])
        baseline = next((item for item in practice_items if item.get("block_id") == payload.block_id), None)
        step = next((item for item in baseline.get("steps", []) if item.get("id") == payload.step_id), None) if baseline else None
        if baseline is None or step is None:
            raise HTTPException(404, "Không tìm thấy phát hiện hoặc bước luyện tập thuộc lượt đánh giá này.")

        diagnosis = baseline.get("diagnosis", {})
        findings = [
            {"id": item.get("id"), "type": "Cần sửa", "text": item.get("why_wrong", ""),
             "quote": item.get("quote", "")}
            for item in diagnosis.get("errors", []) if item.get("id") in step.get("finding_ids", [])
        ] + [
            {"id": item.get("id"), "type": "Cần bổ sung", "text": item.get("text", ""),
             "quote": item.get("quote", "")}
            for item in diagnosis.get("missing_items", []) if item.get("id") in step.get("finding_ids", [])
        ]
        if not findings or any(not isinstance(item["id"], str) or not item["text"] for item in findings):
            raise HTTPException(422, "Bước luyện tập chưa có phát hiện gốc đủ căn cứ để so sánh.")

        selection_key = (session_id, selected, payload.scope, payload.chapter_id)
        digest = hashlib.sha256(json.dumps(
            [payload.assessment_context_id, payload.block_id, payload.step_id, payload.answer.strip()],
            ensure_ascii=False, separators=(",", ":"),
        ).encode()).hexdigest()
        username = user["username"]
        with guard:
            now = time.monotonic()
            for expired in [key for key, job in jobs.items() if job["status"] is not None
                            and now - job["finished"] > TTL]:
                del jobs[expired]
            previous = next(((ref, job) for ref, job in jobs.items()
                             if job.get("kind") == "practice" and job["username"] == username
                             and job.get("attempt_id") == payload.attempt_id), None)
            if previous:
                ref, job = previous
                if job["payload_digest"] != digest or job["key"] != selection_key:
                    raise HTTPException(409, "Mã lượt luyện tập đã được dùng với nội dung khác.")
            else:
                pending = [job for job in jobs.values() if job["status"] is None]
                if any(job["username"] == username for job in pending):
                    raise HTTPException(429, "Tài khoản đang có một tác vụ AI chưa hoàn tất. Hãy đợi tác vụ đó xong.")
                if len(pending) >= MAX_PENDING:
                    raise HTTPException(503, "Hàng đợi AI đang đầy. Vui lòng thử lại sau.")
                try:
                    provider = configured_provider()
                except ProviderError as exc:
                    raise HTTPException(exc.status, exc.detail) from None
                ref = secrets.token_urlsafe(24)
                job = jobs[ref] = {
                    "kind": "practice", "key": selection_key, "username": username,
                    "session_id": session_id, "context_id": payload.assessment_context_id,
                    "attempt_id": payload.attempt_id, "payload_digest": digest,
                    "status": None, "finished": None, "detail": "Đang chờ đến lượt luyện tập.",
                    "provider": provider.name, "model": provider.model,
                    "request_id": secrets.token_hex(8),
                }
                try:
                    pool.submit(practice_work, job, selected, provider, baseline, step, findings, payload.answer)
                except Exception:
                    del jobs[ref]
                    raise
        return JSONResponse({"practice_job": ref, "detail": job["detail"], "provider": job["provider"],
                             "model": job["model"]}, status_code=202,
                            headers={"Cache-Control": "no-store"})

    @app.get(PREFIX + "/practice/{practice_job}")
    def poll_practice_job(practice_job: str, course_id: str, chapter_id: str,
                          assessment_context_id: str, request: Request,
                          user=Depends(base.get_current_user)):
        session_id = request.session.get("session_id")
        with guard:
            now = time.monotonic()
            for expired in [key for key, job in jobs.items() if job["status"] is not None
                            and now - job["finished"] > TTL]:
                del jobs[expired]
            job = jobs.get(practice_job)
            if (not job or job.get("kind") != "practice" or job["username"] != user["username"]
                    or job["session_id"] != session_id or job["context_id"] != assessment_context_id
                    or job["key"] != (session_id, course_id, "chapter", chapter_id)):
                raise HTTPException(404, "Không tìm thấy lượt luyện tập trong phiên này.")
            if job["status"] is None:
                return JSONResponse({"practice_job": practice_job, "detail": job["detail"]}, status_code=202,
                                    headers={"Cache-Control": "no-store"})
            return JSONResponse(jsonable_encoder(job["response"]), status_code=job["status"],
                                headers={"Cache-Control": "no-store"})

    @app.get(PREFIX)
    def assess(request: Request, course_id: str | None = None, scope: str = "course",
               chapter_id: str | None = None, block_id: str | None = None, v3_job: str | None = None,
               course_ai_provider: str = "qwen",
               user=Depends(base.get_current_user)):
        if course_ai_provider not in {"gemini", "qwen"}:
            raise HTTPException(400, "Provider đánh giá khóa học chỉ được là gemini hoặc qwen.")
        if v3_job is None:
            if scope not in {"course", "chapter"} or (
                scope == "chapter" and not (chapter_id or "").strip()
            ):
                raise HTTPException(400, "Phạm vi đánh giá không hợp lệ.")
            if block_id is not None and (scope != "chapter" or not (chapter_id or "").strip()):
                raise HTTPException(400, "Chọn chương hợp lệ trước khi phân tích một bài tự luận.")
            if course_id is not None and not base.COURSE_ID_RE.fullmatch(course_id):
                raise HTTPException(400, "Mã khóa học không hợp lệ.")

        sid = request.session.get("session_id")
        username = user["username"]
        use_course_ai = scope == "course" and block_id is None
        selected_course_provider = None
        if v3_job is None and use_course_ai:
            try:
                selected_course_provider = configured_course_provider(course_ai_provider)
            except ProviderError as exc:
                raise HTTPException(exc.status, exc.detail) from None
        provider_key = ((selected_course_provider.name, selected_course_provider.model)
                        if selected_course_provider else None)
        key = sid, course_id, scope, chapter_id, block_id, provider_key
        with guard:
            now = time.monotonic()
            for expired in [k for k, j in jobs.items() if j["status"] is not None
                            and now - j["finished"] > TTL]:
                del jobs[expired]
            if v3_job is not None:
                job = jobs.get(v3_job)
                if (not job or job.get("kind") != "assessment" or job["username"] != username or
                        job.get("key", ())[:5] != key[:5] or
                        (job.get("course_ai_provider") is not None and
                         job.get("course_ai_provider") != course_ai_provider)):
                    raise HTTPException(404, "Không tìm thấy lượt đánh giá trong phiên này.")
                if job["status"] is not None:
                    return JSONResponse(jsonable_encoder(job["response"]), status_code=job["status"],
                                        headers={"Cache-Control": "no-store"})
                ref = v3_job
            else:
                if request.headers.get("X-SmartLearning-V3") != "poll-v1":
                    raise HTTPException(409, "Hãy tải lại trang để nạp phần chờ kết quả V3.")
                pending = [(ref, job) for ref, job in jobs.items() if job["status"] is None]
                existing = next(
                    ((ref, job) for ref, job in pending if job.get("kind") == "assessment"
                     and job["key"] == key and job["username"] == username),
                    None,
                )
                if existing is not None:
                    ref, job = existing
                else:
                    if any(job["username"] == username for _, job in pending):
                        raise HTTPException(
                            429,
                            "Tài khoản của bạn đang có lượt đánh giá chưa hoàn tất. "
                            "Vui lòng đợi lượt đó hoàn tất trước khi yêu cầu đánh giá mới.",
                        )
                    if len(pending) >= MAX_PENDING:
                        raise HTTPException(503, "Hàng đợi V3 đang đầy. Vui lòng thử lại sau.")
                    try:
                        provider = configured_provider()
                    except ProviderError as exc:
                        raise HTTPException(exc.status, exc.detail) from None
                    ref = secrets.token_urlsafe(24)
                    job = jobs[ref] = {
                        "kind": "assessment", "key": key, "username": username, "status": None,
                        "finished": None, "detail": "Đang chờ đến lượt.",
                        "provider": provider.name, "model": provider.model, "request_id": secrets.token_hex(8),
                        "course_ai_provider": course_ai_provider if use_course_ai else None,
                        "course_ai_model": selected_course_provider.model if selected_course_provider else None,
                    }
                    try:
                        pool.submit(work, job, user, course_id, scope, chapter_id, block_id, sid, provider,
                                    selected_course_provider)
                    except Exception:
                        del jobs[ref]
                        raise
            return JSONResponse({"v3_job": ref, "detail": job["detail"], "provider": job["provider"],
                                 "model": job["model"],
                                 "course_ai_provider": job.get("course_ai_provider"),
                                 "course_ai_model": job.get("course_ai_model")}, status_code=202,
                                headers={"Cache-Control": "no-store"})
