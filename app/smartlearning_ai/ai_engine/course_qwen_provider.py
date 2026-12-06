"""Ollama-native client for course-level Qwen assessment and advice."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

from ai_engine.assessment_provider import ProviderError


_guard = threading.Lock()
_semaphore: threading.BoundedSemaphore | None = None
_semaphore_limit = 0
_failures = 0
_open_until = 0.0
_FAILURE_LIMIT = 3
_RESET_SECONDS = 60.0
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class CourseGeneration:
    result: dict[str, Any]
    model: str
    checkpoint: str | None = None
    request_id: str | None = None
    elapsed_ms: int | None = None
    done_reason: str | None = None
    prompt_eval_count: int | None = None
    eval_count: int | None = None


class CourseQwenProvider:
    name = "qwen"

    def __init__(self, base_url: str, model: str, connect_timeout: float = 3,
                 read_timeout: float = 180, max_concurrency: int = 1):
        parsed = urlparse(base_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ProviderError(503, "Địa chỉ Ollama Qwen chưa được cấu hình hợp lệ.", kind="configuration")
        if not model or len(model) > 120:
            raise ProviderError(503, "Tên model Qwen chưa được cấu hình.", kind="configuration")
        if not 1 <= max_concurrency <= 8:
            raise ProviderError(503, "Giới hạn xử lý Qwen phải nằm trong khoảng 1–8.", kind="configuration")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        self.max_concurrency = max_concurrency

    @classmethod
    def from_environment(cls):
        if os.environ.get("COURSE_QWEN_ENABLED", "false").strip().lower() != "true":
            raise ProviderError(503, "Qwen chưa được bật ở cấu hình triển khai.", kind="disabled")
        base_url = os.environ.get("COURSE_QWEN_BASE_URL", "").strip()
        model = os.environ.get("COURSE_QWEN_MODEL", "").strip()
        try:
            connect = float(os.environ.get("COURSE_QWEN_CONNECT_TIMEOUT", "3"))
            read = float(os.environ.get("COURSE_QWEN_READ_TIMEOUT", "180"))
            concurrency = int(os.environ.get("COURSE_QWEN_MAX_CONCURRENCY", "1"))
        except ValueError:
            raise ProviderError(503, "Cấu hình timeout hoặc giới hạn Qwen không hợp lệ.", kind="configuration") from None
        if connect <= 0 or read <= 0:
            raise ProviderError(503, "Timeout Qwen phải lớn hơn 0.", kind="configuration")
        return cls(base_url, model, connect, read, concurrency)

    def _slot(self):
        global _semaphore, _semaphore_limit
        with _guard:
            if _semaphore is None or _semaphore_limit != self.max_concurrency:
                _semaphore = threading.BoundedSemaphore(self.max_concurrency)
                _semaphore_limit = self.max_concurrency
            return _semaphore

    def health(self):
        try:
            with httpx.Client(timeout=httpx.Timeout(3.0, connect=1.0), trust_env=False) as client:
                response = client.get(self.base_url + "/api/tags")
            if response.status_code != 200:
                return False
            body = response.json()
            models = body.get("models", []) if isinstance(body, dict) else []
            return any(isinstance(item, dict) and item.get("name") == self.model for item in models)
        except (httpx.RequestError, ValueError, TypeError):
            return False

    def generate(self, task: str, payload: dict[str, Any], response_schema: dict[str, Any],
                 request_id: str | None = None) -> CourseGeneration:
        global _failures, _open_until
        if task not in {"course_competency", "course_advice_content"}:
            raise ProviderError(400, "Tác vụ Qwen không được hỗ trợ.", kind="invalid_task")
        if not isinstance(payload, dict) or not isinstance(response_schema, dict) or response_schema.get("type") != "object":
            raise ProviderError(500, "Dữ liệu hoặc schema đầu ra Qwen không hợp lệ.", kind="invalid_schema")
        with _guard:
            if time.monotonic() < _open_until:
                raise ProviderError(503, "Dịch vụ Qwen đang tạm nghỉ sau nhiều lỗi liên tiếp. Vui lòng thử lại sau.",
                                    kind="circuit_open")
        slot = self._slot()
        if not slot.acquire(blocking=False):
            raise ProviderError(429, "Dịch vụ Qwen đang bận. Vui lòng thử lại sau.", kind="capacity")
        request_id = request_id or "untracked"
        started = time.monotonic()
        try:
            with httpx.Client(timeout=self.timeout, trust_env=False) as client:
                response = client.post(self.base_url + "/api/chat", json={
                    "model": self.model,
                    "stream": False,
                    "format": response_schema,
                    "keep_alive": os.environ.get("COURSE_QWEN_KEEP_ALIVE", "30m"),
                    "options": {"temperature": 0, "num_predict": int(os.environ.get("COURSE_QWEN_NUM_PREDICT", "8192")), "num_gpu": int(os.environ.get("COURSE_QWEN_NUM_GPU", "0")), "num_thread": int(os.environ.get("COURSE_QWEN_NUM_THREAD", "8"))},
                    "messages": [
                        {"role": "system", "content": self._system_prompt(task)},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":")) +
                         "\n\nOUTPUT RULE: Every human-readable JSON string must be Vietnamese. Never use English."},
                    ],
                })
            elapsed_ms = round((time.monotonic() - started) * 1000)
            if response.status_code != 200:
                status = response.status_code
                body_text = response.text[:2000].casefold()
                upstream_category = (
                    "context_length" if any(term in body_text for term in
                        ("context length", "maximum context", "too many tokens", "num_ctx"))
                    else "other_upstream_http_error"
                )
                LOG.warning("Ollama request rejected request_id=%s task=%s model=%s status=%s "
                            "elapsed_ms=%s category=%s",
                            request_id, task, self.model, status, elapsed_ms, upstream_category)
                raise ProviderError(503 if status in {429, 503} else 502,
                                    f"Ollama trả HTTP {status}.", status, "upstream_http")
            try:
                body = response.json()
            except ValueError:
                raise ProviderError(502, "Ollama trả response không phải JSON.", kind="invalid_json") from None
            if not isinstance(body, dict):
                raise ProviderError(502, "Ollama tra response khong hop le.", kind="invalid_response")
            message = body.get("message") if isinstance(body, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            done_reason = body.get("done_reason") if isinstance(body, dict) and isinstance(body.get("done_reason"), str) else None
            prompt_eval_count = body.get("prompt_eval_count") if isinstance(body, dict) and type(body.get("prompt_eval_count")) is int else None
            eval_count = body.get("eval_count") if isinstance(body, dict) and type(body.get("eval_count")) is int else None
            LOG.info(
                "Qwen response received request_id=%s task=%s model=%s elapsed_ms=%s done=%s "
                "done_reason=%s prompt_eval_count=%s eval_count=%s output_chars=%s",
                request_id, task, self.model, elapsed_ms, body.get("done") if isinstance(body, dict) else None,
                done_reason, prompt_eval_count, eval_count, len(content) if isinstance(content, str) else None,
            )
            LOG.warning("QWEN_BENCHMARK task=%s model=%s elapsed_ms=%s input_tokens=%s output_tokens=%s load_ms=%.1f prompt_ms=%.1f generation_ms=%.1f tokens_per_sec=%.2f", task, self.model, elapsed_ms, prompt_eval_count, eval_count, (body.get("load_duration") or 0)/1e6, (body.get("prompt_eval_duration") or 0)/1e6, (body.get("eval_duration") or 0)/1e6, (eval_count or 0)*1e9/max(body.get("eval_duration") or 0,1))
            LOG.warning(
                "QWEN_TIMING_DETAIL task=%s total_ms=%.1f "
                "http_elapsed_ms=%s done_reason=%s",
                task,
                (body.get("total_duration") or 0) / 1e6,
                elapsed_ms,
                done_reason,
            )
            if not isinstance(content, str) or not content.strip():
                raise ProviderError(502, "Ollama không trả nội dung Qwen.", kind="invalid_response")
            try:
                result = json.loads(content)
            except ValueError:
                raise ProviderError(502, "Qwen trả JSON không hợp lệ.", kind="invalid_json") from None
            if not isinstance(result, dict):
                raise ProviderError(502, "Qwen không trả đối tượng JSON.", kind="invalid_response")
            actual_model = body.get("model")
            if actual_model != self.model:
                raise ProviderError(502, "Ollama trả model không khớp cấu hình.", kind="model_mismatch")
            if body.get("done") is not True:
                raise ProviderError(502, "Ollama chưa hoàn tất sinh kết quả.", kind="incomplete_generation")
            with _guard:
                _failures = 0
                _open_until = 0.0
            return CourseGeneration(result, actual_model, request_id=request_id, elapsed_ms=elapsed_ms,
                                    done_reason=done_reason, prompt_eval_count=prompt_eval_count,
                                    eval_count=eval_count)
        except ProviderError as exc:
            LOG.warning("Qwen inference failed request_id=%s task=%s model=%s elapsed_ms=%s kind=%s upstream_status=%s",
                        request_id, task, self.model, round((time.monotonic() - started) * 1000),
                        exc.kind, exc.upstream_status)
            if exc.kind not in {"capacity", "circuit_open"}:
                self._record_failure()
            raise
        except httpx.TimeoutException as exc:
            LOG.warning("Qwen inference failed request_id=%s task=%s model=%s elapsed_ms=%s kind=%s",
                        request_id, task, self.model, round((time.monotonic() - started) * 1000),
                        type(exc).__name__)
            self._record_failure()
            raise ProviderError(504, "Qwen phản hồi quá thời gian chờ.", kind=type(exc).__name__) from None
        except httpx.RequestError as exc:
            LOG.warning("Qwen inference failed request_id=%s task=%s model=%s elapsed_ms=%s kind=%s",
                        request_id, task, self.model, round((time.monotonic() - started) * 1000),
                        type(exc).__name__)
            self._record_failure()
            raise ProviderError(503, "Không kết nối được Ollama Qwen.", kind=type(exc).__name__) from None
        finally:
            slot.release()

    @staticmethod
    def _record_failure():
        global _failures, _open_until
        with _guard:
            _failures += 1
            if _failures >= _FAILURE_LIMIT:
                _open_until = time.monotonic() + _RESET_SECONDS

    @staticmethod
    def _system_prompt(task: str) -> str:
        common = (
            "You are the SmartLearning learning assistant. Every human-readable string in the JSON "
            "MUST be written in Vietnamese; never answer in English. Use only facts in the input JSON. "
            "Never invent topics, scores, counts, evidence, achievements, or course content. Return only "
            "one JSON object matching the supplied JSON schema, with no markdown. Preserve all chapter_id values exactly. "
        )
        if task == "course_competency":
            return common + (
                "Assess only from the provided graded counts and ORA feedback. Return exactly one chapter entry "
                "for every input chapter. If a chapter has zero graded items and no ORA feedback, it has insufficient "
                "evidence: strengths, limitations, focus, and evidence MUST be empty arrays; do not call it weak and "
                "do not treat missing scores as zero. Copy evidence_catalog entries exactly into evidence. Only copy "
                "strengths, limitations, and focus from the corresponding source ORA feedback. Each priority topic "
                "and reason must exactly copy one source ORA error or missing finding, with its source chapter_id. "
                "Global strengths and limitations must only copy chapter-level entries. revision MUST equal 2. "
                "Do not infer course content from a chapter name. "
                "Avoid duplicate statements within each list. "
                "Keep distinct supported findings. "
                "Use concise overview and conclusion text without repetition. "
                "Never omit any input chapter or invent evidence."
            )
        return common + (
            "Create personalized direction and methods using only the supplied competency findings. The system "
            "requires a roadmap of 3-5 phases. Each phase must use a valid chapter_ref and a supported priority topic, with concrete activities, duration, goal and measurable success_criteria. Cover all priorities. Do not add topics beyond priorities, focus, "
            "limitations, and strengths in the input. Include at least one priority topic verbatim in direction. "
            "Do not claim that the student has improved. revision MUST equal 2."
        )


def reset_circuit_breaker_for_tests():
    global _failures, _open_until, _semaphore, _semaphore_limit
    with _guard:
        _failures = 0
        _open_until = 0.0
        _semaphore = None
        _semaphore_limit = 0


def configured_course_provider(name: str):
    """Create a provider for course competency/advice only."""
    if name == "qwen":
        return CourseQwenProvider.from_environment()
    if name == "gemini":
        model = os.environ.get("GEMINI_MODEL", "").strip().removeprefix("models/")
        if not re.fullmatch(r"gemini-[a-zA-Z0-9._-]+", model):
            raise ProviderError(503, "Cần cấu hình GEMINI_MODEL hợp lệ trên backend.", kind="configuration")
        from ai_engine.assessment_provider import GeminiProvider
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise ProviderError(503, "Chưa cấu hình GEMINI_API_KEY trên backend.", kind="configuration")
        return GeminiProvider(model, key)
    raise ProviderError(400, "Provider chỉ được phép là gemini hoặc qwen.", kind="invalid_provider")
