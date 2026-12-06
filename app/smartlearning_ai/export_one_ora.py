import json
import sys
from pathlib import Path

from student_v3_lms import load_student_data

if len(sys.argv) != 3:
    raise SystemExit("Cách dùng: python export_one_ora.py USERNAME COURSE_ID")

username, course_id = sys.argv[1:3]
data = load_student_data(username, course_id, include_ora=True)

candidates = [
    q for q in data["questions"]
    if q.get("question_type") == "openassessment"
    and (q.get("ora_answer") or "").strip()
    and q.get("ora_prompts")
]
if not candidates:
    raise SystemExit("Không tìm thấy bài ORA dạng văn bản đã nộp và có đề bài.")

q = min(candidates, key=lambda row: len(row["ora_answer"]))
qid = q["block_id"]
title = q["question_title"]

payload = {
    "course_id": course_id,
    "scope": "assignment",
    "ora": [{
        "question_id": qid,
        "title": title,
        "answer": q["ora_answer"],
        "prompts": q["ora_prompts"],
        "rubric": q.get("ora_rubric", []),
        "submission_status": "submitted",
    }],
    "curriculum_context": {
        qid: {"current": {
            "topic_id": qid,
            "label": title,
            "course_id": course_id,
        }},
    },
    "learned_topics": [],
}

Path("test_ora_real.json").write_text(
    json.dumps(payload, ensure_ascii=False, indent=2),
    encoding="utf-8",
)
print(f"Đã xuất test_ora_real.json | Bài: {title} | {len(q['ora_answer'])} ký tự")