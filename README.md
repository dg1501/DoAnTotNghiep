<div align="center">

<img src="docs/assets/smartlearning-banner.svg" alt="SmartLearning — AI-powered Learning Assessment and Advising" width="100%">

<h3>Hệ thống đánh giá và tư vấn học tập thông minh</h3>

<p><b>Intelligent Assessment · Personalized Advising · Open edX Integration</b></p>

![Project Graduation Thesis](https://img.shields.io/badge/Project-Graduation%20Thesis-0e7490?style=for-the-badge&logo=academia&logoColor=white) ![Platform Open edX](https://img.shields.io/badge/Platform-Open%20edX-00262b?style=for-the-badge&logo=openedx&logoColor=white) ![AI Multi-model](https://img.shields.io/badge/AI-Multi--model-7c3aed?style=for-the-badge)

![Python Backend](https://img.shields.io/badge/Python-Backend-3776AB?style=for-the-badge&logo=python&logoColor=white) ![FastAPI API](https://img.shields.io/badge/FastAPI-API-009688?style=for-the-badge&logo=fastapi&logoColor=white) ![React Frontend](https://img.shields.io/badge/React-Frontend-087ea4?style=for-the-badge&logo=react&logoColor=white) ![Docker Deployment](https://img.shields.io/badge/Docker-Deployment-2496ED?style=for-the-badge&logo=docker&logoColor=white)

[Giới thiệu](#-giới-thiệu) • [Chức năng](#-chức-năng-nổi-bật) • [Kiến trúc](#-kiến-trúc-hệ-thống) • [Cài đặt](#-cài-đặt-và-triển-khai) • [Sử dụng](#-hướng-dẫn-sử-dụng)

</div>

---

## 🎓 Giới thiệu

**SmartLearning** là hệ thống hỗ trợ đánh giá và tư vấn học tập thông minh, phát triển trong khuôn khổ đồ án tốt nghiệp trên nền tảng **Open edX**. Hệ thống khai thác dữ liệu kết quả học tập, tiến độ và bài tự luận để cung cấp nhận xét, phương pháp cải thiện và lộ trình phù hợp với từng người học.

Thay vì thay thế nền tảng đào tạo hiện có, SmartLearning mở rộng LMS, Studio và Open Response Assessment (ORA) bằng các dịch vụ AI chuyên biệt, giao diện sinh viên và công cụ hỗ trợ giảng viên.

> [!NOTE]
> AI cung cấp thông tin tham khảo và đề xuất hỗ trợ. Giảng viên vẫn là người quyết định điểm chính thức của sinh viên.

## ✨ Chức năng nổi bật

<table>
<tr><th align="left" width="50%">🎒 Sinh viên</th><th align="left" width="50%">👨‍🏫 Giảng viên</th></tr>
<tr><td valign="top">

- 📊 Đánh giá năng lực toàn khóa.
- 🔍 Phân tích điểm mạnh, hạn chế và nội dung ưu tiên.
- 🧭 Tư vấn phương pháp học và lộ trình cải thiện.
- 📝 Phân tích bài làm tự luận.
- 📅 Tạo kế hoạch học tập cá nhân.
- 🕘 Tra cứu lịch sử đánh giá.
- 💬 Chatbot hỗ trợ học tập.

</td><td valign="top">

- 📚 Quản lý khóa học trong Studio.
- 📈 Theo dõi thống kê kết quả học tập.
- 📋 Thiết lập bài tập và rubric ORA.
- 🤖 Trợ lý phân tích bài nộp tự luận.
- 🎯 Đề xuất điểm theo tiêu chí rubric.
- ✅ Kiểm tra và quyết định điểm chính thức.

</td></tr>
</table>

## 🧠 Tích hợp đa mô hình AI

| Mô hình | Nhiệm vụ | Kết quả đầu ra |
| :--- | :--- | :--- |
| 🟣 **Qwen** | Đánh giá toàn khóa và tư vấn học tập | Nhận xét năng lực, nội dung ưu tiên, phương pháp và lộ trình cải thiện |
| 🔵 **Gemini** | Phân tích ORA, hỗ trợ chấm tự luận, tạo kế hoạch học tập | Phản hồi bài làm, đề xuất điểm theo rubric, kế hoạch học tập |
| 🔷 **DeepSeek** | Chatbot thông qua n8n | Phản hồi câu hỏi hỗ trợ học tập |

### Luồng đánh giá và tư vấn

```mermaid
flowchart LR
    A["📚 Dữ liệu học tập"] --> B["Chuẩn hóa và tổng hợp"]
    B --> C["Qwen: Đánh giá toàn khóa"]
    C --> D["Qwen: Tư vấn học tập"]
    D --> E["Hiển thị kết quả"]
    C --> F[("Lịch sử SQLite")]
    D --> F
    D --> G["Gemini: Kế hoạch học tập"]
    G --> E
    classDef input fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef ai fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef result fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    class A,B input
    class C,D,G ai
    class E,F result
```

Đánh giá toàn khóa và tư vấn là hai bước xử lý riêng. Kế hoạch học tập là chức năng bổ sung, không đồng nhất với lộ trình tư vấn. Kết quả được lưu để người học có thể xem lại.

## 🏗 Kiến trúc hệ thống

```mermaid
flowchart TB
    subgraph UI["🌐 Tầng giao diện"]
        S["Sinh viên"] --> LMS["Open edX LMS"]
        T["Giảng viên"] --> CMS["Studio / ORA"]
        LMS --> MFE["SmartLearning React MFE"]
        CMS --> MFE
    end
    subgraph APP["⚙️ Tầng dịch vụ"]
        MFE --> API["SmartLearning FastAPI"]
        API --> DATA["Chuẩn hóa dữ liệu Open edX"]
        API --> DB[("SQLite")]
        CMS --> ORA["Dịch vụ ORA / Gateway"]
        LMS --> N8N["n8n Chatbot"]
    end
    subgraph AI["🤖 Tầng AI"]
        API --> Q["Qwen / Ollama"]
        API --> G["Gemini"]
        ORA --> G
        N8N --> D["DeepSeek"]
    end
    classDef front fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
    classDef service fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    classDef model fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    class S,T,LMS,CMS,MFE front
    class API,DATA,DB,ORA,N8N service
    class Q,G,D model
```

_Sơ đồ logic các thành phần, không phải sơ đồ mạng hoặc cấu hình container chính xác._

## 🛠 Công nghệ sử dụng

<div align="center">

![Open edX LMS](https://img.shields.io/badge/Open%20edX-LMS-00262b?style=for-the-badge&logo=openedx&logoColor=white) ![React UI](https://img.shields.io/badge/React-UI-087ea4?style=for-the-badge&logo=react&logoColor=white) ![Vite Build](https://img.shields.io/badge/Vite-Build-646CFF?style=for-the-badge&logo=vite&logoColor=white)

![Python Language](https://img.shields.io/badge/Python-Language-3776AB?style=for-the-badge&logo=python&logoColor=white) ![FastAPI Backend](https://img.shields.io/badge/FastAPI-Backend-009688?style=for-the-badge&logo=fastapi&logoColor=white) ![SQLite Storage](https://img.shields.io/badge/SQLite-Storage-003B57?style=for-the-badge&logo=sqlite&logoColor=white)

![Ollama Inference](https://img.shields.io/badge/Ollama-Inference-333333?style=for-the-badge&logo=ollama&logoColor=white) ![Qwen LLM](https://img.shields.io/badge/Qwen-LLM-6944d4?style=for-the-badge) ![Gemini API](https://img.shields.io/badge/Gemini-API-4285F4?style=for-the-badge&logo=googlegemini&logoColor=white) ![DeepSeek LLM](https://img.shields.io/badge/DeepSeek-LLM-4d6bfe?style=for-the-badge)

![n8n Workflow](https://img.shields.io/badge/n8n-Workflow-EA4B71?style=for-the-badge&logo=n8n&logoColor=white) ![Docker Containers](https://img.shields.io/badge/Docker-Containers-2496ED?style=for-the-badge&logo=docker&logoColor=white) ![Caddy Proxy](https://img.shields.io/badge/Caddy-Proxy-1F88C0?style=for-the-badge&logo=caddy&logoColor=white) ![Tutor Open edX](https://img.shields.io/badge/Tutor-Open%20edX-0e7490?style=for-the-badge)

</div>

| Tầng | Công nghệ và vai trò |
| --- | --- |
| Presentation | React, Vite, Open edX MFE |
| Application | Python, FastAPI, Uvicorn |
| Learning platform | Open edX LMS, Studio, ORA |
| AI services | Qwen/Ollama, Gemini, DeepSeek/n8n |
| Persistence | SQLite cho lịch sử đánh giá và kế hoạch |
| Infrastructure | Tutor, Docker, Caddy |

## 📁 Cấu trúc mã nguồn

| Đường dẫn | Nội dung |
| --- | --- |
| `app/smartlearning_ai/` | Backend FastAPI, đánh giá, tư vấn, ORA, thống kê và lịch sử |
| `app/smartlearning_frontend/` | Mã nguồn React/Vite của giao diện SmartLearning |
| `app/smartlearning_connector/` | Kết nối và chuẩn hóa dữ liệu Open edX |
| `app/smartlearning_knowledge/` | Thành phần tri thức hỗ trợ tư vấn |
| `app/smartlearning_setup/` | Script thiết lập tài khoản và khóa học; kiểm tra trước khi chạy |
| `app/smartlearning_tutor_plugin/` | Plugin tích hợp Tutor MFE |
| `deployment/authoring-auth/` | Bản vá xác thực phiên Studio |
| `deployment/tutor-plugins/` | Bản sao plugin triển khai |
| `mfe/mfe_dist/` | Các giao diện MFE đã biên dịch của bản triển khai |



```text
DoAnTotNghiep/
├── app/
│   ├── smartlearning_ai/
│   │   ├── ai_engine/
│   │   ├── services/
│   │   ├── tests/
│   │   ├── training/
│   │   ├── main.py
│   │   ├── teacher_portal.py
│   │   ├── assessment_history.py
│   │   ├── course_learning.py
│   │   └── study_plans.py
│   ├── smartlearning_frontend/
│   │   ├── src/
│   │   ├── public/
│   │   └── package.json
│   ├── smartlearning_connector/
│   ├── smartlearning_knowledge/
│   ├── smartlearning_setup/
│   └── smartlearning_tutor_plugin/
├── deployment/
│   ├── authoring-auth/
│   ├── tutor-plugins/
│   └── scripts/
├── mfe/
│   └── mfe_dist/
├── docs/
│   └── assets/
└── README.md
```

## 🚀 Cài đặt và triển khai

### 🧰 Yêu cầu môi trường

Linux hoặc WSL2, Git, Docker Engine và Compose, Tutor tương thích với Open edX, Python, Node.js, Ollama và thông tin xác thực các dịch vụ AI. Phiên bản cụ thể cần đối chiếu với tệp phụ thuộc và cấu hình triển khai.

### 1. Tải mã nguồn

```bash
git clone https://github.com/dg1501/DoAnTotNghiep.git
cd DoAnTotNghiep
```

### 2. Chuẩn bị Open edX

Cài Tutor theo [tài liệu chính thức](https://docs.tutor.edly.io/), cấu hình tên miền và plugin của dự án. Trên môi trường mới đã cấu hình đúng:

```bash
tutor local launch
```

### 3. Cấu hình SmartLearning

1. Tạo môi trường Python riêng, cài phụ thuộc từ requirements của backend.
2. Cài phụ thuộc và build frontend theo package.json và lockfile.
3. Cấu hình URL LMS, Studio, backend, OAuth2, CSRF, CORS và reverse proxy.
4. Chuẩn bị mô hình Ollama đúng với cấu hình Qwen của ứng dụng.
5. Cấu hình API key Gemini và DeepSeek bằng biến môi trường; nhập workflow n8n đã loại bỏ bí mật.
6. Khởi chạy các dịch vụ theo cấu hình triển khai và kiểm tra kết nối.

> **Trạng thái:** Mã nguồn ứng dụng đã được đồng bộ từ bản triển khai. Đây là hướng dẫn tổng thể, chưa phải quy trình cài đặt tái lập đã được kiểm thử từ repository này. Không chạy lệnh khởi tạo trên hệ thống đang hoạt động khi chưa sao lưu.

### 4. Chạy frontend từ mã nguồn

```bash
cd app/smartlearning_frontend
npm ci
npm run dev
# Build bản triển khai:
npm run build
```

Vite được cấu hình cổng 5173. Kiểm tra proxy trong `vite.config.js` để trỏ đúng backend. Đây là môi trường phát triển, không thay thế toàn bộ LMS/Studio.

### 5. Chuẩn bị backend

Từ thư mục gốc repository:

```bash
cd app/smartlearning_ai
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-test.txt
python -m pip install uvicorn
```

Các lệnh trên chỉ cài tập phụ thuộc ban đầu cho kiểm thử; `requirements-test.txt` không phải danh sách phụ thuộc production đầy đủ. Cần bổ sung các thư viện thực tế của backend trước khi chạy.

Các biến cấu hình được mã nguồn sử dụng:

| Biến | Ý nghĩa |
| --- | --- |
| `OPENEDX_URL`, `OPENEDX_INTERNAL_URL` | Địa chỉ LMS công khai và nội bộ |
| `OPENEDX_CLIENT_ID`, `OPENEDX_CLIENT_SECRET` | Thông tin OAuth2 đã đăng ký |
| `OPENEDX_REDIRECT_URI` | Callback OAuth2 |
| `SMARTLEARNING_FRONTEND_URL` | URL giao diện |
| `SMARTLEARNING_SESSION_SECRET` | Bí mật ký phiên |
| `COURSE_QWEN_ENABLED` | Bật tích hợp Qwen |
| `COURSE_QWEN_BASE_URL`, `COURSE_QWEN_MODEL` | Endpoint và tên mô hình Qwen |
| `GEMINI_API_KEY` | API key Gemini cho dịch vụ ORA |

Sau khi cài đủ phụ thuộc và cấu hình xác thực, lệnh chạy backend theo entry point hiện có:

```bash
python -m uvicorn teacher_portal:app --host 127.0.0.1 --port 8000
```

Cổng 8000 chỉ là ví dụ môi trường phát triển; chọn cổng không xung đột và cập nhật proxy tương ứng. Dịch vụ ORA, gateway, plugin Tutor, Caddy và n8n cần cấu hình riêng. Không mở trực tiếp các dịch vụ nội bộ ra Internet.

### 6. Giới hạn của bản sao hiện tại

Repository chứa mã nguồn ứng dụng và các bundle MFE, chưa phải bộ cài đặt độc lập hoàn chỉnh. Còn thiếu bản khai báo phụ thuộc production đầy đủ, cấu hình Tutor/Caddy và dịch vụ đã làm sạch, workflow n8n, mô hình Qwen và quy trình khôi phục dữ liệu. Bản vá Authoring hiện là bản vá triển khai, cần tích hợp bền vững vào quy trình build/plugin. Không tự động áp dụng cấu hình tên miền của máy cũ sang môi trường mới.



## 📖 Hướng dẫn sử dụng

### 🎒 Dành cho sinh viên

| Bước | Thao tác | Mục đích |
| :---: | --- | --- |
| 01 | Đăng nhập LMS và chọn khóa học | Truy cập nội dung học tập |
| 02 | Hoàn thành trắc nghiệm và tự luận | Tạo dữ liệu đánh giá |
| 03 | Mở đánh giá toàn khóa | Xem năng lực, điểm mạnh và hạn chế |
| 04 | Yêu cầu tư vấn học tập | Nhận phương pháp và lộ trình cải thiện |
| 05 | Tạo kế hoạch học tập | Cụ thể hóa các hoạt động cần thực hiện |
| 06 | Mở lịch sử | Xem lại kết quả đánh giá đã lưu |

### 👨‍🏫 Dành cho giảng viên

```mermaid
flowchart LR
    A["Studio"] --> B["Khóa học"]
    B --> C["Bài ORA + Rubric"]
    C --> D["Bài nộp"]
    D --> E["Gemini đề xuất"]
    E --> F["Giảng viên kiểm tra"]
    F --> G["Điểm chính thức"]
    classDef review fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef done fill:#ccfbf1,stroke:#0d9488,color:#134e4a
    class E,F review
    class G done
```

Giảng viên có thể theo dõi thống kê của khóa học, xem bài nộp, sử dụng trợ lý AI để phân tích theo rubric, sau đó kiểm tra và xác nhận điểm bằng chức năng chấm bài của Open edX.

## 🔬 Nghiên cứu mô hình Qwen

Hướng nghiên cứu của đồ án tập trung vào khả năng tổng hợp bằng chứng học tập, đánh giá năng lực và sinh tư vấn có căn cứ. Qwen được tích hợp qua Ollama; hướng nâng cấp Qwen3-4B đang được nghiên cứu, chưa được xác nhận triển khai chính thức trong bản này.

Việc đánh giá mô hình cần xem xét độ chính xác nội dung, mức độ bám sát bằng chứng, cấu trúc đầu ra, thời gian phản hồi và đánh giá của giảng viên. Loss huấn luyện hoặc kết quả kiểm tra định dạng không đủ để kết luận độ chính xác chuyên môn.

## 🧪 Kiểm thử và bảo trì

Sau khi hoàn tất cài đặt phụ thuộc, có thể kiểm tra các unit test backend:

```bash
cd app/smartlearning_ai
python -m pytest tests/unit
```

Kiểm tra frontend từ thư mục gốc repository:

```bash
cd app/smartlearning_frontend
npm ci
npm run lint
npm run build
```

Các lệnh là điểm bắt đầu kiểm thử; chưa có xác nhận toàn bộ suite chạy thành công trên môi trường clone mới.

## 🔐 Bảo mật và sao lưu

> [!IMPORTANT]
> Không đưa API key, mật khẩu, token OAuth2, file .env thật hoặc dữ liệu cá nhân lên repository. Giữ repository ở chế độ Private cho đến khi hoàn tất kiểm tra dữ liệu mẫu, file backup và cấu hình. Không sử dụng điểm AI thay cho quyết định của giảng viên.

Mã nguồn, cấu hình bí mật, dữ liệu Open edX, SQLite, workflow n8n và trọng số mô hình cần được quản lý và sao lưu phù hợp với từng loại tài nguyên.

## 📚 Tài liệu tham khảo

| Tài liệu | Liên kết |
| --- | --- |
| Open edX | [Documentation](https://docs.openedx.org/) |
| Tutor | [Documentation](https://docs.tutor.edly.io/) |
| ORA | [edx-ora2](https://github.com/openedx/edx-ora2) |
| FastAPI | [Documentation](https://fastapi.tiangolo.com/) |
| Qwen | [GitHub](https://github.com/QwenLM) |
| Ollama | [Documentation](https://ollama.com/) |
| Gemini | [API Documentation](https://ai.google.dev/gemini-api/docs) |
| n8n | [Documentation](https://docs.n8n.io/) |

---

<div align="center">

### 🎓 Nguyễn Đức Dương

**Đồ án tốt nghiệp — SmartLearning**

<sub>Ứng dụng trí tuệ nhân tạo để hỗ trợ đánh giá và cá nhân hóa học tập trên Open edX.</sub>

[↑ Về đầu trang](#)

</div>
