# SmartLearning

> Hệ thống đánh giá và tư vấn học tập thông minh tích hợp Open edX.

## Giới thiệu

SmartLearning là đồ án tốt nghiệp ứng dụng AI nhằm phân tích kết quả học tập, đánh giá năng lực và hỗ trợ cá nhân hóa quá trình học trên nền tảng Open edX.

## Chức năng chính

- **Sinh viên:** đánh giá toàn khóa, tư vấn phương pháp và lộ trình học tập, phân tích bài tự luận, tạo kế hoạch học tập và xem lịch sử.
- **Giảng viên:** quản lý khóa học, thống kê kết quả học tập và hỗ trợ chấm bài tự luận theo rubric.
- **Chatbot:** giải đáp thắc mắc học tập.

## Kiến trúc

```mermaid
flowchart TD
    SV[Sinh viên] --> LMS[Open edX LMS]
    GV[Giảng viên] --> CMS[Open edX Studio / ORA]
    LMS --> API[SmartLearning FastAPI]
    CMS --> API
    API --> Q[Qwen / Ollama]
    API --> G[Gemini]
    API --> DB[(SQLite)]
    LMS --> N[n8n]
    N --> D[DeepSeek]
```

| Công nghệ | Vai trò |
| --- | --- |
| Open edX, React MFE | Nền tảng học tập và giao diện |
| Python, FastAPI | Dịch vụ xử lý và tích hợp AI |
| Qwen, Ollama | Đánh giá toàn khóa và tư vấn học tập |
| Gemini | Phân tích ORA, hỗ trợ chấm tự luận và tạo kế hoạch học tập |
| DeepSeek, n8n | Chatbot học tập |
| SQLite | Lịch sử đánh giá và kế hoạch học tập |
| Tutor, Docker, Caddy | Triển khai hệ thống |

AI chỉ hỗ trợ đánh giá; giảng viên quyết định điểm chính thức. Qwen3-4B đang được nghiên cứu nâng cấp, chưa được xác nhận triển khai chính thức.

## Cấu trúc mã nguồn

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

## Cài đặt

### Yêu cầu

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

## Sử dụng

### Sinh viên

1. Đăng nhập LMS và tham gia khóa học.
2. Hoàn thành các bài tập và bài tự luận.
3. Xem đánh giá năng lực toàn khóa và kiến thức cần ưu tiên.
4. Nhận tư vấn, tạo kế hoạch học tập và xem lại lịch sử.

### Giảng viên

1. Đăng nhập Studio để tạo và quản lý khóa học.
2. Xây dựng bài tập và rubric ORA.
3. Theo dõi thống kê sinh viên.
4. Sử dụng trợ lý AI để phân tích bài nộp và xem đề xuất điểm.
5. Kiểm tra kết quả trước khi xác nhận điểm chính thức.

## Bảo mật và sao lưu

Không đưa API key, mật khẩu, token, file .env thật, cơ sở dữ liệu sinh viên, Docker volumes hoặc trọng số mô hình lên GitHub. Sao lưu riêng dữ liệu và cấu hình bí mật để phục vụ khôi phục hệ thống.

## Tài liệu tham khảo

[Open edX](https://docs.openedx.org/) · [Tutor](https://docs.tutor.edly.io/) · [FastAPI](https://fastapi.tiangolo.com/) · [Ollama](https://ollama.com/) · [Gemini](https://ai.google.dev/gemini-api/docs) · [n8n](https://docs.n8n.io/)

## Tác giả

Nguyễn Đức Dương — Đồ án tốt nghiệp.
