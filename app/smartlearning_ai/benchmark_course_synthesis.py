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

system = """
Bạn là chuyên gia đánh giá năng lực
học tập đại học của SmartLearning.

Đánh giá năng lực của sinh viên trên
TOÀN BỘ khóa học và tất cả các chương.

Ưu điểm và hạn chế phải là nhận định
tổng hợp toàn khóa, không phải phân tích
một bài tự luận riêng lẻ.

Kết hợp kết quả đã chấm điểm và
bằng chứng định tính từ ORA.

Tổng hợp thành kiến thức và năng lực
chuyên môn. Không sao chép máy móc
từng lỗi của từng câu hỏi.

Điểm cao chỉ chứng minh kết quả tốt
trên những bài đã được chấm điểm.
Không tự suy ra năng lực thực hành.

Không coi bài chưa có điểm là bài sai.

Mỗi nhận định phải có mã evidence_refs
chính xác từ dữ liệu nguồn.

Không tự tạo điểm, kiến thức,
bằng chứng hoặc mã tham chiếu.

Bao phủ đầy đủ tất cả chương.

Kiến thức ưu tiên phải xuất phát từ
hạn chế có bằng chứng.

Viết tiếng Việt rõ ràng, súc tích,
không lặp lại cùng một nhận định.

Chỉ trả JSON theo schema được cung cấp.
"""


schema = CourseResult.model_json_schema()

schema["properties"]["chapters"]["minItems"] = len(chapters)
schema["properties"]["chapters"]["maxItems"] = len(chapters)

schema["$defs"]["ChapterResult"]["properties"]["chapter_ref"]["enum"] = [
    chapter["chapter_ref"] for chapter in chapters
]

system += (
    "\nDanh sach bat buoc: "
    + ", ".join(c["chapter_ref"] for c in chapters)
    + ". Phai tra dung "
    + str(len(chapters))
    + " chuong, moi chuong xuat hien dung mot lan. "
    + "Khong bo sot chuong co diem thap hoac thieu du lieu."
)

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

assert body.get("done") is True
assert body.get("done_reason") != "length"
assert body.get("model") == "smartlearning-qwen:v2.1"

result = CourseResult.model_validate_json(
    body["message"]["content"]
)


print("\n===== RAW BENCHMARK =====", flush=True)
print("TIME:", round(time.perf_counter()-started, 2))
print("INPUT TOKENS:", body.get("prompt_eval_count"))
print("OUTPUT TOKENS:", body.get("eval_count"))
print("DONE REASON:", body.get("done_reason"))

expected = {c["chapter_ref"] for c in chapters}
returned = [c.chapter_ref for c in result.chapters]

print("EXPECTED:", sorted(expected))
print("RETURNED:", returned)
print("MISSING:", sorted(expected - set(returned)))
print("UNKNOWN:", sorted(set(returned) - expected))

print("\n===== FULL MODEL OUTPUT =====")
print(result.model_dump_json(indent=2), flush=True)

with open("benchmark_synthesis_result.json", "w") as f:
    f.write(result.model_dump_json(indent=2))

known_refs = set(evidence)

def check_refs(refs):
    assert refs, "Missing evidence"
    assert set(refs) <= known_refs, "Unknown evidence"

check_refs(result.overview_refs)

expected_chapters = {
    c["chapter_ref"] for c in chapters
}

returned_chapters = [
    c.chapter_ref for c in result.chapters
]

assert len(returned_chapters) == len(
    set(returned_chapters)
), "Duplicate chapter"

assert set(returned_chapters) == expected_chapters, (
    "Missing chapters"
)

for chapter in result.chapters:
    check_refs(chapter.evidence_refs)

    for ref in chapter.evidence_refs:
        assert evidence[ref]["chapter_ref"] == (
            chapter.chapter_ref
        ), "Evidence belongs to another chapter"

for group in (
    result.strengths,
    result.limitations,
    result.priorities
):
    for finding in group:
        check_refs(finding.evidence_refs)

print("\n===== QWEN BENCHMARK =====")
print("TIME:", round(time.perf_counter()-started, 2))
print("INPUT TOKENS:", body.get("prompt_eval_count"))
print("OUTPUT TOKENS:", body.get("eval_count"))
print("DONE REASON:", body.get("done_reason"))

print("\n===== VALIDATION =====")
print("JSON SCHEMA: PASS")
print("EVIDENCE REFERENCES: PASS")
print("CHAPTER COVERAGE: PASS")

print("\n===== COURSE OVERVIEW =====")
print(result.overview)

for label, group in [
    ("UU DIEM TOAN KHOA", result.strengths),
    ("HAN CHE TOAN KHOA", result.limitations),
    ("KIEN THUC UU TIEN", result.priorities)
]:
    print("\n=====", label, "=====")

    for i, item in enumerate(group, 1):
        print(f"{i}. {item.summary}")
        print("   Evidence:", item.evidence_refs)

print("\n===== FULL RESULT =====")
print(result.model_dump_json(indent=2))

print("\nSemantic quality requires further review.")
