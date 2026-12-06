
import os
import json
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

from ai_engine.base import BaseAIEngine


# ==========================================
# 1. CAU HINH GEMINI
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")


# ==========================================
# 2. DEMO AI ENGINE
# ==========================================

class DemoAIEngine(BaseAIEngine):

    def __init__(self):

        api_key = os.getenv("GEMINI_API_KEY")

        if not api_key:
            raise RuntimeError(
                "Chua cau hinh GEMINI_API_KEY trong .env"
            )

        self.client = genai.Client(api_key=api_key)

        self.model = os.getenv(
            "GEMINI_MODEL",
            "gemini-3.8-flash"
        )

    # ======================================
    # 3. PHAN TICH DU LIEU HOC TAP
    # ======================================

    def analyze(self, student_data: dict) -> dict:

        if not isinstance(student_data, dict):
            raise ValueError("Du lieu sinh vien khong hop le")

        questions = student_data.get("questions")

        if not isinstance(questions, list):
            raise ValueError("Thieu danh sach cau hoi")

        # Chi su dung du lieu hoc tap can thiet.
        # Khong gui student_id, username, email.
        safe_questions = []

        for question in questions:

            safe_questions.append({
                "question_id": question.get("question_id"),
                "question_title": question.get("question_title"),
                "topic": question.get("topic"),
                "difficulty": question.get("difficulty"),
                "question_type": question.get("question_type"),
                "attempted": question.get("attempted"),
                "earned": question.get("earned"),
                "possible": question.get("possible"),
                "score_ratio": question.get("score_ratio")
            })

        learning_data = {
            "total_questions": student_data.get(
                "total_questions", 0
            ),
            "attempted_questions": student_data.get(
                "attempted_questions", 0
            ),
            "not_attempted_questions": student_data.get(
                "not_attempted_questions", 0
            ),
            "earned_on_attempted": student_data.get(
                "earned_on_attempted", 0
            ),
            "possible_on_attempted": student_data.get(
                "possible_on_attempted", 0
            ),
            "questions": safe_questions
        }

        # ==================================
        # 4. XAY DUNG PROMPT
        # ==================================

        prompt = f"""
Bạn là chuyên gia hỗ trợ đánh giá và tư vấn học tập
trong hệ thống SmartLearning.

Nhiệm vụ:
Phân tích kết quả học tập của một sinh viên
đang học môn Lập trình hướng đối tượng C++.

DỮ LIỆU HỌC TẬP:

{json.dumps(learning_data, ensure_ascii=False, indent=2)}

YÊU CẦU 1: ĐÁNH GIÁ HỌC TẬP

Viết một đoạn đánh giá bằng tiếng Việt gồm:
- Kết quả làm bài và mức độ hoàn thành.
- Kiến thức sinh viên đã thể hiện được.
- Nội dung còn thiếu hoặc cần luyện tập.
- Nhận định về năng lực dựa trên dữ liệu hiện có.

YÊU CẦU 2: TƯ VẤN LỘ TRÌNH HỌC TẬP

Đề xuất kế hoạch học tập cụ thể gồm:
- Nội dung cần ưu tiên.
- Các hoạt động và bài tập nên thực hiện.
- Thứ tự học tập hợp lý.
- Cách kiểm tra mức độ tiến bộ.

QUY TẮC BẮT BUỘC:

1. Chỉ sử dụng dữ liệu được cung cấp.
2. Không tự tạo điểm số hoặc kết quả học tập.
3. Câu chưa làm không được xem là câu trả lời sai.
4. Phân biệt điểm trên các câu đã làm với tiến độ
   hoàn thành toàn bộ bài tập.
5. Không khẳng định sinh viên đã thành thạo toàn bộ
   kiến thức chỉ vì đạt điểm cao ở vài câu.
6. Nếu dữ liệu chưa đủ, phải nêu rõ giới hạn đánh giá.
7. Viết bằng tiếng Việt, rõ ràng và phù hợp sinh viên.
8. Tránh nhận xét chung chung hoặc không có căn cứ.

Trả về duy nhất một JSON object có hai trường:

{{
    "assessment": "Nội dung đánh giá học tập",
    "learning_path": "Nội dung tư vấn lộ trình học tập"
}}

Không thêm trường khác.
"""

        # ==================================
        # 5. GOI GEMINI API
        # ==================================

        try:

            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json"
                )
            )

        except Exception as error:
            raise RuntimeError(
                f"Khong the goi Gemini API: {type(error).__name__}: {error}"
            ) from error

        # ==================================
        # 6. XU LY KET QUA
        # ==================================

        response_text = response.text

        if not response_text:
            raise RuntimeError(
                "Gemini khong tra ve noi dung"
            )

        try:
            result = json.loads(response_text)
        except json.JSONDecodeError as error:
            raise RuntimeError(
                "Gemini tra ve JSON khong hop le"
            ) from error

        if not isinstance(result, dict):
            raise RuntimeError(
                "Ket qua Gemini phai la JSON object"
            )

        assessment = result.get("assessment")
        learning_path = result.get("learning_path")

        if (
            not isinstance(assessment, str)
            or not assessment.strip()
            or not isinstance(learning_path, str)
            or not learning_path.strip()
        ):
            raise RuntimeError(
                "Gemini khong tra ve du hai dau ra"
            )

        # ==================================
        # 7. TRA VE HAI DAU RA CHINH
        # ==================================

        return {
            "assessment": assessment.strip(),
            "learning_path": learning_path.strip()
        }
