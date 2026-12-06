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

> **Trạng thái:** Mã nguồn đang được đồng bộ từ bản triển khai. Đây là hướng dẫn tổng thể, chưa phải quy trình cài đặt tái lập đã được kiểm thử từ repository này. Không chạy lệnh khởi tạo trên hệ thống đang hoạt động khi chưa sao lưu.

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
