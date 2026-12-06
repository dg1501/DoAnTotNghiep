"""Synthetic provider and ORA regression checks."""
import json
import os
import sys
import unittest
import time
from collections import OrderedDict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from fastapi.testclient import TestClient
from fastapi import FastAPI, Request
from google import genai
from google.genai import errors, types

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import student_v3_bridge as bridge
from ai_engine import gemini_ora
from ai_engine.assessment_provider import GeminiProvider, LocalQwenProvider, ProviderError, configured_provider

MODEL = "gemini-3.1-flash-lite"
COURSE = "course-v1:Fixture+Learn+Run"
Q = dict(block_id="synthetic", question_title="Fixture ORA", question_type="openassessment",
         ora_answer="Ice is water.", ora_prompts=["Explain ice"], ora_rubric=["Accuracy"])


def step():
    return dict(activity="Review ice", reason="Practice", completion_check="Explain unaided")


def feedback(**changes):
    return dict(dict(question_id="synthetic", status="correct_complete", strength="Accurate",
                     strength_quote="Ice", errors=[], missing=[], steps=[step()]), **changes)


def envelope(qid="synthetic", name="local_v3", status="correct_complete", **changes):
    return dict(provider=name, model_variant="fixture", result=dict(
        danh_gia=[dict(dict(question_id=qid, status=status, strength="", errors=[], missing=[]), **changes)],
        lo_trinh=[dict(question_id=qid, steps=[] if status == "insufficient_evidence" else [step()])]))


def reply(data, finish=types.FinishReason.STOP):
    return SimpleNamespace(candidates=[SimpleNamespace(finish_reason=finish)], text=json.dumps(data))


REVIEW = {"strength_supported": True, "complete_supported": True}


class ProviderTests(unittest.TestCase):
    def test_reference_validation_both_providers(self):
        for name in ("gemini", "local_v3"):
            with self.subTest(name=name):
                provider = SimpleNamespace(name=name, model=MODEL)
                output = envelope(name=name, status="incomplete", missing=["A", "B"])
                raw = output["result"]["lo_trinh"][0]["steps"][0]
                raw.update(id="fake", finding_refs=["missing:2", "missing:1", "missing:2"])
                normalized, _, _ = bridge.format_ora(Q, output, provider)
                findings = normalized["result"]["danh_gia"][0]["missing_items"]
                saved = normalized["result"]["lo_trinh"][0]["steps"][0]
                self.assertEqual(saved["finding_ids"], [findings[1]["id"], findings[0]["id"]])
                self.assertRegex(saved["id"], "^[a-f0-9]{24}$")
                self.assertEqual(saved["id"], bridge.format_ora(Q, output, provider)[0]["result"]["lo_trinh"][0]["steps"][0]["id"])
                raw["finding_refs"] = ["missing:3"]
                with self.assertRaises(ValueError):
                    bridge.format_ora(Q, output, provider)

    def test_cache_scoped_to_owner_and_evidence(self):
        cache = OrderedDict()
        provider = SimpleNamespace(name="local_v3", model="local_v3", evaluate=MagicMock(return_value=envelope()))
        for owner, answer in (("A", Q["ora_answer"]), ("A", Q["ora_answer"]), ("A", "Changed"), ("B", Q["ora_answer"])):
            bridge.analyze(dict(course_id=COURSE, questions=[{**Q, "ora_answer": answer}]),
                           lambda _: None, provider, "test", cache, owner)
        self.assertEqual(provider.evaluate.call_count, 3)

    def test_partial_coverage_and_numeric_buckets(self):
        rows = [{**Q, "block_id": name} for name in ("synthetic", "insufficient", "failed", "waiting")]
        provider = SimpleNamespace(name="local_v3", model="local_v3", evaluate=MagicMock(side_effect=[
            envelope(), envelope("insufficient", status="insufficient_evidence"), ProviderError(429, "quota", 429)]))
        result, coverage = bridge.analyze(dict(course_id=COURSE, scope="course", questions=rows),
                                          lambda _: None, provider, "synthetic")
        self.assertEqual([row["status"] for row in coverage["items"]],
                         ["evaluated", "insufficient_evidence", "failed", "not_processed"])
        self.assertEqual(tuple(coverage[key] for key in ("evaluated", "failed", "insufficient", "not_processed")), (1, 1, 1, 1))
        self.assertEqual(coverage["skipped"], 3)
        self.assertEqual(len(result["ora_results"]), 1)
        self.assertEqual(result["ora_chapters"][0]["evaluated"], 1)

    def test_item_error_does_not_block_next_item(self):
        provider = SimpleNamespace(name="local_v3", model="local_v3", evaluate=MagicMock(side_effect=[
            ProviderError(502, "bad", 400), envelope()]))
        _, coverage = bridge.analyze(dict(course_id=COURSE, questions=[{**Q, "block_id": "bad"}, Q]),
                                     lambda _: None, provider, "test")
        self.assertEqual([row["status"] for row in coverage["items"]], ["failed", "evaluated"])

    def test_quote_preserves_original(self):
        original = "Cafe\u0301\n  chaud"
        self.assertEqual(gemini_ora.locate_quote("Café chaud", original), original)
        for wrong in ("Cafe chaud", "café chaud", "Café, chaud"):
            self.assertIsNone(gemini_ora.locate_quote(wrong, original))

    def test_retry_only_truncated_and_validate_schema(self):
        with patch.object(genai, "Client") as sdk:
            generate = sdk.return_value.__enter__.return_value.models.generate_content
            generate.side_effect = [reply({}, types.FinishReason.MAX_TOKENS), reply(feedback(steps=[])), reply(REVIEW)]
            result = GeminiProvider(MODEL, "synthetic").evaluate(COURSE, Q)
            self.assertFalse(result["result"]["lo_trinh"][0]["steps"])
            self.assertEqual([call.kwargs["config"].max_output_tokens for call in generate.call_args_list], [4096, 8192, 4096])
            generate.side_effect = None
            for change in ({"strength_quote": "fabricated"}, {"question_id": "wrong"}, {"score": 10}):
                generate.reset_mock()
                generate.return_value = reply(feedback(**change))
                with self.assertRaises(ValueError):
                    GeminiProvider(MODEL, "synthetic").evaluate(COURSE, Q)
                generate.assert_called_once()

    def test_gemini_wire_and_no_private_metadata(self):
        client_factory = genai.Client
        def fake_endpoint(request):
            body = json.loads(request.content)
            self.assertIn("responseJsonSchema", body["generationConfig"])
            self.assertNotIn("responseSchema", body["generationConfig"])
            self.assertIn("systemInstruction", body)
            contents = json.loads(body["contents"][0]["parts"][0]["text"])
            self.assertFalse({"username", "earned", "possible"} & contents.keys())
            return httpx.Response(200, json={"candidates": [{"finishReason": "STOP", "content": {
                "role": "model", "parts": [{"text": json.dumps(REVIEW if "candidate_strength" in contents else feedback())}]}}]})
        with httpx.Client(transport=httpx.MockTransport(fake_endpoint)) as transport:
            def sdk(**kwargs):
                kwargs["http_options"].httpx_client = transport
                return client_factory(**kwargs)
            with patch.object(genai, "Client", side_effect=sdk):
                self.assertEqual(GeminiProvider(MODEL, "synthetic").evaluate(COURSE, Q)["provider"], "gemini")

    def test_provider_error_codes(self):
        with patch.object(genai, "Client") as sdk:
            generate = sdk.return_value.__enter__.return_value.models.generate_content
            for code, expected in ((400, 502), (401, 502), (403, 502), (404, 502), (429, 429), (500, 502), (503, 503)):
                generate.reset_mock()
                generate.side_effect = errors.ClientError(code, {"error": {"message": "private"}})
                with self.assertRaises(ProviderError) as caught:
                    GeminiProvider(MODEL, "synthetic").evaluate(COURSE, Q)
                self.assertEqual((caught.exception.status, caught.exception.upstream_status), (expected, code))
                self.assertNotIn("private", str(caught.exception))
                generate.assert_called_once()

    def test_switch_and_local_unavailable(self):
        for name in ("gemini", "local_qwen", "gemini"):
            config = dict(SMARTLEARNING_AI_PROVIDER=name, GEMINI_MODEL=MODEL)
            with patch.dict(os.environ, config, clear=True), patch.object(httpx.Client, "post", side_effect=httpx.ConnectError("private")) as local:
                provider = configured_provider()
                if name == "gemini":
                    self.assertEqual(provider.name, "gemini")
                    with self.assertRaises(ProviderError):
                        provider.evaluate(COURSE, Q)
                    local.assert_not_called()
                else:
                    self.assertEqual(provider.name, "local_v3")
                    with self.assertRaises(ProviderError) as caught:
                        provider.evaluate(COURSE, Q)
                    self.assertEqual(caught.exception.status, 503)

    def test_polling_pins_provider_and_signs_source(self):
        import re
        from itsdangerous import URLSafeSerializer

        app = FastAPI()
        @app.middleware("http")
        async def session(request, call_next):
            request.scope["session"] = {"session_id": request.headers.get("X-Session", "owner")}
            return await call_next(request)

        @app.get(bridge.PREFIX)
        def original():
            raise AssertionError("legacy route called")

        secret = "synthetic-test-secret"
        base = SimpleNamespace(
            app=app, SESSION_SECRET=secret, COURSE_ID_RE=re.compile(r"course-v1:[\w+]+"),
            get_current_user=lambda: {"username": "synthetic"},
            resolve_course=lambda user, course: course,
            choose_learning_scope=lambda data, scope, chapter: data,
            record_assessment=lambda *args: {"id": 1, "created_at": "synthetic", "data_changed": True},
            create_assistant_context=lambda *args: "synthetic-context",
            fingerprint_of=MagicMock(return_value="synthetic-fingerprint"),
        )
        bridge.install(base)
        selected = SimpleNamespace(name="local_v3", model="local_v3", evaluate=MagicMock(
            return_value=envelope(status="incomplete", missing=["Give an example."])))
        course_provider = SimpleNamespace(name="gemini", model=MODEL)
        # Synthetic course-level assessment; no live AI call in this polling test.
        mock_competency = {
            "revision": 2,
            "ai_metadata": {"provider": "gemini", "model": MODEL},
            "conclusion": "Đánh giá thử nghiệm",
            "overview": "Kết quả đánh giá từ dữ liệu mô phỏng.",
            "chapters": [],
            "strengths": [],
            "limitations": [],
            "priorities": [],
            "limits": [],
            "chapter_scores": [],
            "metrics": {
                "average_score": None,
                "chapters_with_data": 0,
                "chapter_count": 0,
                "chapters_to_prioritize": 0,
                "graded_count": 0,
            },
        }
        params = {"course_id": COURSE}
        headers = {"X-SmartLearning-V3": "poll-v1"}
        with (patch.object(bridge, "configured_provider", return_value=selected) as select,
              patch.object(bridge, "configured_course_provider", return_value=course_provider),
              patch.object(bridge, "load_student_data", return_value={"course_id": COURSE, "questions": [Q]}),
              patch.object(bridge, "assess_course", return_value=mock_competency) as mock_assess,
              TestClient(app) as client):
            queued = client.get(bridge.PREFIX, params=params, headers=headers)
            self.assertEqual(queued.status_code, 202, queued.text)
            poll = {**params, "v3_job": queued.json()["v3_job"]}
            self.assertEqual(client.get(bridge.PREFIX, params=poll, headers={"X-Session": "other"}).status_code, 404)
            for _ in range(100):
                done = client.get(bridge.PREFIX, params=poll, headers=headers)
                if done.status_code != 202:
                    break
                time.sleep(.01)
            self.assertEqual(done.status_code, 200, done.text)
            data = done.json()
            self.assertEqual(data["assessment_context_id"], "synthetic-context")
            self.assertEqual(data["data_fingerprint"], "synthetic-fingerprint")
            base.fingerprint_of.assert_called_once()
            fingerprint_input = base.fingerprint_of.call_args.args[0]
            self.assertEqual(fingerprint_input["course_id"], COURSE)
            self.assertEqual(fingerprint_input["questions"][0]["block_id"], Q["block_id"])
            self.assertFalse(
                {"ora_answer", "ora_prompts", "ora_rubric"}
                & fingerprint_input["questions"][0].keys()
            )
            owner, history_id, links = URLSafeSerializer(secret, salt="study-plan-roadmap-v1").loads(data["roadmap_source"])
            self.assertEqual((owner, history_id), ("synthetic", 1))
            roadmap = data["ora_results"][0]["result"]["lo_trinh"][0]
            self.assertEqual(links[roadmap["steps"][0]["id"]]["question_id"], Q["block_id"])
            select.assert_called_once()
            selected.evaluate.assert_called_once()
            mock_assess.assert_called_once()

    def test_long_answer_keeps_complete_rubric_and_text(self):
        with patch.object(genai, "Client") as sdk, patch.object(gemini_ora, "CHUNK_SIZE", 8):
            generate = sdk.return_value.__enter__.return_value.models.generate_content
            generate.side_effect = [reply({"quotes": ["Ice"]}), reply({"quotes": []}), reply(feedback()), reply(REVIEW)]
            GeminiProvider(MODEL, "synthetic").evaluate(COURSE, Q)
            payloads = [json.loads(call.kwargs["contents"]) for call in generate.call_args_list]
            self.assertTrue(all(item["rubric"] == Q["ora_rubric"] for item in payloads))
            self.assertEqual(payloads[-1]["answer"], Q["ora_answer"])

    def test_semantic_review_rejects_unsupported_complete(self):
        question = {**Q, "ora_answer": "Em đã trình bày. AND(1,1) = 0."}
        with patch.object(genai, "Client") as sdk:
            generate = sdk.return_value.__enter__.return_value.models.generate_content
            generate.side_effect = [reply(feedback(strength_quote="Em đã trình bày.")), reply({
                "strength_supported": False, "complete_supported": False,
            })]
            with self.assertRaisesRegex(ValueError, "unsupported_complete"):
                GeminiProvider(MODEL, "synthetic").evaluate(COURSE, question)

    def test_rubric_fixtures_with_mocked_providers(self):
        # Reference truth table for input 11: AND=1, XOR=0. A also requires an example.
        placeholder = ("Câu 1: Em xác định các khái niệm chính và điều kiện áp dụng.\n"
                       "Câu 2: Em nêu ví dụ, xác định dữ kiện và các bước xử lý.\n"
                       "Câu 3: Em phân tích cách vận dụng và so sánh các tình huống.\n"
                       "Câu 4: Em trình bày một lỗi thường gặp và cách kiểm tra.")
        error = dict(quote="XOR(1,1)=1", why_wrong="XOR cho 0 khi hai đầu vào bằng nhau.",
                     correction="Sửa đầu ra XOR ở hàng 11 thành 0.")
        add_example = dict(activity="Bổ sung một ví dụ đầu vào", reason="Đề yêu cầu minh họa.",
                           completion_check="Có một ví dụ với đầu ra của cả hai cổng.", finding_refs=["missing:1"])
        fix_xor = dict(activity="Tính lại XOR ở hàng 11", reason="Hai đầu vào bằng nhau.",
                       completion_check="Hàng 11 của XOR có đầu ra 0.", finding_refs=["error:1"])
        cases = [
            ("A", "AND(1,1)=1; XOR(1,1)=0. Ví dụ 10 cho AND=0, XOR=1.", "correct_complete", [], [], []),
            ("B", "AND(1,1)=1; XOR(1,1)=0.", "incomplete", [], ["Thiếu ví dụ minh họa."], [add_example]),
            ("C", placeholder, "not_met", [], [], []),
            ("D", "AND(1,1)=1; XOR(1,1)=1", "has_error", [error], [], [fix_xor]),
            ("E", "AND=1; XOR=0.", "correct_complete", [], [], []),
            ("F", (placeholder + "\n") * 20, "not_met", [], [], []),
            ("G", None, "insufficient_evidence", [], [], []),
            ("H", "input 11 | AND → 1 | XOR → 0", "correct_complete", [], [], []),
        ]
        for provider in (GeminiProvider(MODEL, "synthetic"), LocalQwenProvider("http://test.invalid")):
            for code, answer, expected, mistakes, missing, steps in cases:
                with self.subTest(provider=provider.name, fixture=code):
                    question = {**Q, "ora_answer": answer,
                                "ora_prompts": ["Tính AND và XOR với hai đầu vào 1."],
                                "ora_rubric": ["AND=1 và XOR=0."]}
                    if code in {"A", "B"}:
                        question["ora_prompts"].append("Cho ví dụ minh họa.")
                    status = "correct_complete" if code in {"C", "F"} else expected
                    raw = feedback(status=status, strength="Kiến thức chính xác" if status == "correct_complete" else "",
                                   strength_quote=(answer or "")[:100] if status == "correct_complete" else "",
                                   errors=mistakes, missing=missing, steps=steps)
                    local = envelope(name="local_v3", status=status, strength=raw["strength"], errors=mistakes, missing=missing)
                    local["result"]["lo_trinh"][0]["steps"] = [step()] if code == "A" else steps
                    with patch.object(genai, "Client") as sdk, patch.object(httpx.Client, "post") as post:
                        generate = sdk.return_value.__enter__.return_value.models.generate_content
                        generate.side_effect = [reply(raw), reply(REVIEW)]
                        post.return_value = httpx.Response(200, json=local)
                        result, coverage = bridge.analyze({"course_id": COURSE, "questions": [question]},
                                                          lambda _: None, provider, code)
                    if code == "G":
                        self.assertEqual(coverage["items"][0]["status"], expected)
                        self.assertEqual(result["ora_results"], [])
                        sdk.assert_not_called()
                        post.assert_not_called()
                        continue
                    self.assertEqual(coverage["items"][0]["status"], "evaluated")
                    row = result["ora_results"][0]["result"]
                    diagnosis = row["danh_gia"][0]
                    actual_steps = row["lo_trinh"][0]["steps"]
                    self.assertEqual(diagnosis["status"], expected)
                    if code in {"C", "F"}:
                        self.assertEqual(diagnosis["strength"], "")
                        self.assertIn(diagnosis["missing_items"][0]["quote"], answer)
                        self.assertIn("nền tảng", actual_steps[0]["activity"])
                        self.assertEqual(actual_steps[0]["finding_ids"], [diagnosis["missing_items"][0]["id"]])
                    elif code in {"A", "E", "H"}:
                        self.assertEqual(actual_steps, [])
                    else:
                        self.assertEqual(actual_steps[0]["activity"], steps[0]["activity"])
                        self.assertTrue(actual_steps[0]["finding_ids"])

if __name__ == "__main__":
    unittest.main()

# Isolate persistent ORA cache from production data.
import pytest as _ora_pytest

@_ora_pytest.fixture(autouse=True)
def isolate_ora_disk_cache(monkeypatch):
    fake_cache = {}
    monkeypatch.setattr(bridge, "ora_cache_load",
                        lambda key: fake_cache.get(key))
    monkeypatch.setattr(bridge, "ora_cache_save",
                        lambda key, result: fake_cache.__setitem__(key, result))
