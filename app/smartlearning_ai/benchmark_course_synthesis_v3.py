import json
import time
import httpx
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True
    )


class Finding(Strict):
    summary: str = Field(min_length=1)
    evidence_refs: list[str] = Field(min_length=1)


class ChapterResult(Strict):
    chapter_ref: str
    summary: str
    evidence_refs: list[str] = Field(min_length=1)


class CourseResult(Strict):
    overview: str
    overview_refs: list[str] = Field(min_length=1)
    strengths: list[Finding]
    limitations: list[Finding]
    priorities: list[Finding]
    chapters: list[ChapterResult]


names = [
    "Mô hình mạng",
    "Tầng liên kết dữ liệu",
    "Địa chỉ và định tuyến IP",
    "Tầng vận chuyển",
    "Giao thức ứng dụng",
    "Thiết kế và vận hành mạng",
    "An toàn truyền thông",
]

scores = [8.5, 9.0, 7.0, 10.0, 8.0, 9.5, 10.0]

chapters = []
evidence = {}

for i, (name, score) in enumerate(
    zip(names, scores), 1
):
    cid = f"C{i:02d}"
    eid = f"E{i:03d}"

    chapters.append({
        "chapter_ref": cid,
        "name": name,
        "evidence_refs": [eid]
    })

    evidence[eid] = {
        "chapter_ref": cid,
        "type": "graded_result",
        "score_out_of_10": score,
        "graded_items": 8,
        "total_items": 10
    }

ora = [
    ("C01", "strength",
     "Trình bày đúng chức năng các tầng OSI."),

    ("C01", "limitation",
     "Chưa giải thích được tình huống vận dụng OSI."),

    ("C03", "limitation",
     "Còn nhầm lẫn khi xác định subnet mask."),

    ("C03", "limitation",
     "Chưa giải thích đầy đủ cách lựa chọn tuyến IP."),

    ("C04", "strength",
     "Phân biệt đúng TCP và UDP."),

    ("C05", "limitation",
     "Chưa giải thích rõ quá trình phân giải DNS."),

    ("C06", "strength",
     "Đề xuất được cấu trúc mạng phù hợp."),

    ("C07", "strength",
     "Nhận diện được các nguy cơ an toàn mạng.")
]

for i, (cid, kind, text) in enumerate(ora, 8):
    eid = f"E{i:03d}"

    evidence[eid] = {
        "chapter_ref": cid,
        "type": "ora_" + kind,
        "text": text
    }

    for chapter in chapters:
        if chapter["chapter_ref"] == cid:
            chapter["evidence_refs"].append(eid)

payload = {
    "course_name": "Mạng máy tính",
    "chapters": chapters,
    "evidence": evidence
}


from copy import deepcopy


class GlobalAssessment(Strict):
    overview: str = Field(min_length=1)
    overview_refs: list[str] = Field(min_length=1)
    strengths: list[Finding] = Field(min_length=1)
    limitations: list[Finding] = Field(min_length=1)
    priorities: list[Finding] = Field(min_length=1)


score_refs = [
    ref for ref, item in evidence.items()
    if item["type"] == "graded_result"
]

positive_refs = [
    ref for ref, item in evidence.items()
    if item["type"] == "ora_strength"
]

negative_refs = [
    ref for ref, item in evidence.items()
    if item["type"] == "ora_limitation"
]

high_score_refs = [
    ref for ref in score_refs
    if evidence[ref]["score_out_of_10"] >= 8
]

strength_refs = high_score_refs + positive_refs

schema = GlobalAssessment.model_json_schema()

for field, allowed_refs in (
    ("strengths", strength_refs),
    ("limitations", negative_refs),
    ("priorities", negative_refs),
):
    finding = deepcopy(schema["$defs"]["Finding"])

    finding["properties"]["evidence_refs"]["items"] = {
        "type": "string",
        "enum": allowed_refs
    }

    schema["properties"][field]["items"] = finding

schema["properties"]["overview_refs"]["items"] = {
    "type": "string",
    "enum": list(evidence)
}

payload = {
    "course_name": "Mạng máy tính",
    "all_chapters": chapters,
    "quantitative_evidence": {
        ref: evidence[ref] for ref in score_refs
    },
    "positive_ora_evidence": {
        ref: evidence[ref] for ref in positive_refs
    },
    "negative_ora_evidence": {
        ref: evidence[ref] for ref in negative_refs
    },
    "allowed_strength_refs": strength_refs,
    "allowed_limitation_refs": negative_refs,
    "allowed_priority_refs": negative_refs
}

system = """
You are SmartLearning's course-wide
competency assessment specialist.

Write all assessment text in Vietnamese.

Assess the entire course, not an
individual question or assignment.

Use quantitative results from every
chapter and qualitative ORA evidence.

The strengths section must synthesize
observed positive learning outcomes.

The limitations section must synthesize
observed weaknesses in knowledge.

Never classify positive evidence as
a limitation.

Priorities must identify knowledge
that needs improvement, supported
by negative ORA evidence.

Do not simply copy individual
assignment feedback.

Group related observations into
meaningful course-level findings.

In the overview, describe differences
between observed chapter results.

Cover all positive ORA evidence in
strengths and all negative ORA evidence
in limitations and priorities.

High scores only indicate good
performance on graded activities.

Do not infer practical mastery solely
from numeric scores.

Do not treat ungraded work as incorrect.

Every finding must cite valid evidence.
Return only JSON matching the schema.
"""


system += """

MANDATORY EVIDENCE COVERAGE:

Before completing the assessment,
check each evidence reference below.

Positive ORA evidence:
""" + ", ".join(positive_refs) + """

All these positive references must
appear in strengths.

Negative ORA evidence:
""" + ", ".join(negative_refs) + """

All these negative references must
appear in limitations and priorities.

Combine related evidence into
course-level competency findings.

Do not omit evidence from the last
chapter or any other chapter.

Do not turn positive evidence into
a weakness.

Do not merely list reference IDs:
the Vietnamese summary must explain
the actual knowledge or competency
supported by those references.

Preserve the distinction between
numeric performance and demonstrated
knowledge or practical ability.
"""

started = time.perf_counter()

with httpx.Client(
    timeout=600,
    trust_env=False
) as client:

    response = client.post(
        "http://127.0.0.1:11434/api/chat",
        json={
            "model": "smartlearning-qwen:v2.1",
            "stream": False,
            "format": schema,
            "keep_alive": "60m",
            "options": {
                "temperature": 0,
                "num_ctx": 8192,
                "num_predict": 8192,
                "num_gpu": 0,
                "num_thread": 12
            },
            "messages": [
                {
                    "role": "system",
                    "content": system
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        payload,
                        ensure_ascii=False,
                        separators=(",", ":")
                    )
                }
            ]
        }
    )

response.raise_for_status()
body = response.json()

print("\n===== BENCHMARK V3 =====")
print("TIME:", round(time.perf_counter()-started, 2))
print("INPUT TOKENS:", body.get("prompt_eval_count"))
print("OUTPUT TOKENS:", body.get("eval_count"))
print("DONE REASON:", body.get("done_reason"))

raw = body["message"]["content"]

print("\n===== RAW OUTPUT =====")
print(raw, flush=True)

assert body.get("done") is True
assert body.get("done_reason") != "length"
assert body.get("model") == "smartlearning-qwen:v2.1"

result = GlobalAssessment.model_validate_json(raw)

errors = []

for field, allowed, required in (
    ("strengths", strength_refs, positive_refs),
    ("limitations", negative_refs, negative_refs),
    ("priorities", negative_refs, negative_refs),
):
    covered = set()

    for finding in getattr(result, field):
        refs = set(finding.evidence_refs)
        covered.update(refs)

        invalid = refs - set(allowed)

        if invalid:
            errors.append(
                f"{field}: invalid refs {sorted(invalid)}"
            )

    missing = set(required) - covered

    if missing:
        errors.append(
            f"{field}: missing evidence {sorted(missing)}"
        )

    print(
        field.upper(),
        "REQUIRED COVERAGE:",
        len(set(required) & covered),
        "/",
        len(required)
    )

overview_refs = set(result.overview_refs)

if overview_refs - set(evidence):
    errors.append("overview: unknown evidence")

overview_chapters = {
    evidence[ref]["chapter_ref"]
    for ref in overview_refs
    if ref in evidence
}

expected_chapters = {
    c["chapter_ref"] for c in chapters
}

if overview_chapters != expected_chapters:
    errors.append(
        "overview: missing chapters "
        + str(sorted(expected_chapters - overview_chapters))
    )

print("\n===== VALIDATION =====")

if errors:
    for error in errors:
        print("FAIL:", error)
else:
    print("STRUCTURAL VALIDATION: PASS")
    print("EVIDENCE TYPE VALIDATION: PASS")
    print("REQUIRED EVIDENCE COVERAGE: PASS")
    print("OVERVIEW CHAPTER COVERAGE: PASS")

from pathlib import Path

Path("benchmark_synthesis_v3_result.json").write_text(
    result.model_dump_json(indent=2),
    encoding="utf-8"
)

print("SEMANTIC QUALITY: MANUAL REVIEW REQUIRED")

if errors:
    raise SystemExit(1)

