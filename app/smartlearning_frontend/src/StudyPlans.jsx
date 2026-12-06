import { useEffect, useId, useRef, useState } from "react";
import "./StudyPlans.css";

const endpoint = "/api/me/study-plans";

function createRequestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

async function request(path, signal, method = "GET", data, key, base = endpoint) {
  const response = await fetch(base + path, {
    signal, method, cache: "no-store",
    ...(data && { headers: { "Content-Type": "application/json", ...(key && { "Idempotency-Key": key }) }, body: JSON.stringify(data) }),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Không thể tải hoặc lưu kế hoạch.");
  return result;
}

const dateLabel = value => new Date(value).toLocaleString("vi-VN");

function LessonPicker({ task, busy, load, link, openUrl }) {
  const [chapters, setChapters] = useState(null);
  const [chapterId, setChapterId] = useState("");
  const [lessonId, setLessonId] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const current = task.learning_link;
  const lessons = chapters?.find(chapter => chapter.chapter_id === chapterId)?.lessons ?? [];

  async function openPicker() {
    setLoading(true);
    setError("");
    try {
      const data = await load();
      setChapters(data.chapters);
      setChapterId(current?.chapter_id ?? data.chapters[0]?.chapter_id ?? "");
      setLessonId(current?.content_id ?? "");
    } catch (err) {
      if (err.name !== "AbortError") setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return <div>
    {current && <p><strong>{current.title || current.lesson_title}</strong>{current.chapter_name && " · " + current.chapter_name}</p>}
    <div className="study-actions">
      {current && <a className="secondary-button" href={openUrl} target="_blank" rel="noopener noreferrer">Mở bài học</a>}
      <button type="button" className="secondary-button" disabled={busy || loading} onClick={openPicker}>
        {loading ? "Đang tải bài học…" : current ? "Thay đổi liên kết" : "Liên kết bài học"}
      </button>
      {current && <button type="button" className="secondary-button" disabled={busy}
        onClick={() => link(null)}>Gỡ liên kết</button>}
    </div>
    {error && <p role="alert" className="error-message">{error}</p>}
    {chapters && <form onSubmit={async event => {
      event.preventDefault();
      if (await link(lessonId)) setChapters(null);
    }}>
      <label>Chương bài học<select value={chapterId} onChange={event => {
        setChapterId(event.target.value); setLessonId("");
      }}>
        {chapters.map(chapter => <option key={chapter.chapter_id} value={chapter.chapter_id}>{chapter.chapter_name}</option>)}
      </select></label>
      <label>Bài học<select value={lessonId} onChange={event => setLessonId(event.target.value)}>
        <option value="">Chọn bài học</option>
        {lessons.map(lesson => <option disabled={lesson.locked} key={lesson.content_id} value={lesson.content_id}>
          {lesson.lesson_title}{lesson.locked ? " (chưa mở)" : ""}
        </option>)}
      </select></label>
      <div className="study-actions">
        <button type="submit" className="ai-button" disabled={busy || !lessons.some(item => item.content_id === lessonId && !item.locked)}>Lưu liên kết</button>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => setChapters(null)}>Đóng bộ chọn</button>
      </div>
    </form>}
  </div>;
}


function Task({ task, busy, pending, error, step, sourceTitle, update, retry, loadLessons, linkLesson, openLesson }) {
  const [note, setNote] = useState(task.note);
  const errorId = useId();
  return <li className="study-task">
    <label className="study-check"><input type="checkbox" checked={task.completed} disabled={busy}
      aria-describedby={error ? errorId : undefined}
      onChange={event => update({ completed: event.target.checked })} /> <span>{task.title}</span></label>
    {pending && <small role="status">Đang lưu nhiệm vụ…</small>}
    {error && <div className="study-task-error">
      <p id={errorId} role="alert">{error}</p>
      <button type="button" className="secondary-button" disabled={busy} onClick={retry}>Thử lưu lại</button>
    </div>}
    <details className="study-task-details"><summary>Chi tiết</summary>
      {sourceTitle && <p><strong>Bài tự luận nguồn:</strong> {sourceTitle}</p>}
      {step?.topic && <p><strong>Kiến thức trọng tâm:</strong> {step.topic}</p>}
      {step?.duration && <p><strong>Thời lượng dự kiến:</strong> {step.duration}</p>}
      {step?.activities?.map((activity, index) => <p key={index}>{activity}</p>)}
      {step?.goal && <p><strong>Mục tiêu:</strong> {step.goal}</p>}
      {(step?.success_criteria || step?.completion_check) && <p><strong>Tiêu chí tự kiểm tra:</strong> {step.success_criteria || step.completion_check}</p>}
      {task.roadmap && <details><summary>Thông tin nguồn tư vấn</summary>
        <p>Bài ORA: {task.roadmap.question_id}</p>
        <p>Bước: {task.roadmap.step_id}</p>
        {task.roadmap.finding_ids?.length > 0 && <p>Mã nhận xét: {task.roadmap.finding_ids.join(", ")}</p>}
      </details>}
      <form onSubmit={event => { event.preventDefault(); update({ note }); }}>
        <label>Ghi chú<textarea rows={2} maxLength={1000} value={note} onChange={event => setNote(event.target.value)} /></label>
        <button type="submit" className="secondary-button" disabled={busy || note === task.note}>Lưu ghi chú</button>
      </form>
      <LessonPicker task={task} busy={busy} load={loadLessons} link={linkLesson} openUrl={openLesson} />
    </details>
  </li>;
}

function draftFromSteps(sourceId, steps, ora) {
  const seen = new Set();
  const chosen = steps.filter(step => {
    if (!step.activity?.trim() || (step.id && seen.has(step.id))) return false;
    if (step.id) seen.add(step.id);
    return true;
  }).slice(0, 20);
  return { sourceId, key: createRequestKey(),
    ora,
    tasks: chosen.length ? chosen.map(step => step.activity.trim().slice(0, 160)) : [""],
    stepIds: chosen.length ? chosen.map(step => step.id ?? null) : [null] };
}

export default function StudyPlans({ courseId, scope, chapterId, result, requestedPlan, draftRequest }) {
  const [plans, setPlans] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [selectedId, setSelectedId] = useState(null);
  const [draft, setDraft] = useState(null);
  const [handledDraft, setHandledDraft] = useState(null);
  const [reload, setReload] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [editIndex, setEditIndex] = useState(null);
  const [taskErrors, setTaskErrors] = useState({});
  const [pendingTask, setPendingTask] = useState(null);
  const draftHeading = useRef(null);
  const controller = useRef(null);
  const writing = useRef(false);
  const unavailable = busy || refreshing;
  const requestedId = requestedPlan?.course_id === courseId && requestedPlan.scope === scope &&
    requestedPlan.chapter_id === chapterId ? requestedPlan.id : null;
  const selectionId = selectedId?.request === requestedPlan ? selectedId?.id : requestedId;
  const plan = plans?.find(item => item.id === selectionId) || plans?.[0];
  const sourceId = result?.history_id;
  const canCreate = Number.isInteger(sourceId) && sourceId > 0 &&
    Boolean(result?.learning_path?.trim());
  if (draftRequest && draftRequest !== handledDraft && canCreate && !busy) {
    setHandledDraft(draftRequest);
    if (draft?.sourceId === sourceId && draft.submitted) {
      setError("Hãy hoàn tất hoặc hủy lần lưu đang chờ trước khi thêm bước vào bản nháp.");
    } else {
      const incoming = draftFromSteps(sourceId, draftRequest.steps, draftRequest.ora);
      if (draft?.sourceId === sourceId) {
        const indices = draft.tasks.map((_, index) => index).filter(index => draft.tasks[index].trim() || draft.stepIds[index]);
        const tasks = indices.map(index => draft.tasks[index]);
        const stepIds = indices.map(index => draft.stepIds[index]);
        for (const [index, title] of incoming.tasks.entries()) {
          const id = incoming.stepIds[index];
          if (title && tasks.length < 20 && (!id || !stepIds.includes(id))) {
            tasks.push(title);
            stepIds.push(id);
          }
        }
        setDraft(tasks.length ? { ...draft, tasks, stepIds,
          ora: draft.ora?.id === incoming.ora?.id ? draft.ora : null } : incoming);
      } else {
        setDraft(incoming);
      }
      setEditIndex(null);
    }
  }
  const editing = canCreate && draft?.sourceId === sourceId;
  const activeDraftKey = editing ? draft.key : null;

  useEffect(() => {
    if (activeDraftKey && draftRequest) draftHeading.current?.focus();
  }, [activeDraftKey, draftRequest]);

  useEffect(() => {
    const current = new AbortController();
    controller.current = current;
    const query = new URLSearchParams({ course_id: courseId, scope });
    if (chapterId) query.set("chapter_id", chapterId);
    request("?" + query, current.signal).then(data => {
      if (!current.signal.aborted) setPlans(data.items);
    }).catch(err => {
      if (!current.signal.aborted) setError(err.message);
    }).finally(() => {
      if (!current.signal.aborted) setRefreshing(false);
    });
    return () => current.abort();
  }, [courseId, scope, chapterId, reload]);

  async function generateAIPlan() {
    const current = controller.current;
    if (!current || current.signal.aborted || writing.current || refreshing || !canCreate || editing) return;
    writing.current = true;
    setBusy(true);
    setError("");
    try {
      const generated = await request("/generate", current.signal, "POST", { course_id: courseId, history_id: sourceId });
      if (current.signal.aborted) return;
      setDraft({ sourceId, key: createRequestKey(), ora: null, tasks: generated.tasks.map(task => task.title), stepIds: generated.tasks.map(task => task.step_id), aiMetadata: generated.ai_metadata });
      setEditIndex(null);
    } catch (err) {
      if (!current.signal.aborted) setError(err.message);
    } finally {
      writing.current = false;
      if (!current.signal.aborted) setBusy(false);
    }
  }

  async function save(path, method, body, key, taskKey) {
    const current = controller.current;
    if (!current || current.signal.aborted || writing.current || refreshing) return;
    writing.current = true;
    setBusy(true);
    if (taskKey) {
      setPendingTask(taskKey);
      setTaskErrors(previous => ({ ...previous, [taskKey]: null }));
    }
    if (key) setDraft(previous => ({ ...previous, submitted: true }));
    setError("");
    try {
      const saved = await request(path, current.signal, method, body, key);
      if (current.signal.aborted) return;
      setPlans(items => method === "POST" ? [saved, ...items.filter(item => item.id !== saved.id)] :
        items.map(item => item.id === saved.id ? saved : item));
      if (method === "POST") {
        setSelectedId({ id: saved.id, request: requestedPlan });
        setDraft(null);
      }
      return true;
    } catch (err) {
      if (!current.signal.aborted) {
        if (taskKey) setTaskErrors(previous => ({ ...previous, [taskKey]: { message: err.message, path, body } }));
        else setError(err.message);
      }
    } finally {
      writing.current = false;
      if (!current.signal.aborted) {
        setBusy(false);
        setPendingTask(null);
      }
    }
  }

  const completed = plan?.tasks.filter(task => task.completed).length ?? 0;
  const total = plan?.tasks.length ?? 0;
  const currentSteps = result?.course_advice?.roadmap ?? (result?.ora_results ?? []).flatMap(item => item.result?.lo_trinh ?? [])
    .flatMap(row => row.steps ?? []);
  const sourceItems = new Map((result?.ora_items ?? []).map(item => [item.block_id, item.title]));
  const planSourceNames = plan && plan.history_id === sourceId ? [...new Set(plan.tasks
    .map(task => sourceItems.get(task.roadmap?.question_id)).filter(Boolean))] : [];
  const planTitle = planSourceNames.length === 1 ? planSourceNames[0] :
    plan ? `Kế hoạch ngày ${dateLabel(plan.created_at)}` : "";

  return <article className="surface study-panel">
    <div className="study-heading">
      <div><h2>Kế hoạch học tập</h2><p>Theo dõi nhiệm vụ bạn chọn thực hiện từ lộ trình tư vấn.</p></div>
      {canCreate && !editing && scope === "course" && result?.roadmap_source && result?.course_advice?.ai_metadata?.provider === "qwen" && <button type="button" className="ai-button" disabled={!plans || unavailable} onClick={generateAIPlan}>{busy ? "Đang tạo kế hoạch…" : "Tạo kế hoạch tự động"}</button>}
      {canCreate && !editing && <button type="button" className="ai-button" disabled={!plans || unavailable}
        onClick={() => {
          setDraft(draftFromSteps(sourceId, []));
          setEditIndex(0);
        }}>Tạo kế hoạch thủ công</button>}
    </div>
    {error && <p className="error-message" role="alert">{error}</p>}
    {!plans && (error ? <button type="button" className="secondary-button" onClick={() => {
      setError(""); setReload(value => value + 1);
    }}>Thử tải lại</button> : <p role="status">Đang tải kế hoạch…</p>)}
    {plans && !plan && !editing && <p>Chưa có kế hoạch trong phạm vi này.</p>}
    {!canCreate && <p className="notice">Cần một lượt đánh giá có lộ trình và đã được lưu để tạo kế hoạch mới.</p>}
    {editing && <form className="study-draft" onSubmit={event => {
      event.preventDefault();
      save("", "POST", { course_id: courseId, scope, chapter_id: chapterId,
        history_id: sourceId, tasks: draft.tasks.map(title => title.trim()),
        ...((draft.aiMetadata?.provider === "gemini" || (draftRequest?.source === result && !draftRequest.ora)) && result?.scope === "course"
          ? { plan_kind: "course_advice" } : {}),
        ...(result.roadmap_source && draft.stepIds.some(Boolean) ? {
          roadmap_source: result.roadmap_source, step_ids: draft.stepIds,
        } : {}) }, draft.key);
    }}>
      <h3 ref={draftHeading} tabIndex={-1}>Bản nháp · {draft.tasks.length} nhiệm vụ</h3>
      {draft.aiMetadata?.provider === "gemini" && <p>Đề xuất dựa trên kết quả tư vấn học tập của bạn.</p>}
      {draft.ora && <p>Bài tự luận nguồn: <strong>{draft.ora.title}</strong></p>}
      <ul>{draft.tasks.map((title, index) => {
        const step = currentSteps.find(item => item.id === draft.stepIds[index]);
        return <li className="study-draft-row" key={index}>
          {editIndex === index && !draft.submitted ?
            <label>Tên nhiệm vụ {index + 1}<input required maxLength={160} value={title}
              onChange={event => setDraft({ ...draft, tasks: draft.tasks.map((item, i) => i === index ? event.target.value : item) })} /></label> :
            <p>{title || "Nhiệm vụ chưa có tên"}</p>}
          {!draft.submitted && <div className="study-actions">
            <button type="button" className="secondary-button" onClick={() => setEditIndex(editIndex === index ? null : index)}>
              {editIndex === index ? "Xong" : "Sửa tên"}
            </button>
            {draft.tasks.length > 1 && <button type="button" className="secondary-button" onClick={() => {
              setEditIndex(null);
              setDraft({ ...draft, tasks: draft.tasks.filter((_, i) => i !== index), stepIds: draft.stepIds.filter((_, i) => i !== index) });
            }}>Loại bỏ</button>}
          </div>}
          {step && <details><summary>Chi tiết lộ trình tư vấn</summary><p>{step.topic || step.activity}</p>
            {step.duration && <p><strong>Thời lượng dự kiến:</strong> {step.duration}</p>}
            {step.activities?.map((activity, i) => <p key={i}>{activity}</p>)}
            {step.goal && <p><strong>Mục tiêu:</strong> {step.goal}</p>}
            {(step.success_criteria || step.completion_check) && <p><strong>Tiêu chí tự kiểm tra:</strong> {step.success_criteria || step.completion_check}</p>}
          </details>}
        </li>;
      })}</ul>
      {draft.submitted && error && <p className="notice">Bạn có thể thử lại bản lưu này hoặc làm mới danh sách để kiểm tra kế hoạch đã được lưu.</p>}
      <div className="study-actions">
        <button type="button" className="secondary-button" disabled={draft.submitted || draft.tasks.length >= 20}
          onClick={() => {
            setEditIndex(draft.tasks.length);
            setDraft({ ...draft, tasks: [...draft.tasks, ""], stepIds: [...draft.stepIds, null] });
          }}>Thêm nhiệm vụ</button>
        <button type="submit" className="ai-button" disabled={unavailable || draft.tasks.some(title => !title.trim())}>{draft.submitted ? "Thử lưu lại" : "Lưu kế hoạch"}</button>
        <button type="button" className="secondary-button" disabled={busy} onClick={() => setDraft(null)}>Hủy</button>
      </div>
    </form>}
    {plans && <div className="study-plan-tools">
      {plan && (
      <label className="study-history">Lịch sử kế hoạch
        <select value={plan.id} onChange={event => setSelectedId({ id: Number(event.target.value), request: requestedPlan })}>
          {plans.map(item => <option key={item.id} value={item.id}>Kế hoạch · {dateLabel(item.created_at)}</option>)}
        </select>
      </label>
      )}
      <button type="button" className="secondary-button" disabled={unavailable} onClick={() => {
        setRefreshing(true); setError(""); setReload(value => value + 1);
      }}>{refreshing ? "Đang làm mới…" : "Làm mới kế hoạch"}</button>
    </div>}
    {plan && <>
      <h3>{planTitle}</h3>
      {planSourceNames.length === 1 && <small>Bài tự luận nguồn</small>}
      {planSourceNames.length > 1 && <p>Bài tự luận nguồn: {planSourceNames.join(", ")}</p>}
      <p className="study-summary">Đã hoàn thành <strong>{completed}/{total} nhiệm vụ</strong> · {total ? Math.round(100 * completed / total) : 0}% · {completed === 0 ? "Chưa bắt đầu" : completed === total ? "Hoàn thành" : "Đang thực hiện"}</p>
      <progress aria-label="Tiến độ thực hiện kế hoạch" value={completed} max={total || 1} />
      <small>Tiến độ thực hiện nhiệm vụ. Cập nhật {dateLabel(plan.updated_at)}.</small>
      <ul>{[...plan.tasks].sort((a, b) => Number(a.completed) - Number(b.completed)).map(task => {
        const taskPath = "/" + plan.id + "/tasks/" + task.id;
        const taskError = taskErrors[taskPath];
        return <Task key={JSON.stringify([plan.id, task.id, task.note])} task={task} busy={unavailable}
        pending={pendingTask === taskPath} error={taskError?.message}
        step={plan.history_id === sourceId ? currentSteps.find(step => step.id === task.roadmap?.step_id) : undefined}
        sourceTitle={plan.history_id === sourceId ? sourceItems.get(task.roadmap?.question_id) : undefined}
        update={changes => save(taskPath, "PATCH", changes, undefined, taskPath)}
        retry={() => save(taskError.path, "PATCH", taskError.body, undefined, taskPath)}
        loadLessons={() => request("?" + new URLSearchParams({ course_id: courseId }),
          controller.current?.signal, "GET", undefined, undefined, "/api/me/course-content")}
        openLesson={endpoint + "/" + plan.id + "/tasks/" + task.id + "/learning-link/open"}
        linkLesson={content_id => save(taskPath + "/learning-link", "PATCH", { content_id }, undefined, taskPath)} />;
      })}</ul>
      <details><summary>Lộ trình gốc của kế hoạch</summary><div className="result-content">{plan.learning_path}</div></details>
    </>}
  </article>;
}

