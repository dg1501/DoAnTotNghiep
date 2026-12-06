"""Narrow guard for answers containing only declarations of work."""
import re
import unicodedata


_SUBJECT = r"(?:em|tôi|mình|sinh viên)"
_DECLARATION = re.compile(
    rf"{_SUBJECT}\s+(?:đã\s+)?(?:"
    r"xác định (?:các )?khái niệm chính(?: và điều kiện áp dụng)?"
    r"|nêu ví dụ(?:, xác định dữ kiện và các bước xử lý)?"
    r"|(?:đưa|cho)(?: ra)? ví dụ"
    r"|phân tích(?: cách vận dụng và so sánh các tình huống)?"
    r"|trình bày(?: một lỗi thường gặp và cách kiểm tra)?"
    r"|so sánh(?: các tình huống)?"
    r"|giải thích(?: yêu cầu của đề bài)?"
    r")",
    re.IGNORECASE,
)
_LABEL = re.compile(r"^\s*(?:(?:[-*•]\s+)?(?:câu\s*\d+\s*[:.)-]|\d+[.)])\s*|[-*•]\s+)", re.IGNORECASE)


def declaration_only(text):
    """Match only complete placeholder sentences. Leave other answers to rubric review."""
    lines = (_LABEL.sub("", line) for line in unicodedata.normalize("NFC", text).splitlines())
    sentences = [" ".join(part.split()) for line in lines for part in re.split(r"[.!?;]+", line)]
    sentences = [part for part in sentences if part]
    return bool(sentences) and all(_DECLARATION.fullmatch(part) for part in sentences)


def declaration_feedback(question_id, answer):
    quote = next((line.strip() for line in answer.splitlines()
                  if line.strip() and len(line.strip()) <= 500), "")
    return {
        "danh_gia": [{
            "question_id": question_id, "status": "not_met", "strength": "",
            "errors": [], "missing": [
                "Bài nộp nêu các thao tác đã làm nhưng chưa trình bày kiến thức, lập luận hoặc ví dụ cụ thể để đối chiếu với đề."
            ], "missing_quotes": [quote],
        }],
        "lo_trinh": [{"question_id": question_id, "steps": [{
            "activity": "Chọn một yêu cầu kiến thức nền tảng trong đề, giải thích bằng lời của bạn và tự làm một ví dụ minh họa.",
            "reason": "Bài nộp chưa thể hiện kiến thức chuyên môn cần thiết để chuyển sang bài tập nâng cao.",
            "completion_check": "Đối chiếu ví dụ với yêu cầu đã chọn: ghi dữ kiện, bước giải và kết quả; chỉ ra ví dụ minh họa khái niệm nào.",
            "finding_refs": ["missing:1"],
        }]}],
    }
