"""Provider selection and transport for student ORA assessment."""
import os
import re
from dataclasses import dataclass, field
from typing import Protocol

import httpx


class ProviderError(Exception):
    def __init__(self, status, detail, upstream_status=None, kind="configuration"):
        super().__init__(detail)
        self.status = status
        self.detail = detail
        self.upstream_status = upstream_status
        self.kind = kind


class AssessmentProvider(Protocol):
    name: str
    model: str

    def evaluate(self, course_id: str, question: dict) -> dict: ...


@dataclass(frozen=True)
class GeminiProvider:
    model: str
    key: str = field(repr=False)
    name = "gemini"

    def evaluate(self, course_id, question):
        from ai_engine import gemini_ora

        if not self.key:
            raise ProviderError(503, "Chưa cấu hình GEMINI_API_KEY trên backend.")
        return gemini_ora.evaluate(question, self.model, self.key)


@dataclass(frozen=True)
class LocalQwenProvider:
    url: str
    model = "local_v3"
    name = "local_v3"

    def evaluate(self, course_id, question):
        qid, title = question["block_id"], question["question_title"]
        payload = {
            "course_id": course_id, "scope": "assignment",
            "ora": [{"question_id": qid, "title": title, "answer": question["ora_answer"],
                     "prompts": question["ora_prompts"], "rubric": question.get("ora_rubric", []),
                     "submission_status": "submitted"}],
            "curriculum_context": {qid: {"current": {
                "topic_id": qid, "label": title, "course_id": course_id,
            }}},
            "learned_topics": [],
        }
        try:
            with httpx.Client(timeout=httpx.Timeout(900.0, connect=5.0), trust_env=False) as client:
                reply = client.post(self.url + "/evaluate", json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(504, "Dịch vụ Local Qwen phản hồi quá thời gian chờ.",
                                kind=type(exc).__name__) from None
        except httpx.RequestError as exc:
            raise ProviderError(503, "Không kết nối được dịch vụ Local Qwen.",
                                kind=type(exc).__name__) from None
        if reply.status_code != 200:
            raise ProviderError(502, f"Dịch vụ Local Qwen trả HTTP {reply.status_code}.",
                                reply.status_code, "HTTPStatusError")
        return reply.json()


def configured_provider() -> AssessmentProvider:
    selection = os.environ.get("SMARTLEARNING_AI_PROVIDER", "local_qwen").strip().lower()
    if selection == "local_qwen":
        url = os.environ.get("SMARTLEARNING_LOCAL_AI_URL", "http://127.0.0.1:8010").strip()
        return LocalQwenProvider(url.rstrip("/"))
    if selection == "gemini":
        model = os.environ.get("GEMINI_MODEL", "").strip().removeprefix("models/")
        if not re.fullmatch(r"gemini-[a-zA-Z0-9._-]+", model):
            raise ProviderError(503, "Cần cấu hình GEMINI_MODEL hợp lệ trên backend.")
        return GeminiProvider(model, os.environ.get("GEMINI_API_KEY", "").strip())
    raise ProviderError(503, "SMARTLEARNING_AI_PROVIDER phải là gemini hoặc local_qwen.")
