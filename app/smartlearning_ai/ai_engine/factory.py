
import os

from ai_engine.base import BaseAIEngine
from ai_engine.demo_model import DemoAIEngine


def get_ai_engine() -> BaseAIEngine:
    """
    Lua chon AI Engine theo bien moi truong.

    DEMO: Su dung bo xu ly demo hien tai.
    TRAINED: Su dung mo hinh tu huan luyen sau nay.
    """

    ai_mode = os.getenv("SMARTLEARNING_AI_MODE", "DEMO").upper()

    if ai_mode == "DEMO":
        return DemoAIEngine()

    if ai_mode == "TRAINED":
        raise NotImplementedError(
            "Mo hinh AI tu huan luyen chua duoc trien khai."
        )

    raise ValueError(
        f"Che do AI khong hop le: {ai_mode}"
    )
