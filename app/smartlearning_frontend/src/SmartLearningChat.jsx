
import { useEffect, useRef, useState } from "react";
import "./SmartLearningChat.css";

export default function SmartLearningChat({
  courseId,
  courseName,
  assessment,
}) {
  const assessmentContextId = assessment?.assessment_context_id;
  const [open, setOpen] = useState(false);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [remaining, setRemaining] = useState(null);

  const chatEndRef = useRef(null);
  const requestController = useRef(null);
  const sendingRef = useRef(false);
  const messageIdRef = useRef(0);

  // Moi khoa hoc hoac ban danh gia la mot ngu canh rieng.
  useEffect(() => {
    requestController.current?.abort();
    requestController.current = null;
    sendingRef.current = false;

    setOpen(false);
    setQuestion("");
    setMessages([]);
    setError("");
    setRemaining(null);
    setLoading(false);

    return () => {
      requestController.current?.abort();
    };
  }, [
    courseId,
    assessmentContextId,
    assessment?.assessment,
    assessment?.learning_path,
  ]);

  useEffect(() => {
    if (open) {
      chatEndRef.current?.scrollIntoView({
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
        block: "end",
      });
    }
  }, [messages, open, loading, error]);

  const suggestions = [
    "Vì sao AI đánh giá kết quả học tập của em như vậy?",
    "Em nên bắt đầu lộ trình học từ đâu?",
    "Em có 30 phút mỗi ngày, nên học thế nào?",
    "Em cần cải thiện những kiến thức nào?",
  ];

  async function sendQuestion(event) {
    event.preventDefault();

    const text = question.trim();

    if (
      !text ||
      !courseId ||
      !assessmentContextId ||
      loading ||
      sendingRef.current
    ) {
      return;
    }

    sendingRef.current = true;

    const controller = new AbortController();
    requestController.current = controller;

    const messageId = ++messageIdRef.current;

    setError("");
    setQuestion("");
    setLoading(true);

    setMessages((previous) => [
      ...previous,
      {
        id: messageId,
        role: "student",
        text,
      },
    ]);

    try {
      const response = await fetch(
        "/api/me/assistant/ask",
        {
          method: "POST",
          credentials: "same-origin",
          cache: "no-store",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            course_id: courseId,
            assessment_context_id: assessmentContextId,
            scope: assessment.scope,
            chapter_id: assessment.chapter_id ?? null,
            question: text,
          }),
          signal: controller.signal,
        }
      );

      const contentType =
        response.headers.get("content-type") || "";

      let result;

      if (contentType.includes("application/json")) {
        result = await response.json();
      } else {
        result = {
          detail:
            `Máy chủ trả về HTTP ${response.status} ` +
            "nhưng không có dữ liệu JSON.",
        };
      }

      if (!response.ok) {
        throw new Error(
          typeof result.detail === "string"
            ? result.detail
            : result.detail?.message || `Lỗi HTTP ${response.status}`
        );
      }

      if (
        !result ||
        typeof result.answer !== "string" ||
        !result.answer.trim()
      ) {
        throw new Error(
          "Trợ lý không trả về nội dung answer hợp lệ."
        );
      }

      if (controller.signal.aborted) {
        return;
      }

      setMessages((previous) => [
        ...previous,
        {
          id: ++messageIdRef.current,
          role: "assistant",
          text: result.answer.trim(),
        },
      ]);

      setRemaining(
        typeof result.remaining === "number"
          ? result.remaining
          : null
      );
    } catch (err) {
      if (
        controller.signal.aborted ||
        err.name === "AbortError"
      ) {
        return;
      }

      // Gui that bai: xoa tin nhan chua duoc tra loi.
      // Dua cau hoi ve o nhap de co the thu lai,
      // khong tao hai bong chat trung nhau.
      setMessages((previous) =>
        previous.filter(
          (message) => message.id !== messageId
        )
      );

      setQuestion(text);

      setError(
        err instanceof Error
          ? err.message
          : "Không thể kết nối trợ lý AI."
      );
    } finally {
      if (requestController.current === controller) {
        requestController.current = null;
        sendingRef.current = false;
        setLoading(false);
      }
    }
  }

  // Chi hien thi khi da co danh gia AI.
  if (!assessment || !courseId) {
    return null;
  }

  const contextError = !assessmentContextId
    ? "Hãy tạo lại đánh giá AI cho phạm vi đang chọn để tiếp tục hỏi trợ lý."
    : error;

  function closeChat() {
    setOpen(false);
    document.getElementById("smart-learning-chat-toggle")?.focus();
  }

  return (
    <div className="smart-chat-root">
      {open && (
        <section
          id="smart-learning-chat" className="smart-chat-window"
          aria-label="Trợ lý AI SmartLearning"
          onKeyDown={event => {
            if (event.key === "Escape") closeChat();
          }}
        >
          <header className="smart-chat-header">
            <div className="smart-chat-heading">
              <span className="smart-chat-avatar">
                ✦
              </span>

              <div>
                <strong>
                  Trợ lý AI SmartLearning
                </strong>
                <small>
                  Giải đáp đánh giá & lộ trình
                </small>
              </div>
            </div>

            <button
              type="button"
              className="smart-chat-close"
              onClick={closeChat}
              aria-label="Đóng trợ lý"
            >
              ×
            </button>
          </header>

          <div className="smart-chat-course">
            Khóa học:{" "}
            <strong>
              {courseName || "Khóa học đang chọn"}
            </strong>
          </div>

          <div
            className="smart-chat-messages"
            role="log"
            aria-live="polite"
          >
            <div className="smart-chat-message assistant">
              Xin chào! Tôi có thể giúp bạn hiểu
              rõ hơn kết quả đánh giá và lộ trình
              học tập vừa được đề xuất.
              {" "}
              Bạn muốn hỏi điều gì?
            </div>

            {messages.map((message) => (
              <div
                key={message.id}
                className={
                  "smart-chat-message " +
                  (message.role === "student"
                    ? "student"
                    : "assistant")
                }
              >
                {message.text}
              </div>
            ))}

            {loading && (
              <div className="smart-chat-message assistant">
                Đang nhận câu trả lời từ trợ lý…
              </div>
            )}

            <div ref={chatEndRef} />
          </div>

          {assessmentContextId && messages.length === 0 && !loading && (
            <div className="smart-chat-suggestions">
              {suggestions.map((item) => (
                <button
                  key={item}
                  type="button"
                  disabled={loading}
                  onClick={() => {
                    setQuestion(item);
                    setError("");
                  }}
                >
                  {item}
                </button>
              ))}
            </div>
          )}

          {contextError && (
            <div
              className="smart-chat-error"
              role="alert"
            >
              {contextError}
            </div>
          )}

          {remaining !== null && (
            <div className="smart-chat-remaining">
              Còn {remaining} câu hỏi trong giờ này
            </div>
          )}

          <form
            className="smart-chat-form"
            onSubmit={sendQuestion}
          >
            <input
              type="text"
              value={question}
              maxLength={800}
              disabled={loading || !assessmentContextId}
              onChange={(event) =>
                setQuestion(event.target.value)
              }
              placeholder="Hỏi về đánh giá, lộ trình..."
              aria-label="Nhập câu hỏi cho trợ lý AI"
            />

            <button
              type="submit"
              disabled={!assessmentContextId || !question.trim() || loading}
            >
              {loading ? "Đang gửi" : "Gửi"}
            </button>
          </form>
        </section>
      )}

      <button
        type="button"
        id="smart-learning-chat-toggle" className="smart-chat-toggle"
        onClick={() => setOpen(!open)}
        aria-expanded={open} aria-controls={open ? "smart-learning-chat" : undefined}
      >
        <span className="smart-chat-toggle-icon">
          {open ? "×" : "✦"}
        </span>

        {open ? "Thu gọn trợ lý" : "Hỏi trợ lý AI"}
      </button>
    </div>
  );
}
