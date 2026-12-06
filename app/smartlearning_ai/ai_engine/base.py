
from abc import ABC, abstractmethod


class BaseAIEngine(ABC):
    """
    Giao diện chung cho các mô hình AI của SmartLearning.

    Mọi mô hình AI đều phải nhận dữ liệu học tập
    và trả về hai kết quả:
    1. Đánh giá học tập
    2. Tư vấn lộ trình học tập
    """

    @abstractmethod
    def analyze(self, student_data: dict) -> dict:
        """
        Phân tích dữ liệu học tập của sinh viên.

        Args:
            student_data: Dữ liệu học tập từ Open edX.

        Returns:
            dict:
                assessment: Đánh giá học tập.
                learning_path: Tư vấn lộ trình học tập.
        """
        pass
