import { useEffect, useMemo, useState } from "react";
import { compareSnapshots, snapshotScore, snapshotTime } from "./snapshotComparison.mjs";

const scopeLabel = row => row.scope === "chapter" ? row.chapter_name || row.chapter_id || "Chương chưa rõ" : "Toàn khóa";
const when = row => Number.isFinite(snapshotTime(row)) ? new Date(snapshotTime(row)).toLocaleString("vi-VN") : "Ngày không hợp lệ";
const scoreLabel = row => snapshotScore(row) === null ? "Thiếu dữ liệu điểm" : snapshotScore(row) + "%";

export default function StudentProgress({ items, loading, error, active, onOpenPlan }) {
  const [oldId, setOldId] = useState("");
  const [newId, setNewId] = useState("");
  const [related, setRelated] = useState(null);
  const records = useMemo(() => [...items].sort((a, b) =>
    (Number.isFinite(snapshotTime(b)) ? snapshotTime(b) : -Infinity) -
    (Number.isFinite(snapshotTime(a)) ? snapshotTime(a) : -Infinity)), [items]);
  const newest = records.find(row => Number.isFinite(snapshotTime(row)));
  const recent = records.find(row => String(row.id) === newId) || newest || records[0];
  const older = records.find(row => String(row.id) === oldId) ||
    records.find(row => row.id !== recent?.id && row.scope === recent?.scope && row.chapter_id === recent?.chapter_id);
  const comparison = compareSnapshots(older, recent);
  const points = records.filter(row => snapshotScore(row) !== null && Number.isFinite(snapshotTime(row))).slice(0, 20);
  const start = snapshotTime(points.at(-1));
  const end = snapshotTime(points[0]);
  const target = recent && { course_id: recent.course_id, scope: recent.scope, chapter_id: recent.chapter_id };
  const query = target ? new URLSearchParams({
    course_id: target.course_id, scope: target.scope,
    ...(target.scope === "chapter" && { chapter_id: target.chapter_id }),
  }).toString() : "";
  const sourceId = recent?.id;

  useEffect(() => {
    if (!active || !query || !sourceId || loading || error) return;
    const controller = new AbortController();
    fetch("/api/me/study-plans?" + query, { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error("Không thể tải kế hoạch liên quan.");
        const data = await response.json();
        if (!controller.signal.aborted) setRelated({ query, sourceId, items: data.items.filter(plan => plan.history_id === sourceId) });
      }).catch(err => {
        if (!controller.signal.aborted) setRelated({ query, sourceId, error: err.message });
      });
    return () => controller.abort();
  }, [query, sourceId, loading, error, active]);

  return <section className="student-progress" aria-labelledby="student-progress-title">
    <h2 id="student-progress-title">Sự tiến bộ của tôi</h2>
    <p>Tỷ lệ điểm tổng hợp từ kết quả học tập được lưu tại thời điểm đánh giá. Đây là dữ liệu lịch sử, tách riêng với nhận xét AI ORA và tiến độ checklist.</p>
    {loading ? <p role="status">Đang tải lịch sử…</p> : error ? <p role="alert">Không thể phân tích lịch sử lúc này.</p> :
      !records.length ? <p>Chưa có lần đánh giá nào để xem.</p> : <>
        <div className="progress-kpis">
          <div><strong>{records.length}</strong><span>Lượt trong lịch sử đã tải</span></div>
          <div><strong>{newest ? when(newest) : "Chưa xác định"}</strong><span>Lần đánh giá mới nhất</span></div>
          <div><strong>{newest ? scoreLabel(newest) : "Chưa xác định"}</strong><span>Tỷ lệ điểm của bản mới nhất</span></div>
        </div>
        <h3>Điểm theo thời gian</h3>
        {points.length ? <>
          <p>Tỷ lệ điểm (%) · {when(points.at(-1))} đến {when(points[0])}. Các điểm được hiển thị riêng theo bản ghi, không nối thành xu hướng.</p>
          <svg viewBox="0 0 360 115" role="img" aria-label="Biểu đồ các snapshot tỷ lệ điểm theo thời gian, từ 0 đến 100 phần trăm. Danh sách điểm có thể chọn bên dưới.">
            {[0, 50, 100].map(value => <g key={value}><text x="0" y={101 - value * .9}>{value}%</text><line x1="36" x2="350" y1={98 - value * .9} y2={98 - value * .9} /></g>)}
            {points.map(row => <circle key={row.id} cx={end === start ? 193 : 43 + 300 * (snapshotTime(row) - start) / (end - start)}
              cy={98 - snapshotScore(row) * .9} r={row.id === recent?.id ? 6 : 4}><title>{when(row)} · {scopeLabel(row)} · {scoreLabel(row)}</title></circle>)}
          </svg>
          <div className="study-actions">{points.map(row => <button key={row.id} type="button" className="secondary-button"
            aria-pressed={row.id === recent?.id} onClick={() => setNewId(String(row.id))}
            title={when(row) + " · " + scopeLabel(row)}>#{row.id} · {scoreLabel(row)}</button>)}</div>
        </> : <p>Chưa có bản ghi có đủ thời gian và điểm để vẽ biểu đồ.</p>}
        <h3>So sánh hai lần đánh giá</h3>
        <div className="progress-kpis">
          {[["Bản cũ", older, setOldId], ["Bản mới", recent, setNewId]].map(([label, selected, update]) => <label key={label}>{label}
            <select value={selected?.id ?? ""} onChange={event => update(event.target.value)}>
              <option value="" disabled>Chọn bản ghi</option>
              {records.map(row => <option key={row.id} value={row.id}>#{row.id} · {scopeLabel(row)} · {when(row)}</option>)}
            </select>
            {selected && <span>{scoreLabel(selected)} · {selected.earned_points ?? "—"}/{selected.possible_points ?? "—"} điểm · {selected.attempted_questions ?? "—"}/{selected.total_questions ?? "—"} bài có điểm</span>}
          </label>)}
        </div>
        <p className="notice">{comparison.reason || `Chênh lệch snapshot: ${comparison.delta > 0 ? "+" : ""}${comparison.delta} điểm phần trăm. Chỉ phản ánh số liệu của hai bản ghi.`}</p>
        {records.length === 1 && <p>Mới có một lần đánh giá, chưa thể đối chiếu.</p>}
        {recent && <>
          <h3>Kế hoạch liên quan đến bản #{recent.id}</h3>
          <p>Tiến độ checklist là trạng thái hiện tại của kế hoạch, không chứng minh nguyên nhân thay đổi điểm.</p>
          {related?.query !== query || related?.sourceId !== sourceId ? <p role="status">Đang tải kế hoạch…</p> :
            related.error ? <p role="alert">{related.error}</p> :
            !related.items.length ? <p>Chưa có kế hoạch gắn với bản đánh giá này.</p> :
            <ul>{related.items.map(plan => <li key={plan.id}>Kế hoạch #{plan.id} · {plan.tasks.filter(task => task.completed).length}/{plan.tasks.length} nhiệm vụ
              <button type="button" className="secondary-button" onClick={() => onOpenPlan(plan)}>Mở kế hoạch</button></li>)}</ul>}
        </>}
      </>}
  </section>;
}

