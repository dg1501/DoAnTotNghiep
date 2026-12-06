import StudentProgress from "./StudentProgress";

import { Fragment, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";


const dateFormatter = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
});

const groupFormatter = new Intl.DateTimeFormat("en-US", {
  timeZone: "Asia/Ho_Chi_Minh",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  hourCycle: "h23",
});

function dateVN(value) {
  if (!value) return "Không rõ thời gian";
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Không rõ thời gian";
  }

  return dateFormatter.format(date);
}

function number(value) {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value.toFixed(1)}%`
    : "Chưa có điểm";
}

function getScopeLabel(row) {
  if (row.scope === "chapter") {
    return row.chapter_name || "Đánh giá theo chương";
  }

  return "Đánh giá toàn khóa học";
}

function getTimeGroup(value, period) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Không rõ thời gian";
  }

  const parts = Object.fromEntries(
    groupFormatter
      .formatToParts(date)
      .map((part) => [part.type, part.value])
  );

  if (period === "hour") {
    return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:00`;
  }

  if (period === "day") {
    return `${parts.year}-${parts.month}-${parts.day}`;
  }

  if (period === "month") {
    return `${parts.year}-${parts.month}`;
  }

  return parts.year;
}

function HistoryText({ title, value }) {
  const paragraphs = typeof value === "string" ? value.split(/\r?\n[ \t]*\r?\n/).filter(text => text.trim()) : [];
  return <section className="history-reading">
    <h4>{title}</h4>
    {paragraphs.length ? paragraphs.map((text, index) => {
      const separator = text.indexOf(" — ");
      if (separator <= 0 || separator > 300) return <p key={index}>{text}</p>;
      return <details key={index}><summary>{text.slice(0, separator)}</summary>
        <p>{text.slice(separator + 3)}</p>
      </details>;
    }) : <p>Bản ghi này chưa có nội dung.</p>}
  </section>;
}

function HistoryDetail({ detail, onClose }) {
  return <div className="history-detail history-snapshot">
    <header><div><h3>{getScopeLabel(detail)}</h3>
      <p>{dateVN(detail.created_at)}{detail.model_name ? ` · ${detail.model_name}` : ""}</p></div>
      <button type="button" className="secondary-button" onClick={onClose}>Đóng chi tiết</button>
    </header>
    <dl><div><dt>Điểm Open edX ghi trong bản này</dt><dd>{number(detail.score_percent)}</dd></div>
      <div><dt>Bài có điểm</dt><dd>{detail.attempted_questions ?? "—"} / {detail.total_questions ?? "—"}</dd></div></dl>
    <p>Nhận xét AI phản ánh dữ liệu tại thời điểm đánh giá. Mở từng bài để đọc nội dung đã lưu.</p>
    <div className="history-reading-grid">
      <HistoryText title="Nhận xét AI" value={detail.assessment} />
      <HistoryText title="Việc cần làm tiếp theo" value={detail.learning_path} />
    </div>
  </div>;
}

export default function HistoryPanel({
  courseId,
  refreshKey,
  onOpenPlan,
  active,
}) {
  const [items, setItems] = useState([]);
  const [period, setPeriod] = useState("day");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState(null);
  const [pendingDetailId, setPendingDetailId] = useState(null);
  const activeDetail = useRef(null);

  useLayoutEffect(() => () => {
    const pending = activeDetail.current;
    activeDetail.current = null;
    pending?.controller.abort();
  }, [courseId, refreshKey]);

  useEffect(() => {
    if (!courseId) {
      setItems([]);
      setDetail(null);
      setPendingDetailId(null);
      setError("");
      setLoading(false);
      return undefined;
    }

    let active = true;
    const controller = new AbortController();

    const query = new URLSearchParams({
      course_id: courseId,
      scope: "course",
      limit: "300",
    });

    setLoading(true);
    setError("");
    setDetail(null);
    setPendingDetailId(null);
    setItems([]);

    fetch(`/api/me/assessment-history?${query.toString()}`, {
      credentials: "same-origin",
      cache: "no-store",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          const data = await response
            .json()
            .catch(() => ({}));

          throw new Error(
            data.detail || `HTTP ${response.status}`
          );
        }

        return response.json();
      })
      .then((data) => {
        if (active) {
          setItems(
            Array.isArray(data.items) ? data.items : []
          );
        }
      })
      .catch((err) => {
        if (active && err.name !== "AbortError") {
          setError(err.message);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
      controller.abort();
    };
  }, [courseId, refreshKey]);

  async function showDetail(id) {
    if (!courseId) return;

    const previous = activeDetail.current;
    const request = { courseId, id, controller: new AbortController() };
    activeDetail.current = request;
    previous?.controller.abort();
    const { signal } = request.controller;
    const isCurrent = () => activeDetail.current === request && !signal.aborted;

    setError("");
    setDetail(null);
    setPendingDetailId(id);

    try {
      const response = await fetch(
        `/api/me/assessment-history/${request.id}`,
        {
          credentials: "same-origin",
          cache: "no-store",
          signal,
        }
      );

      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || `HTTP ${response.status}`);
      }

      const data = await response.json();
      if (!isCurrent()) return;
      if (data.course_id !== request.courseId) {
        throw new Error("Bản đánh giá không thuộc khóa học đang chọn.");
      }
      if (data.id !== request.id) {
        throw new Error("Bản đánh giá không khớp với bản ghi đang chọn.");
      }

      setDetail(data);
    } catch (err) {
      if (isCurrent() && err.name !== "AbortError") {
        setError(err.message);
      }
    } finally {
      if (isCurrent()) {
        activeDetail.current = null;
        setPendingDetailId(null);
      }
    }
  }

  const grouped = useMemo(() => {
    const groups = new Map();

    for (const row of [...items].reverse()) {
      const key = getTimeGroup(
        row.created_at,
        period
      );

      const previous = groups.get(key) || {
        key,
        count: 0,
        sum: 0,
        scored: 0,
      };

      previous.count += 1;

      if (
        typeof row.score_percent === "number" &&
        Number.isFinite(row.score_percent)
      ) {
        previous.sum += row.score_percent;
        previous.scored += 1;
      }

      groups.set(key, previous);
    }

    return [...groups.values()]
      .slice(-18)
      .map((group) => ({
        ...group,
        score: group.scored
          ? group.sum / group.scored
          : null,
      }));
  }, [items, period]);

  return (
    <section
      className="surface history-panel"
      aria-label="Lịch sử đánh giá và tiến trình học tập"
    >
      <h2 style={{ marginTop: 0, color: "#173b72" }}>
        Lịch sử đánh giá &amp; Tiến trình học tập
      </h2>

      <p style={{ color: "#64748b" }}>
        Tất cả các lần đánh giá AI của khóa học đã chọn,
        bao gồm đánh giá toàn khóa học và đánh giá theo
        từng chương. Lịch sử không phụ thuộc vào phạm vi
        đánh giá mới đang chọn.
      </p>

      <div className="history-controls" role="group" aria-label="Nhóm lịch sử theo thời gian">
        {[
          ["hour", "Giờ"],
          ["day", "Ngày"],
          ["month", "Tháng"],
          ["year", "Năm"],
        ].map(([key, label]) => (
          <button key={key} type="button" className="secondary-button"
            aria-pressed={period === key} onClick={() => setPeriod(key)}>
            {label}
          </button>
        ))}
      </div>

      {!courseId && (
        <p>
          Chọn khóa học để xem lịch sử đánh giá AI.
        </p>
      )}

      {loading && (
        <p>Đang tải toàn bộ lịch sử khóa học...</p>
      )}

      {error && (
        <div
          className="error-message"
          role="alert"
        >
          {error}
        </div>
      )}

      {courseId &&
        !loading &&
        items.length === 0 &&
        !error && (
          <p>
            Chưa có lịch sử đánh giá AI nào
            trong khóa học này.
          </p>
        )}

      <StudentProgress key={courseId} items={items.filter(row => row.course_id === courseId)}
        loading={loading} error={error} active={active} onOpenPlan={onOpenPlan} />

      {grouped.length > 0 && <p className="notice">Biểu đồ lịch sử theo kỳ gộp các phạm vi. Dùng mục so sánh phía trên để kiểm tra tính tương đương của hai bản ghi.</p>}
      {grouped.length > 0 && (
        <div className="history-chart"
          style={{
            display: "flex",
            alignItems: "flex-end",
            gap: 10,
            overflowX: "auto",
            minHeight: 190,
            paddingBottom: 12,
            borderBottom: "1px solid #e2e8f0",
          }}
        >
          {grouped.map((group) => (
            <div
              key={group.key}
              title={`${group.key} • ${group.count} lần đánh giá • ${number(group.score)}`}
              style={{
                minWidth: 65,
                flex: "1 0 65px",
                maxWidth: 100,
                textAlign: "center",
                fontSize: 12,
                color: "#475569",
              }}
            >
              <div
                style={{
                  height: 130,
                  display: "flex",
                  alignItems: "flex-end",
                  justifyContent: "center",
                  background: "#f1f5f9",
                  borderRadius: 7,
                }}
              >
                <div
                  style={{
                    width: "65%",
                    height: `${Math.max(
                      2,
                      Math.min(100, group.score ?? 0)
                    )}%`,
                    background:
                      group.score == null
                        ? "#cbd5e1"
                        : "linear-gradient(180deg, #7657dc, #3461d9)",
                    borderRadius: "6px 6px 0 0",
                  }}
                />
              </div>

              <strong
                style={{
                  display: "block",
                  marginTop: 5,
                }}
              >
                {number(group.score)}
              </strong>

              <span>{group.key}</span>

              <span style={{ display: "block" }}>
                {group.count} lần
              </span>
            </div>
          ))}
        </div>
      )}

      {items.length > 0 && (
        <div style={{ marginTop: 20 }}>
          <h3 style={{ color: "#173b72" }}>
            Các lần AI đánh giá
            {" "}({items.length} bản ghi gần nhất)
          </h3>

          <div
            style={{
              maxHeight: 360,
              overflowY: "auto",
              display: "grid",
              gap: 10,
            }}
          >
            {items.map((row) => (
              <Fragment key={row.id}>
              <div
                key={row.id} className="history-row"
                style={{
                  padding: 14,
                  border: "1px solid #e2e8f0",
                  borderRadius: 10,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: 15,
                  flexWrap: "wrap",
                }}
              >
                <div>
                  <strong>
                    {dateVN(row.created_at)}
                  </strong>

                  <div
                    style={{
                      marginTop: 6,
                      fontSize: 13,
                      color: "#173b72",
                      fontWeight: 600,
                    }}
                  >
                    {getScopeLabel(row)}
                  </div>

                  <div
                    style={{
                      fontSize: 13,
                      color: "#64748b",
                      marginTop: 4,
                    }}
                  >
                    {row.attempted_questions}/
                    {row.total_questions} bài có điểm
                    {" · "}
                    {number(row.score_percent)}
                  </div>

                  <div
                    style={{
                      marginTop: 4,
                      fontSize: 12,
                      color: row.data_changed
                        ? "#166534"
                        : "#64748b",
                    }}
                  >
                    {row.data_changed
                      ? "Dữ liệu đã thay đổi hoặc là bản đánh giá đầu tiên"
                      : "Dữ liệu học tập không thay đổi so với lần đánh giá trước cùng phạm vi"}
                  </div>
                </div>

                <button
                  type="button"
                  className="secondary-button" onClick={() => showDetail(row.id)}
                  disabled={pendingDetailId === row.id || detail?.id === row.id}
                  aria-expanded={detail?.id === row.id}
                  style={{
                    padding: "9px 14px",
                    borderRadius: 8,
                    border: "1px solid #93a8ca",
                    color: "#173b72",
                    background: "white",
                    cursor: "pointer",
                  }}
                >
                  {pendingDetailId === row.id ? "Đang tải…" : detail?.id === row.id ? "Đang mở chi tiết" : "Xem chi tiết"}
                </button>
              </div>
              {detail?.id === row.id && detail.course_id === courseId &&
                <HistoryDetail detail={detail} onClose={() => setDetail(null)} />}
              </Fragment>
            ))}
          </div>
        </div>
      )}

    </section>
  );
}
