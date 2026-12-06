import httpx
import pytest

from ai_engine.assessment_provider import ProviderError
from ai_engine import course_qwen_provider as qwen_module
from ai_engine.course_qwen_provider import CourseGeneration, CourseQwenProvider, configured_course_provider
import assessment_history
import course_learning


class FakeResponse:
    status_code = 200

    def __init__(self, body):
        self.body = body

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


class FakeClient:
    response = None
    calls = []

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, json):
        self.calls.append((url, json, self.kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def get(self, url):
        self.calls.append((url, None, self.kwargs))
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.fixture(autouse=True)
def reset_provider(monkeypatch):
    qwen_module.reset_circuit_breaker_for_tests()
    FakeClient.calls = []
    monkeypatch.setattr(qwen_module.httpx, "Client", FakeClient)
    yield
    qwen_module.reset_circuit_breaker_for_tests()


def test_gemini_is_default_and_qwen_is_server_configured(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test-model")
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-placeholder")
    assert configured_course_provider("gemini").name == "gemini"
    assert configured_course_provider("gemini").model == "gemini-test-model"
    monkeypatch.setenv("COURSE_QWEN_ENABLED", "false")
    with pytest.raises(ProviderError) as error:
        configured_course_provider("qwen")
    assert error.value.status == 503


def test_configured_qwen_uses_ollama_tunnel_and_exact_model(monkeypatch):
    monkeypatch.setenv("COURSE_QWEN_ENABLED", "true")
    monkeypatch.setenv("COURSE_QWEN_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("COURSE_QWEN_MODEL", "qwen2.5:1.5b")
    provider = configured_course_provider("qwen")
    assert provider.base_url == "http://127.0.0.1:11435"
    assert provider.model == "qwen2.5:1.5b"


def test_native_ollama_chat_schema_json_response_and_no_proxy():
    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = FakeResponse({"model": "qwen2.5:1.5b", "done": True,
                                        "message": {"content": '{"revision":2}'}})
    schema = {"type": "object", "properties": {"revision": {"type": "integer"}}}
    generated = provider.generate("course_competency", {"chapters": []}, schema)
    assert generated.result == {"revision": 2}
    assert generated.model == "qwen2.5:1.5b"
    url, request, options = FakeClient.calls[0]
    assert url == "http://127.0.0.1:11435/api/chat"
    assert request["model"] == "qwen2.5:1.5b"
    assert request["format"] == schema and request["stream"] is False
    assert options["trust_env"] is False


def test_qwen_inference_logs_safe_metadata_with_correlation_id(caplog):
    import logging

    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = FakeResponse({
        "model": "qwen2.5:1.5b", "done": True, "done_reason": "stop",
        "prompt_eval_count": 120, "eval_count": 30,
        "message": {"content": '{"answer":"private student text"}'},
    })
    with caplog.at_level(logging.INFO, logger="ai_engine.course_qwen_provider"):
        result = provider.generate("course_competency", {}, {"type": "object"}, request_id="job-123")

    assert result.request_id == "job-123"
    assert result.done_reason == "stop"
    assert result.prompt_eval_count == 120 and result.eval_count == 30
    assert "request_id=job-123" in caplog.text
    assert "output_chars=" in caplog.text
    assert "private student text" not in caplog.text


def test_health_requires_exact_model_in_ollama_tags():
    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = FakeResponse({"models": [{"name": "qwen2.5:1.5b"}]})
    assert provider.health() is True
    FakeClient.response = FakeResponse({"models": [{"name": "other-model"}]})
    assert provider.health() is False
    assert all(call[0].endswith("/api/tags") for call in FakeClient.calls)


@pytest.mark.parametrize("body", [
    ValueError("bad json"), [], {"model": "qwen2.5:1.5b"},
    {"model": "wrong-model", "done": True, "message": {"content": "{}"}},
    {"model": "qwen2.5:1.5b", "done": False, "message": {"content": "{}"}},
    {"model": "qwen2.5:1.5b", "done": True, "message": {"content": "not-json"}},
])
def test_invalid_ollama_responses_fail_without_fallback(body):
    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = FakeResponse(body)
    with pytest.raises(ProviderError):
        provider.generate("course_competency", {}, {"type": "object"})
    assert len(FakeClient.calls) == 1


def test_qwen_timeout_is_explicit_and_never_calls_gemini():
    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = httpx.ReadTimeout("timeout")
    with pytest.raises(ProviderError) as error:
        provider.generate("course_competency", {}, {"type": "object"})
    assert error.value.status == 504
    assert len(FakeClient.calls) == 1


def test_qwen_circuit_breaker_opens_after_three_failures():
    provider = CourseQwenProvider("http://127.0.0.1:11435", "qwen2.5:1.5b")
    FakeClient.response = httpx.ConnectError("offline")
    for _ in range(3):
        with pytest.raises(ProviderError):
            provider.generate("course_competency", {}, {"type": "object"})
    calls = len(FakeClient.calls)
    with pytest.raises(ProviderError) as error:
        provider.generate("course_competency", {}, {"type": "object"})
    assert error.value.kind == "circuit_open"
    assert len(FakeClient.calls) == calls


def test_qwen_course_assessment_records_provider_and_never_falls_back(monkeypatch):
    calls = []

    class FakeQwen:
        name = "qwen"
        model = "qwen2.5:1.5b"

        def generate(self, task, payload, response_schema, request_id=None):
            calls.append((task, payload, response_schema))
            result = {"revision": 2, "conclusion": "Insufficient evidence", "overview": "Not enough data.",
                      "chapters": [], "strengths": [], "limitations": [], "priorities": [], "limits": []}
            return CourseGeneration(result, self.model, elapsed_ms=17)

    monkeypatch.setattr(course_learning, "_gemini_json", lambda *args: pytest.fail("Gemini fallback forbidden"))
    result = course_learning.assess_course({"chapters": [], "questions": []}, [], [], FakeQwen())
    assert calls[0][0] == "course_competency"
    assert result["ai_metadata"] == {"provider": "qwen", "model": "qwen2.5:1.5b",
                                     "checkpoint": None, "request_id": None, "elapsed_ms": 17,
                                     "evidence_policy": "qwen_selection_with_verified_ora_source_fallback"}


def test_course_validation_diagnostics_are_correlated_and_do_not_log_input(caplog):
    import logging
    from student_v3_bridge import log_course_validation_failure

    provider = type("Provider", (), {"name": "qwen", "model": "qwen2.5:1.5b"})()
    with caplog.at_level(logging.WARNING):
        log_course_validation_failure(
            provider, "corr-123", ValueError("Qwen chapter IDs do not match the course source"),
        )
        log_course_validation_failure(
            provider, "corr-456", ValueError("student submitted private answer text"),
        )

    assert "reason=chapter_ids_mismatch_or_duplicate" in caplog.text
    assert "reason=unclassified_value_error" in caplog.text
    assert "request_id=corr-123" in caplog.text
    assert "private answer text" not in caplog.text


def test_course_schema_diagnostics_log_only_field_paths(caplog):
    import logging
    from student_v3_bridge import log_course_validation_failure

    provider = type("Provider", (), {"name": "qwen", "model": "qwen2.5:1.5b"})()
    with caplog.at_level(logging.WARNING), pytest.raises(Exception) as caught:
        course_learning.Competency.model_validate({"revision": 2, "overview": "private student text"})
    log_course_validation_failure(provider, "corr-789", caught.value)

    assert "chapters" in caplog.text
    assert "private student text" not in caplog.text


def test_qwen_assessment_sanitizes_unsupported_claims_and_keeps_missing_chapter_unclassified():
    source = {"chapters": [
        {"chapter_id": "ch-1", "name": "Loops", "items": 1, "graded": 1, "ungraded": 0,
         "earned": 6.0, "possible": 10.0,
         "ora_feedback": [{"id": "ora-1", "strength": "Correctly identifies the loop condition.",
                           "errors": ["The termination condition is wrong."], "missing": []}]},
        {"chapter_id": "ch-2", "name": "Arrays", "items": 1, "graded": 0, "ungraded": 1,
         "earned": 0, "possible": 0, "ora_feedback": []},
    ]}
    catalog = course_learning._qwen_evidence_payload(source)["chapters"][0]["evidence_catalog"]
    response = course_learning.Competency(
        revision=2, conclusion="Supported conclusion", overview="Supported summary",
        chapters=[
            {"chapter_id": "ch-1", "overview": "Temporary", "strengths": ["Correctly identifies the loop condition."],
             "limitations": ["The termination condition is wrong."], "focus": ["The termination condition is wrong."],
             "evidence": catalog, "limits": "Temporary"},
            {"chapter_id": "ch-2", "overview": "Temporary", "strengths": [], "limitations": [],
             "focus": [], "evidence": [], "limits": "Temporary"},
        ],
        strengths=["Correctly identifies the loop condition.", "Invented achievement"],
        limitations=["The termination condition is wrong.", "Invented limitation"],
        priorities=[{"topic": "The termination condition is wrong.", "chapter_id": "ch-1",
                     "reason": "The termination condition is wrong."}], limits=[])
    course_learning._validate_qwen_competency(response, source)
    assert response.chapters[1].strengths == []
    assert "Chưa đủ dữ liệu" in response.chapters[1].overview
    assert response.chapters[1].evidence == []
    assert response.strengths == ["Correctly identifies the loop condition."]
    assert response.limitations == ["The termination condition is wrong."]
    response.chapters[0].focus = ["Invented topic"]
    course_learning._validate_qwen_competency(response, source)
    assert response.chapters[0].focus == []


def test_qwen_assessment_rejects_missing_or_unknown_chapter_ids():
    source = {"chapters": [
        {"chapter_id": "ch-1", "items": 0, "graded": 0, "ora_feedback": []},
        {"chapter_id": "ch-2", "items": 0, "graded": 0, "ora_feedback": []},
    ]}
    response = course_learning.Competency(
        revision=2, conclusion="Chưa đủ dữ liệu", overview="Chưa đủ dữ liệu",
        chapters=[{"chapter_id": "ch-unknown", "overview": "Chưa đủ dữ liệu", "strengths": [],
                   "limitations": [], "focus": [], "evidence": [], "limits": "Chưa đủ dữ liệu"}],
        strengths=[], limitations=[], priorities=[], limits=[])
    with pytest.raises(ValueError, match="chapter IDs do not match"):
        course_learning._validate_qwen_competency(response, source)


def test_qwen_advice_generates_all_components_without_gemini(monkeypatch):
    calls = []
    competency = {"chapters": [{"chapter_id": "chapter-real", "strengths": [],
                                 "limitations": ["loops"], "focus": []}],
                  "chapter_scores": [{"chapter_id": "chapter-real", "chapter_name": "Loops"}],
                  "priorities": [], "revision": 2}

    class Qwen:
        name, model = "qwen", "qwen2.5:1.5b"

    class Gemini:
        name, model = "gemini", "gemini-roadmap-test"

    content = course_learning.CourseAdviceContent(
        revision=2, direction="Ôn tập vòng lặp.",
        methods={"how_to_learn": "Học lại nội dung vòng lặp.", "how_to_review": "Ôn các điều kiện dừng.",
                 "how_to_practice": "Luyện viết vòng lặp.", "how_to_check": "Tự kiểm tra kết quả."})
    phase = course_learning.Phase(title="Loop review", topic="loops", chapter_id="C1", duration="1 week",
                                  activities=["Practice"], goal="Understand loops", success_criteria="Solve one task")
    content = course_learning.Advice(**content.model_dump(), roadmap=[phase])

    def qwen_json(provider, task, payload, schema):
        calls.append((provider.name, task))
        return CourseGeneration({}, "qwen2.5:1.5b", elapsed_ms=20), content

    def gemini_json(provider, system, payload, schema):
        calls.append((provider.name, "roadmap"))
        pytest.fail("Gemini must not generate Qwen advice")

    monkeypatch.setattr(course_learning, "_qwen_json", qwen_json)
    monkeypatch.setattr(course_learning, "_gemini_json", gemini_json)
    result = course_learning.advise_course_with_qwen(competency, "Course", Qwen())
    assert calls == [("qwen", "course_advice_content")]
    assert result["ai_metadata"]["components"]["direction"]["provider"] == "qwen"
    assert result["ai_metadata"]["components"]["roadmap"]["provider"] == "qwen"
    assert result["roadmap"][0]["chapter_id"] == "chapter-real"


def test_ungrounded_qwen_advice_is_rejected_before_gemini_roadmap(monkeypatch):
    from ai_engine.assessment_provider import ProviderError
    competency = {"chapters": [{"chapter_id": "chapter-real", "strengths": [],
                                 "limitations": ["Cần giải thích điều kiện dừng vòng lặp."], "focus": []}],
                  "chapter_scores": [{"chapter_id": "chapter-real", "chapter_name": "Vòng lặp"}],
                  "priorities": [{"chapter_id": "chapter-real",
                                  "topic": "Cần giải thích điều kiện dừng vòng lặp."}], "revision": 2}

    class Provider:
        name, model = "qwen", "qwen2.5:1.5b"

    content = course_learning.CourseAdviceContent(
        revision=2, direction="Hãy học lập trình chăm chỉ hơn.",
        methods={"how_to_learn": "Học nội dung liên quan.", "how_to_review": "Ôn lại bài học.",
                 "how_to_practice": "Luyện tập thường xuyên.", "how_to_check": "Kiểm tra kết quả."})
    monkeypatch.setattr(course_learning, "_qwen_json",
                        lambda *args: (CourseGeneration({}, "qwen2.5:1.5b"), content))
    monkeypatch.setattr(course_learning, "_gemini_json",
                        lambda *args: pytest.fail("Gemini roadmap must not run for ungrounded advice"))
    with pytest.raises(ProviderError) as error:
        course_learning.advise_course_with_qwen(competency, "Course", Provider())
    assert error.value.kind == "qwen_advice_not_grounded"


def test_history_keeps_gemini_and_qwen_variants_without_schema_change(temporary_sqlite):
    data = {"questions": [], "scope": "course", "total_questions": 0, "attempted_questions": 0,
            "earned_on_attempted": 0, "possible_on_attempted": 0}
    result = {"assessment": "assessment", "learning_path": "path",
              "course_ai": {"provider": "gemini", "model": "gemini-test"}}
    saved = assessment_history.record_assessment("student", "course-v1:test", data, result, "ora-model")
    gemini_advice = {"revision": 2, "direction": "gemini", "methods": {}, "roadmap": []}
    qwen_advice = {"revision": 2, "direction": "qwen", "methods": {}, "roadmap": []}
    assessment_history.save_course_advice("student", saved["id"], gemini_advice, "gemini")
    assessment_history.save_course_advice("student", saved["id"], qwen_advice, "qwen")
    detail = assessment_history.get_assessment("student", saved["id"])
    assert detail["advice_variants"] == {"gemini": gemini_advice, "qwen": qwen_advice}
    assert detail["advice"]["direction"] == "qwen"
