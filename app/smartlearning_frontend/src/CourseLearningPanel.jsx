import { useState } from "react";
import "./CourseLearningPanel.css";

const when = value => value ? new Date(value).toLocaleString("vi-VN") : "Chưa có lần đánh giá";
const list = (items, fallback) => items?.length ? items : <li className="cl-muted">{fallback}</li>;

function Icon({ name }) {
  const paths = { chart: "M3 3v18h18M7 14l4-4 4 3 6-8", compass: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zm4-14-2.5 6.5L7 17l2.5-6.5L16 8z",
    book: "M4 5h6l2 2 2-2h6v14h-6l-2 2-2-2H4zM12 7v14", repeat: "M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3",
    practice: "M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4z", check: "M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>;
}

export default function CourseLearningPanel({ mode, courseName, result, advice, loading, adviceLoading, error,
  onRefresh, onAdvice, onMakePlan, stale = false }) {
  const isAdvice = mode === "advice";
  const competency = result?.competency;
  const scores = competency?.chapter_scores ?? [];
  const [openChapter, setOpenChapter] = useState(null);
  const chapters = new Map((competency?.chapters ?? []).map(chapter => [chapter.chapter_id, chapter]));
  const color = score => score == null ? "no-data" : score >= 8 ? "good" : score >= 6.5 ? "fair" : score >= 5 ? "reinforce" : "priority";

  if (isAdvice && (!competency || stale)) return <section className="surface course-learning-panel cl-gate">
    <span className="cl-kicker">TƯ VẤN CÁ NHÂN HÓA · TOÀN KHÓA</span><h2>Phương pháp học dành cho bạn</h2>
    <p>{stale ? "Dữ liệu học tập đã thay đổi. Cập nhật đánh giá năng lực để nhận tư vấn phù hợp." : "Hoàn thành đánh giá năng lực toàn khóa trước để nhận tư vấn từ dữ liệu học tập của bạn."}</p>
    <button className="ai-button" type="button" onClick={onRefresh} disabled={loading}>{loading ? "Đang cập nhật…" : "Đi tới đánh giá năng lực →"}</button>
  </section>;

  return <section className="course-learning-panel" aria-labelledby="course-learning-title">
    <header className="cl-heading">
      <div><span className="cl-kicker">{isAdvice ? "TƯ VẤN CÁ NHÂN HÓA · TOÀN KHÓA" : "HỒ SƠ NĂNG LỰC · TOÀN KHÓA"}</span>
        <h2 id="course-learning-title">{isAdvice ? "Phương pháp học dành cho bạn" : "Đánh giá năng lực học tập"}</h2>
        <p>{courseName}</p>{!isAdvice && <small>Đánh giá gần nhất · {when(result?.evaluated_at)}</small>}{isAdvice && advice && <small>Tư vấn gần nhất · {when(advice.evaluated_at)}</small>}</div>
      <div className="cl-heading-tools"><span className="cl-heading-icon"><Icon name={isAdvice ? "compass" : "chart"} /></span>
        {!isAdvice && competency && <button type="button" className="cl-refresh" onClick={onRefresh} disabled={loading}>
          {loading ? "Đang cập nhật…" : "Cập nhật đánh giá"}</button>}</div>
    </header>
    {stale && <p className="cl-banner">Dữ liệu khóa học đã thay đổi sau đánh giá. Hãy cập nhật trước khi dùng kết quả này.</p>}
    {error && <p role="alert" className="error-message">{error}</p>}
    {isAdvice ? <>
      {!advice && <div className="cl-empty"><p>Đánh giá đã sẵn sàng. Tạo tư vấn cá nhân hóa dựa trên kết quả toàn khóa.</p>
        <button className="ai-button" type="button" onClick={onAdvice} disabled={adviceLoading || stale}>{adviceLoading ? "Đang xây dựng lộ trình…" : "Nhận tư vấn học tập →"}</button></div>}
      {advice && <>
        <section className="cl-direction"><strong>Định hướng học tập</strong><p>{advice.direction}</p></section>
        <div className="cl-method-grid">{[["book", "Cách học", advice.methods?.how_to_learn], ["repeat", "Cách ôn tập", advice.methods?.how_to_review], ["practice", "Cách luyện tập", advice.methods?.how_to_practice], ["check", "Cách tự kiểm tra", advice.methods?.how_to_check]].map(([icon, title, body]) => <article className={`cl-method cl-${icon}`} key={title}>
          <Icon name={icon} /><strong>{title}</strong><p>{body}</p></article>)}</div>
        <section className="cl-roadmap"><h3>Lộ trình cải thiện đề xuất</h3><ol>{advice.roadmap?.map((phase, index) => <li className="cl-phase" key={phase.id}>
          <span className="cl-phase-number">{index + 1}</span><div className="cl-phase-body"><h4>{phase.title}</h4>
            <strong>{phase.topic}</strong><small>{phase.duration}</small><ul>{phase.activities?.map((activity, i) => <li key={i}>{activity}</li>)}</ul>
            <div className="cl-goal"><b>Mục tiêu cần đạt</b><p>{phase.goal}</p><b>Tiêu chí tự kiểm tra</b><p>{phase.success_criteria}</p></div>
          </div></li>)}</ol></section>
        <button className="cl-primary" type="button" onClick={() => onMakePlan(advice)}>Chuyển thành kế hoạch học tập →</button>
      </>}
    </> : <>
      {!competency && <div className="cl-empty"><p>{loading ? "Đang tổng hợp dữ liệu học tập mới nhất của toàn khóa…" : "Chưa có đánh giá năng lực theo cấu trúc mới."}</p>
        <button className="ai-button" type="button" onClick={onRefresh} disabled={loading}>{loading ? "Đang phân tích…" : result ? "Cập nhật đánh giá" : "Đánh giá năng lực"}</button></div>}
      {competency && <>
        <section className="cl-overview"><span className="cl-conclusion">{competency.conclusion}</span><p>{competency.overview}</p>
          <div className="cl-metrics"><div><strong>{competency.metrics?.average_score == null ? "—" : `${competency.metrics.average_score}/10`}</strong><span>Điểm bài đã chấm</span></div>
            <div><strong>{competency.metrics?.chapters_with_data ?? 0}/{competency.metrics?.chapter_count ?? scores.length}</strong><span>Chương có dữ liệu</span></div>
            <div><strong className="cl-orange">{competency.metrics?.chapters_to_prioritize ?? 0}</strong><span>Chương cần ưu tiên</span></div></div>
        </section>
        <section className="cl-chart"><h3>Kết quả học tập theo từng chương</h3><p>Điểm trên các bài đã chấm, quy đổi về thang 10. Mốc tham khảo: tốt ≥ 8; khá 6,5–7,9; củng cố 5–6,4; ưu tiên &lt; 5.</p>
          {scores.map(row => { const group = color(row.score); const detail = chapters.get(row.chapter_id); return <div className="cl-score-row" key={row.chapter_id}>
            <button type="button" className="cl-score-label" aria-expanded={openChapter === row.chapter_id} onClick={() => setOpenChapter(openChapter === row.chapter_id ? null : row.chapter_id)}>
              <span>{row.chapter_name}</span><b>{row.score == null ? "Chưa có dữ liệu" : `${Number(row.score).toFixed(1)}/10`}</b></button>
            <div className="cl-track" aria-label={row.score == null ? "Chưa có dữ liệu điểm" : `Điểm ${row.score} trên 10`}>
              {row.score != null && <span className={`cl-bar ${group}`} style={{ width: `${Math.min(100, Math.max(0, row.score * 10))}%` }} />}</div>
            <small>{row.graded}/{row.total} bài có điểm</small>
            {openChapter === row.chapter_id && detail && <div className="cl-chapter-detail"><p>{detail.overview}</p>
              <div><b>Đã làm tốt</b><ul>{list(detail.strengths, "Chưa có bằng chứng đủ để xác định.")}</ul></div>
              <div><b>Còn hạn chế</b><ul>{list(detail.limitations, "Chưa có bằng chứng đủ để xác định.")}</ul></div>
              {!!detail.focus?.length && <div><b>Nội dung cần củng cố</b><ul>{detail.focus.map((x, i) => <li key={i}>{x}</li>)}</ul></div>}
              {!!detail.evidence?.length && <small>Căn cứ: {detail.evidence.join(" · ")}</small>}{detail.limits && <small>Giới hạn đánh giá: {detail.limits}</small>}</div>}
          </div>; })}
          <div className="cl-legend"><span><i className="good"/>Kết quả tốt</span><span><i className="fair"/>Khá</span><span><i className="reinforce"/>Cần củng cố</span><span><i className="priority"/>Cần ưu tiên</span><span><i className="no-data"/>Chưa có dữ liệu</span></div>
        </section>
        <div className="cl-strengths"><article><h3>✓ Ưu điểm</h3><ul>{list(competency.strengths, "Chưa có nhận định đủ bằng chứng.")}</ul></article>
          <article><h3>◎ Hạn chế</h3><ul>{list(competency.limitations, "Chưa có nhận định đủ bằng chứng.")}</ul></article></div>
        <section className="cl-priorities"><h3>Kiến thức cần ưu tiên cải thiện</h3>{competency.priorities?.length ? <ol>{competency.priorities.map((item, index) => <li key={`${item.chapter_id}-${index}`}><b>{index + 1}</b><div><strong>{item.topic}</strong><small>{scores.find(x => x.chapter_id === item.chapter_id)?.chapter_name || item.chapter_id}</small><p>{item.reason}</p></div></li>)}</ol> : <p>Chưa xác định nội dung cần ưu tiên từ dữ liệu hiện có.</p>}</section>
        {!!competency.limits?.length && <p className="cl-limit">Giới hạn đánh giá: {competency.limits.join(" · ")}</p>}
        <button className="cl-primary" disabled={stale} type="button" onClick={onAdvice}>Nhận tư vấn cải thiện năng lực →</button>
      </>}
    </>}
  </section>;
}
