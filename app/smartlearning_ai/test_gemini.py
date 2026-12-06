
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai


# Doc API key tu file .env
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

api_key = os.getenv("GEMINI_API_KEY")

if not api_key:
    raise RuntimeError("Chua cau hinh GEMINI_API_KEY trong .env")


# Ket noi Gemini
client = genai.Client(api_key=api_key)

print("Dang kiem tra ket noi Gemini...")

# Gui yeu cau thu nghiem, chua gui du lieu sinh vien
response = client.models.generate_content(
    model="gemini-3.8-flash",
    contents=(
        "Ban la tro ly AI cua he thong SmartLearning. "
        "Hay tra loi dung mot cau tieng Viet ngan gon "
        "xac nhan ban da san sang ho tro danh gia hoc tap."
    )
)

if not response.text:
    raise RuntimeError("Gemini khong tra ve noi dung van ban")

print("KET NOI GEMINI: THANH CONG")
print("Phan hoi AI:")
print(response.text)
