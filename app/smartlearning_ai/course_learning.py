"""Structured, course-wide competency assessment and personalized advice."""
import json
import logging
import secrets
import unicodedata
import re
from pydantic import BaseModel, ConfigDict, Field, ValidationError

REVISION = 2
LOG = logging.getLogger(__name__)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Chapter(Strict):
    chapter_id: str
    overview: str = Field(min_length=1, max_length=500)
    strengths: list[str]
    limitations: list[str]
    focus: list[str]
    evidence: list[str]
    limits: str = Field(max_length=400)


class Priority(Strict):
    topic: str = Field(min_length=1, max_length=160)
    chapter_id: str
    reason: str = Field(min_length=1, max_length=300)


class Competency(Strict):
    revision: int
    conclusion: str = Field(min_length=1, max_length=180)
    overview: str = Field(min_length=1, max_length=1000)
    chapters: list[Chapter]
    strengths: list[str]
    limitations: list[str]
    priorities: list[Priority]
    limits: list[str]


class Methods(Strict):
    how_to_learn: str = Field(min_length=1, max_length=500)
    how_to_review: str = Field(min_length=1, max_length=500)
    how_to_practice: str = Field(min_length=1, max_length=500)
    how_to_check: str = Field(min_length=1, max_length=500)


class Phase(Strict):
    title: str = Field(min_length=1, max_length=120)
    topic: str = Field(min_length=1, max_length=180)
    chapter_id: str
    duration: str = Field(min_length=1, max_length=100)
    activities: list[str]
    goal: str = Field(min_length=1, max_length=300)
    success_criteria: str = Field(min_length=1, max_length=300)


class Advice(Strict):
    revision: int
    direction: str = Field(min_length=1, max_length=700)
    methods: Methods
    roadmap: list[Phase]


class CourseAdviceContent(Strict):
    revision: int
    direction: str = Field(min_length=1, max_length=700)
    methods: Methods


class CourseRoadmap(Strict):
    revision: int
    roadmap: list[Phase]


def _gemini_json(provider, system, payload, schema):
    from google import genai
    from google.genai import types
    from ai_engine.assessment_provider import ProviderError
    if provider.name != "gemini" or not getattr(provider, "key", ""):
        raise ProviderError(503, "Đánh giá tổng hợp toàn khóa cần cấu hình AI Gemini.")
    try:
        with genai.Client(vertexai=False, api_key=provider.key,
                          http_options=types.HttpOptions(
                              timeout=60_000,
                              retry_options=types.HttpRetryOptions(
                                  attempts=3, initial_delay=1, max_delay=4, exp_base=2, jitter=0.5,
                                  http_status_codes=[408, 429, 500, 502, 503, 504],
                              ),
                          )) as client:
            reply = client.models.generate_content(
                model=provider.model,
                contents=json.dumps(payload, ensure_ascii=False),
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    response_mime_type="application/json",
                    response_json_schema=schema.model_json_schema(),
                    max_output_tokens=8192,
                ),
            )
        candidates = reply.candidates or []
        if not candidates:
            raise ProviderError(502, "Gemini không trả kết quả đánh giá.", kind="no_candidate")
        finish = candidates[0].finish_reason
        if finish != types.FinishReason.STOP:
            reason = getattr(finish, "name", None) or "unknown"
            raise ProviderError(502, "Gemini dừng trước khi hoàn tất kết quả đánh giá.", kind=f"finish_{reason}")
        try:
            return schema.model_validate_json(reply.text or "")
        except ValidationError:
            LOG.warning("Course structured response failed local schema validation model=%s", provider.model)
            raise ProviderError(502, "Gemini trả kết quả chưa đúng cấu trúc đánh giá.", kind="schema_validation") from None
    except ProviderError:
        raise
    except Exception as exc:
        code = getattr(exc, "code", None)
        LOG.warning("Course structured generation failed model=%s exception=%s upstream_status=%s",
                    provider.model, type(exc).__name__, code if type(code) is int else None)
        if type(code) is int:
            status = {408: 504, 429: 429, 503: 503, 504: 504}.get(code, 502)
            detail = {
                400: "Gemini từ chối cấu trúc hoặc kích thước dữ liệu đánh giá.",
                401: "Gemini không xác thực được cấu hình backend.",
                403: "Gemini từ chối quyền gọi model.",
                404: "Gemini không tìm thấy model đã cấu hình.",
                429: "Gemini đã hết hạn mức. Vui lòng thử lại sau.",
                500: "Gemini gặp lỗi nội bộ.",
                503: "Gemini đang quá tải hoặc tạm thời không khả dụng.",
                408: "Gemini phản hồi quá thời gian chờ.",
                504: "Gemini phản hồi quá thời gian chờ.",
            }.get(code, "Gemini trả lỗi khi xử lý đánh giá.")
            raise ProviderError(status, detail, upstream_status=code, kind=type(exc).__name__) from None
        raise ProviderError(502, "Không tạo được kết quả học tập có cấu trúc. Vui lòng thử lại.",
                            kind=type(exc).__name__) from None


def _qwen_json(provider, task, payload, schema, request_id=None):
    from ai_engine.assessment_provider import ProviderError
    generated = provider.generate(task, payload, schema.model_json_schema(), request_id=request_id)
    try:
        return generated, schema.model_validate(generated.result)
    except ValidationError as exc:
        safe_errors = []
        for item in exc.errors(include_input=False)[:8]:
            loc = ".".join(str(part) for part in item.get("loc", ()))[:120]
            error_type = str(item.get("type", "unknown"))[:80]
            safe_errors.append(f"{loc}:{error_type}")
        LOG.warning("Course AI schema validation failed request_id=%s task=%s provider=%s model=%s fields=%s",
                    request_id or "untracked", task, getattr(provider, "name", "unknown"),
                    getattr(generated, "model", "unknown"), ",".join(safe_errors) or "unknown")
        raise ProviderError(502, "Qwen trả kết quả chưa đúng cấu trúc yêu cầu.",
                            kind="qwen_schema_validation") from None


def _has_vietnamese_diacritic(value):
    normalized = unicodedata.normalize("NFD", value)
    return any(unicodedata.category(char) == "Mn" for char in normalized)


def assessment_evidence(data, ora_items, ora_results):
    chapters = []
    definitions = data.get("chapters") or []
    known = {str(c.get("chapter_id")): c for c in definitions if c.get("chapter_id")}
    questions = data.get("questions") or []
    for cid, definition in known.items():
        rows = [q for q in questions if str(q.get("chapter_id") or "") == cid]
        graded = [q for q in rows if isinstance(q.get("earned"), (int, float))
                  and isinstance(q.get("possible"), (int, float)) and q["possible"] > 0]
        ora_ids = {str(item.get("block_id")) for item in ora_items
                   if str(item.get("chapter_id") or "") == cid and item.get("status") == "evaluated"}
        ora = []
        for envelope in ora_results:
            for diagnosis in (envelope.get("result") or {}).get("danh_gia", []):
                if str(diagnosis.get("question_id")) not in ora_ids:
                    continue
                ora.append({"id": diagnosis.get("question_id"), "strength": diagnosis.get("strength"),
                            "errors": [finding.get("why_wrong") for finding in diagnosis.get("errors", [])],
                            "missing": diagnosis.get("missing", [])})
        chapters.append({
            "chapter_id": cid, "name": definition.get("chapter_name") or "",
            "items": len(rows), "graded": len(graded), "ungraded": len(rows) - len(graded),
            "earned": sum(float(q["earned"]) for q in graded),
            "possible": sum(float(q["possible"]) for q in graded),
            "ora_feedback": ora,
        })
    return {"course_name": data.get("course_name") or data.get("course_id"),
            "chapters": chapters,
            "unassigned_items": sum(not q.get("chapter_id") for q in questions),
            "unassigned_ora_feedback": [i.get("summary") for i in ora_items
                                        if not i.get("chapter_id") and i.get("status") == "evaluated"]}


def _qwen_evidence_payload(evidence):
    payload = json.loads(json.dumps(evidence, ensure_ascii=False))
    for chapter in payload["chapters"]:
        catalog = []
        if chapter["graded"]:
            catalog.append(
                f"Điểm quan sát: {chapter['graded']}/{chapter['items']} câu có điểm; "
                f"tổng {chapter['earned']:g}/{chapter['possible']:g}."
            )
        for feedback in chapter.get("ora_feedback", []):
            if feedback.get("strength"):
                catalog.append(feedback["strength"])
            catalog.extend(value for value in feedback.get("errors", []) if isinstance(value, str) and value)
            catalog.extend(value for value in feedback.get("missing", []) if isinstance(value, str) and value)
        chapter["evidence_catalog"] = catalog[:6]
    return payload


def _validate_qwen_competency(response, source):
    source_by_id = {chapter["chapter_id"]: chapter for chapter in source["chapters"]}
    returned_ids = [chapter.chapter_id for chapter in response.chapters]
    if len(returned_ids) != len(set(returned_ids)) or set(returned_ids) != set(source_by_id):
        raise ValueError("Qwen chapter IDs do not match the course source")
    all_strengths = set()
    all_limitations = set()
    for chapter in response.chapters:
        evidence = source_by_id[chapter.chapter_id]
        feedback = evidence.get("ora_feedback", [])
        supported_strengths = {item["strength"] for item in feedback if item.get("strength")}
        supported_limitations = {
            value for item in feedback for value in [*item.get("errors", []), *item.get("missing", [])]
            if isinstance(value, str) and value
        }
        catalog = _qwen_evidence_payload({"chapters": [evidence]})["chapters"][0]["evidence_catalog"]
        if evidence["graded"] == 0 and not feedback:
            # Missing observations are never converted into a weak result. Discard
            # any model-generated claims for this chapter and state the limitation.
            chapter.strengths = []
            chapter.limitations = []
            chapter.focus = []
            chapter.evidence = []
            chapter.overview = "Chưa đủ dữ liệu có điểm hoặc phản hồi ORA để nhận xét chương này."
            chapter.limits = "Chưa có dữ liệu quan sát; không thể kết luận năng lực chương."
            continue
        # These fields are source-backed records, not free-form AI claims. Keep only
        # exact source strings and let the backend populate citations deterministically.
        chapter.evidence = catalog
        chapter.strengths = list(dict.fromkeys(value for value in chapter.strengths if value in supported_strengths))
        chapter.limitations = list(dict.fromkeys(value for value in chapter.limitations if value in supported_limitations))
        chapter.focus = list(dict.fromkeys(value for value in chapter.focus if value in supported_limitations))
        # Preserve verified ORA observations if Qwen's
        # wording did not survive exact-source validation.
        if not chapter.strengths:
            chapter.strengths = list(dict.fromkeys(
                item["strength"] for item in feedback
                if isinstance(item.get("strength"), str)
                and item["strength"].strip()
            ))

        if not chapter.limitations:
            chapter.limitations = list(dict.fromkeys(
                value for item in feedback
                for value in [
                    *item.get("errors", []),
                    *item.get("missing", [])
                ]
                if isinstance(value, str) and value.strip()
            ))

        all_strengths.update(chapter.strengths)
        all_limitations.update(chapter.limitations)
        graded = evidence["graded"]
        total = evidence["items"]
        ora_count = len(feedback)
        chapter.overview = (
            f"Có điểm ở {graded}/{total} câu và {ora_count} phản hồi ORA trong dữ liệu hiện có."
            if graded else f"Chưa có điểm; có {ora_count} phản hồi ORA trong dữ liệu hiện có."
        )
        chapter.limits = "Nhận xét chỉ đại diện cho dữ liệu điểm và phản hồi ORA hiện có."
    # Rebuild aggregate lists from the chapter-level statements that survived
    # exact-source validation, rather than trusting free-form model summaries.
    priority_sources = []
    for chapter in source["chapters"]:
        for item in chapter.get("ora_feedback", []):
            for finding in [*item.get("errors", []), *item.get("missing", [])]:
                if isinstance(finding, str) and 1 <= len(finding) <= 160:
                    priority_sources.append((chapter["chapter_id"], finding))
    allowed_priorities = set(priority_sources)
    ordered_priorities = []
    for priority in response.priorities:
        key = (priority.chapter_id, priority.topic)
        if key in allowed_priorities and key not in ordered_priorities:
            ordered_priorities.append(key)
    # Preserve Qwen's ordering when it cites a finding exactly, then include any
    # remaining source findings so Gemini's roadmap cannot silently omit them.
    for key in priority_sources:
        if key not in ordered_priorities:
            ordered_priorities.append(key)
    # Preserve Qwen ordering within each chapter while
    # avoiding concentration on the first chapter.
    grouped = {}
    for chapter_id, topic in ordered_priorities:
        grouped.setdefault(chapter_id, []).append(topic)

    balanced = []
    while len(balanced) < 8 and any(grouped.values()):
        for chapter_id, topics in grouped.items():
            if topics and len(balanced) < 8:
                balanced.append((chapter_id, topics.pop(0)))

    response.priorities = [
        Priority(
            topic=topic,
            chapter_id=chapter_id,
            reason="Ưu tiên dựa trên phản hồi bài tự luận."
        )
        for chapter_id, topic in balanced
    ]
    graded_total = sum(chapter["graded"] for chapter in source["chapters"])
    item_total = sum(chapter["items"] for chapter in source["chapters"])
    ora_total = sum(len(chapter.get("ora_feedback", [])) for chapter in source["chapters"])
    response.overview = (f"Có {graded_total}/{item_total} câu có điểm và {ora_total} phản hồi ORA "
                         "được dùng trong phạm vi dữ liệu hiện có. Đây không phải kết luận về phần kiến thức "
                         "không có dữ liệu.")
    response.conclusion = ("Chưa đủ dữ liệu để nhận xét năng lực toàn khóa."
                           if graded_total == 0 and ora_total == 0
                           else "Kết quả chỉ phản ánh các câu đã có điểm và phản hồi ORA được cung cấp.")
    response.strengths = sorted(all_strengths)
    response.limitations = sorted(all_limitations)
    response.limits = ["Không suy ra năng lực từ câu chưa có điểm.",
                       "Nhận xét định tính chỉ dùng phản hồi ORA có trong dữ liệu."]


def assess_course(data, ora_items, ora_results, provider, request_id=None):
    evidence = assessment_evidence(data, ora_items, ora_results)
    if getattr(provider, "name", None) == "qwen":
        generated, response = _qwen_json(provider, "course_competency", _qwen_evidence_payload(evidence),
                                         Competency, request_id=request_id)
        ai_metadata = {"provider": "qwen", "model": generated.model,
                       "checkpoint": generated.checkpoint, "request_id": generated.request_id,
                       "elapsed_ms": generated.elapsed_ms}
        _validate_qwen_competency(response, evidence)
        ai_metadata["evidence_policy"] = (
            "qwen_selection_with_verified_ora_source_fallback"
        )

    else:
        response = _gemini_json(provider,
            "Bạn là chuyên gia đánh giá năng lực học tập đại học. Phân tích toàn bộ khóa học và mọi chương trong dữ liệu. "
            "Chỉ kết luận theo bằng chứng; điểm tự động chỉ là tín hiệu định lượng, không tự biến thành phần trăm năng lực. "
            "Bài chưa chấm là thiếu dữ liệu, tuyệt đối không xem là sai. Không đánh giá yếu nếu không có bằng chứng. "
            "Không dùng một ORA để kết luận cả khóa. Tổng hợp nhận xét ORA thành kiến thức, không chép nguyên văn. "
            "Chỉ đề xuất kiến thức trong chương của khóa. Mỗi chương phải có đúng một mục; giữ chapter_id nguyên trạng. "
            "Nhận xét overview toàn khóa khoảng 50-100 từ, chỉ rõ điểm làm tốt, hạn chế có căn cứ, khả năng vận dụng nếu có bằng chứng và hướng cải thiện. "
            "Viết tiếng Việt cụ thể, ngắn gọn. revision phải đúng 2.", evidence, Competency)
    if response.revision != REVISION or {c.chapter_id for c in response.chapters} != {
            c["chapter_id"] for c in evidence["chapters"]}:
        raise ValueError("course assessment does not cover the full curriculum")
    if getattr(provider, "name", None) == "qwen":
        # Qualitative findings have already been verified
        # against source evidence. Do not discard them
        # merely because several chapters contain findings.
        if (len(response.priorities) > 8
                or len(response.limits) > 8
                or any(len(c.evidence) > 6 for c in response.chapters)):
            raise ValueError("course assessment exceeded output bounds")
    else:
        if (len(response.strengths) > 5 or len(response.limitations) > 5
                or len(response.priorities) > 8 or len(response.limits) > 8
                or any(len(c.strengths) > 5 or len(c.limitations) > 5
                or len(c.focus) > 5 or len(c.evidence) > 6
                for c in response.chapters)):
            raise ValueError("course assessment exceeded output bounds")
    valid_ids = {c["chapter_id"] for c in evidence["chapters"]}
    if any(p.chapter_id not in valid_ids for p in response.priorities):
        raise ValueError("priority points outside course")
    earned_total = sum(c["earned"] for c in evidence["chapters"])
    possible_total = sum(c["possible"] for c in evidence["chapters"])
    competency = response.model_dump()
    if getattr(provider, "name", None) != "qwen":
        ai_metadata = {"provider": "gemini", "model": provider.model}
    competency["ai_metadata"] = ai_metadata
    competency["chapter_scores"] = [{
        "chapter_id": c["chapter_id"], "chapter_name": c["name"],
        "score": round(c["earned"] / c["possible"] * 10, 1) if c["possible"] > 0 else None,
        "graded": c["graded"], "total": c["items"],
    } for c in evidence["chapters"]]
    competency["metrics"] = {
        "average_score": round(earned_total / possible_total * 10, 1) if possible_total else None,
        "chapters_with_data": sum(c["graded"] > 0 for c in evidence["chapters"]),
        "chapter_count": len(evidence["chapters"]),
        "chapters_to_prioritize": len({p.chapter_id for p in response.priorities}),
        "graded_count": sum(c["graded"] for c in evidence["chapters"]),
    }
    return competency


def advise_course(competency, course_name, provider):
    chapters = competency.get("chapters", [])
    chapter_names = {row["chapter_id"]: row.get("chapter_name", row["chapter_id"])
                     for row in competency.get("chapter_scores", [])}
    refs = {row["chapter_id"]: f"C{index}" for index, row in enumerate(chapters, 1)}
    aliases = {key: chapter_id for chapter_id, ref in refs.items()
               for key in (ref, ref.casefold())}
    aliases.update({chapter_names.get(chapter_id, "").strip().casefold(): chapter_id
                    for chapter_id in refs if chapter_names.get(chapter_id)})

    # Give Gemini short chapter references. Open edX usage IDs are long and easy
    # for a model to mistype; the backend maps the references back to trusted IDs.
    prompt_competency = json.loads(json.dumps(competency, ensure_ascii=False))
    for field in ("chapters", "chapter_scores", "priorities"):
        for row in prompt_competency.get(field, []):
            if row.get("chapter_id") in refs:
                row["chapter_id"] = refs[row["chapter_id"]]
    catalog = [{"chapter_ref": refs[row["chapter_id"]],
                "chapter_name": chapter_names.get(row["chapter_id"], ""),
                "strengths": row.get("strengths", []),
                "limitations": row.get("limitations", []),
                "focus": row.get("focus", [])} for row in chapters]
    response = _gemini_json(provider,
        "Bạn là cố vấn học tập cá nhân hóa. Dựa duy nhất trên hồ sơ năng lực và cấu trúc khóa học đầu vào, "
        "hãy tạo tư vấn cụ thể và lộ trình 3-5 giai đoạn theo thứ tự ưu tiên. Mỗi giai đoạn phải gắn chương, "
        "chapter_id phải là chapter_ref ngắn như C1 trong danh mục, không tự tạo mã chương. "
        "Chủ đề mỗi giai đoạn phải dùng nguyên tên của một ưu tiên; hoạt động, mục tiêu và tiêu chí phải gắn trực tiếp với ưu tiên đó. "
        "Chỉ dùng topic/limitation đã nêu; mục tiêu và tiêu chí kiểm tra đo được. Không yêu cầu viết lại bài ORA cũ. "
        "Thời lượng là dự kiến có thể điều chỉnh. Không khẳng định đã tiến bộ. Không có văn bản kỹ thuật. "
        "Không bỏ sót ưu tiên. revision phải là 2.",
        {"course_name": course_name, "chapter_catalog": catalog, "competency": prompt_competency}, Advice)
    if response.revision != REVISION:
        raise ValueError("unsupported advice revision")
    if not response.roadmap or len(response.roadmap) > 20 or any(
            not phase.activities or len(phase.activities) > 6 for phase in response.roadmap):
        raise ValueError("advice roadmap exceeded output bounds")
    valid_ids = {c["chapter_id"] for c in competency.get("chapters", [])}
    for phase in response.roadmap:
        resolved = aliases.get(phase.chapter_id) or aliases.get(phase.chapter_id.strip().casefold())
        if resolved is None and phase.chapter_id in valid_ids:
            resolved = phase.chapter_id
        if resolved is None:
            raise ValueError("roadmap references unknown chapter")
        phase.chapter_id = resolved
    if any(phase.chapter_id not in valid_ids for phase in response.roadmap):
        raise ValueError("roadmap references unknown chapter")
    priorities = competency.get("priorities", [])

    def terms(value):
        folded = unicodedata.normalize("NFD", value.casefold())
        folded = "".join(char for char in folded if unicodedata.category(char) != "Mn")
        return {token for token in re.findall(r"[a-z0-9+#]+", folded)
                if token not in {"va", "cua", "trong", "cho", "voi", "tu", "kien", "thuc", "chuong"}}

    def matches(phase, priority):
        if phase.chapter_id != priority["chapter_id"]:
            return False
        priority_terms = terms(priority["topic"])
        phase_terms = terms(" ".join([phase.topic, phase.title, *phase.activities]))
        return bool(priority_terms) and len(priority_terms & phase_terms) / len(priority_terms) >= 0.5

    if priorities and any(not any(matches(phase, priority) for priority in priorities)
                          for phase in response.roadmap):
        raise ValueError("roadmap introduces unsupported topics")
    if any(not any(matches(phase, priority) for phase in response.roadmap) for priority in priorities):
        raise ValueError("roadmap omitted a priority topic")
    advice = response.model_dump()
    for phase in advice["roadmap"]:
        phase["id"] = secrets.token_hex(12)
    return advice


def advise_course_with_qwen(competency, course_name, qwen_provider):
    """Generate complete personalized advice using Qwen without Gemini fallback."""
    chapters = competency.get("chapters", [])
    chapter_names = {row["chapter_id"]: row.get("chapter_name", row["chapter_id"])
                     for row in competency.get("chapter_scores", [])}
    refs = {row["chapter_id"]: f"C{index}" for index, row in enumerate(chapters, 1)}
    aliases = {key: chapter_id for chapter_id, ref in refs.items()
               for key in (ref, ref.casefold())}
    aliases.update({chapter_names.get(chapter_id, "").strip().casefold(): chapter_id
                    for chapter_id in refs if chapter_names.get(chapter_id)})
    prompt_competency = json.loads(json.dumps(competency, ensure_ascii=False))
    for field in ("chapters", "chapter_scores", "priorities"):
        for row in prompt_competency.get(field, []):
            if row.get("chapter_id") in refs:
                row["chapter_id"] = refs[row["chapter_id"]]
    catalog = [{"chapter_ref": refs[row["chapter_id"]],
                "chapter_name": chapter_names.get(row["chapter_id"], "")}
               for row in chapters]

    qwen_generation, content = _qwen_json(qwen_provider, "course_advice_content", {
        "course_name": course_name, "chapter_catalog": catalog,
        "competency": prompt_competency,
    }, Advice)
    advice_strings = [content.direction, *content.methods.model_dump().values()]
    if any(not _has_vietnamese_diacritic(value) for value in advice_strings):
        from ai_engine.assessment_provider import ProviderError
        raise ProviderError(502, "Qwen trả nội dung tư vấn không phải tiếng Việt.", kind="qwen_language_validation")
    if content.revision != REVISION:
        from ai_engine.assessment_provider import ProviderError
        raise ProviderError(502, "Qwen trả phiên bản tư vấn không được hỗ trợ.", kind="qwen_invalid_revision")
    priorities = competency.get("priorities", [])
    priority_topics = [item.get("topic", "").strip() for item in priorities if item.get("topic", "").strip()]
    if priority_topics and not any(topic.casefold() in content.direction.casefold() for topic in priority_topics):
        from ai_engine.assessment_provider import ProviderError
        raise ProviderError(502, "Qwen chưa gắn tư vấn với ưu tiên có bằng chứng trong đánh giá.",
                            kind="qwen_advice_not_grounded")

    roadmap_result = content
    if roadmap_result.revision != REVISION or not roadmap_result.roadmap or len(roadmap_result.roadmap) > 20 or any(
            not phase.activities or len(phase.activities) > 6 for phase in roadmap_result.roadmap):
        raise ValueError("Qwen roadmap output exceeded bounds")
    valid_ids = {chapter["chapter_id"] for chapter in chapters}
    for phase in roadmap_result.roadmap:
        resolved = aliases.get(phase.chapter_id) or aliases.get(phase.chapter_id.strip().casefold())
        if resolved is None and phase.chapter_id in valid_ids:
            resolved = phase.chapter_id
        if resolved is None:
            raise ValueError("Qwen roadmap references unknown chapter")
        phase.chapter_id = resolved
    if any(phase.chapter_id not in valid_ids for phase in roadmap_result.roadmap):
        raise ValueError("Qwen roadmap references unknown chapter")

    priorities = competency.get("priorities", [])

    def terms(value):
        folded = unicodedata.normalize("NFD", value.casefold())
        folded = "".join(char for char in folded if unicodedata.category(char) != "Mn")
        return {token for token in re.findall(r"[a-z0-9+#]+", folded)
                if token not in {"va", "cua", "trong", "cho", "voi", "tu", "kien", "thuc", "chuong"}}

    def matches(phase, priority):
        if phase.chapter_id != priority["chapter_id"]:
            return False
        priority_terms = terms(priority["topic"])
        phase_terms = terms(" ".join([phase.topic, phase.title, *phase.activities]))
        return bool(priority_terms) and len(priority_terms & phase_terms) / len(priority_terms) >= 0.5

    if priorities and any(not any(matches(phase, priority) for priority in priorities)
                          for phase in roadmap_result.roadmap):
        raise ValueError("Qwen roadmap introduces unsupported topics")
    if any(not any(matches(phase, priority) for phase in roadmap_result.roadmap) for priority in priorities):
        raise ValueError("Qwen roadmap omitted a priority topic")

    roadmap = [phase.model_dump() for phase in roadmap_result.roadmap]
    for phase in roadmap:
        phase["id"] = secrets.token_hex(12)
    return {
        "revision": REVISION,
        "direction": content.direction,
        "methods": content.methods.model_dump(),
        "roadmap": roadmap,
        "ai_metadata": {
            "provider": "qwen",
            "components": {
                "direction": {"provider": "qwen", "model": qwen_generation.model,
                              "checkpoint": qwen_generation.checkpoint, "request_id": qwen_generation.request_id,
                              "elapsed_ms": qwen_generation.elapsed_ms},
                "methods": {"provider": "qwen", "model": qwen_generation.model,
                            "checkpoint": qwen_generation.checkpoint, "request_id": qwen_generation.request_id,
                            "elapsed_ms": qwen_generation.elapsed_ms},
                "roadmap": {"provider": "qwen", "model": qwen_generation.model, "checkpoint": qwen_generation.checkpoint, "request_id": qwen_generation.request_id, "elapsed_ms": qwen_generation.elapsed_ms},
            },
        },
    }
