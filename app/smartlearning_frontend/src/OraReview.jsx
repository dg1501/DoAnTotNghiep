import { useEffect, useRef, useState } from "react";
import "./OraReview.css";

const labels = {
  evaluated: "Đã đánh giá", failed: "Đánh giá lỗi",
  insufficient_evidence: "Chưa đủ căn cứ", not_processed: "Chưa phân tích",
};

const grade = item => item.earned == null ? "Chưa có điểm" :
  item.possible == null ? String(item.earned) : `${item.earned}/${item.possible}`;

function Rubric({ rubric }) {
  return rubric?.length ? <ul>{rubric.map((criterion, index) =>
    <li key={index}>{typeof criterion === "string" ? criterion : <>
      <strong>{criterion.label || criterion.name || `Tiêu chí ${index + 1}`}</strong>
      {criterion.prompt && <p>{criterion.prompt}</p>}
      {criterion.options?.length > 0 && <ul>{criterion.options.map((option, number) =>
        <li key={number}>{option.label || option.name} {option.points != null && `· ${option.points} điểm`}
          {option.explanation && <p>{option.explanation}</p>}</li>)}</ul>}
    </>}</li>)}</ul> : <p>Chưa có tiêu chí từ Open edX.</p>;
}

function findingTitle(finding) {
  const text = finding.text || finding.correction || finding.why_wrong || finding.quote;
  return text?.length > 115 ? text.slice(0, 112).trimEnd() + "…" : text;
}

function makeAttemptId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join("");
}

function waitBeforePoll(signal) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, 1200);
    function onAbort() {
      clearTimeout(timer);
      signal.removeEventListener("abort", onAbort);
      reject(new DOMException("Aborted", "AbortError"));
    }
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

function detailMessage(body, fallback) {
  return typeof body?.detail === "string" ? body.detail :
    typeof body?.detail?.message === "string" ? body.detail.message : fallback;
}

function CompactText({ text, label }) {
  if (typeof text !== "string" || !text.trim()) return null;
  const long = text.trim().length > 220;
  return <div className={`ora-compact-copy${long ? " is-long" : ""}`}>
    <p className={long ? "ora-compact-preview" : undefined}>
      {label && <strong>{label}: </strong>}{text}
    </p>
    {long && <details><summary>Đọc đầy đủ</summary><p>
      {label && <strong>{label}: </strong>}{text}
    </p></details>}
  </div>;
}

function PracticeError({ message }) {
  const text = String(message || "Không thể đối chiếu bài luyện tập.");
  const short = /trích dẫn không có trong bài làm/i.test(text)
    ? "Chưa thể so sánh: AI chưa xác định được dẫn chứng trong câu trả lời mới."
    : /timeout|timed out|quá thời gian/i.test(text)
      ? "AI phản hồi quá thời gian chờ. Bạn có thể thử lại sau."
      : text.length > 180 ? `${text.slice(0, 177).trimEnd()}…` : text;
  return <div className="error-message ora-practice-error" role="alert">
    <p>{short}</p>
    {short !== text && <details><summary>Chi tiết lỗi</summary><p>{text}</p></details>}
  </div>;
}

const diagnosisLabels = {
  has_error: "Có lỗi cần sửa",
  incomplete: "Còn ý cần bổ sung",
  not_met: "Chưa đáp ứng yêu cầu",
  correct_complete: "Đã đáp ứng yêu cầu",
  insufficient_evidence: "Chưa đủ căn cứ để đối chiếu",
};

function PracticeComparison({ result }) {
  const comparison = result?.comparison;
  if (!comparison) return null;
  const diagnosis = comparison.practice_diagnosis ?? {};
  return <div className="ora-practice-result" data-level={comparison.level}>
    <strong>{comparison.label}</strong>
    <p>Đánh giá gốc: {diagnosisLabels[comparison.baseline_status] || "Đã có nhận xét ban đầu"}
      <br />Bài luyện tập: {diagnosisLabels[comparison.practice_status] || "Chưa có kết quả"}</p>
    <CompactText text={comparison.practice_feedback} />
    {result?.provider && <small>Được phân tích bởi {result.provider}{result.model ? ` · ${result.model}` : ""}.</small>}
    {comparison.baseline_findings?.length > 0 && <div>
      <strong>Mục tiêu lấy từ nhận xét gốc</strong>
      <ul>{comparison.baseline_findings.map(finding => <li key={finding.id}>
        <CompactText text={finding.text} />{finding.quote && <blockquote><CompactText text={finding.quote} /></blockquote>}
      </li>)}</ul>
    </div>}
    {diagnosis.strength && diagnosis.strength_quote && <CompactText text={diagnosis.strength_quote} label="Điểm làm được" />}
    {diagnosis.errors?.length > 0 && <div><strong>Còn lỗi cần sửa</strong>
      <ul>{diagnosis.errors.map(error => <li key={error.id}>
        <blockquote><CompactText text={error.quote} /></blockquote>
        <CompactText text={error.why_wrong} label="Vì sao cần sửa" />
        <CompactText text={error.correction} label="Hướng sửa" />
      </li>)}</ul>
    </div>}
    {diagnosis.missing_items?.length > 0 && <div><strong>Còn ý cần bổ sung</strong>
      <ul>{diagnosis.missing_items.map(item => <li key={item.id}><CompactText text={item.text} /></li>)}</ul>
    </div>}
    <small>Đây là đối chiếu câu trả lời luyện tập với mục tiêu và nhận xét của bài gốc đang chọn. Kết quả không thay điểm Open edX và chưa tự chứng minh năng lực đã tiến bộ bền vững.</small>
  </div>;
}

function RoadmapStep({ step, selected, eligible, limit, toggle, sources, active, openFinding, practiceContext }) {
  const [practiceOpen, setPracticeOpen] = useState(false);
  const [attempt, setAttempt] = useState("");
  const [attemptId, setAttemptId] = useState(makeAttemptId);
  const [practiceResult, setPracticeResult] = useState(null);
  const [practiceError, setPracticeError] = useState("");
  const [practiceLoading, setPracticeLoading] = useState(false);
  const [practiceStatus, setPracticeStatus] = useState("");
  const practiceController = useRef(null);
  const canCompare = Boolean(practiceContext?.scope === "chapter" && practiceContext?.assessment_context_id &&
    practiceContext?.block_id && step.id && step.finding_ids?.length);

  useEffect(() => () => {
    const current = practiceController.current;
    practiceController.current = null;
    current?.abort();
  }, [practiceContext?.course_id, practiceContext?.scope, practiceContext?.chapter_id,
    practiceContext?.assessment_context_id, practiceContext?.block_id, step.id]);

  async function evaluatePractice() {
    if (!canCompare || !attempt.trim() || practiceLoading) return;
    const controller = new AbortController();
    practiceController.current = controller;
    setPracticeLoading(true);
    setPracticeError("");
    setPracticeResult(null);
    setPracticeStatus("Đang đưa bài luyện tập vào hàng đợi AI…");
    try {
      const payload = {
        ...practiceContext,
        block_id: practiceContext.block_id,
        step_id: step.id,
        attempt_id: attemptId,
        answer: attempt.trim(),
      };
      const queued = await fetch("/api/me/assessment/practice", {
        method: "POST", signal: controller.signal, cache: "no-store",
        credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const queuedBody = await queued.json();
      if (!queued.ok) throw new Error(detailMessage(queuedBody, "Không thể gửi bài luyện tập."));
      setPracticeStatus(queuedBody.detail || "Đang chờ AI đối chiếu…");

      while (!controller.signal.aborted) {
        await waitBeforePoll(controller.signal);
        const query = new URLSearchParams({
          course_id: practiceContext.course_id,
          chapter_id: practiceContext.chapter_id,
          assessment_context_id: practiceContext.assessment_context_id,
        });
        const response = await fetch(`/api/me/assessment/practice/${encodeURIComponent(queuedBody.practice_job)}?${query}`, {
          signal: controller.signal, cache: "no-store", credentials: "same-origin",
        });
        const body = await response.json();
        if (response.status === 202) {
          setPracticeStatus(body.detail || "AI đang đối chiếu bài luyện tập…");
          continue;
        }
        if (!response.ok) throw new Error(detailMessage(body, "Không thể nhận kết quả đối chiếu."));
        setPracticeResult(body);
        setPracticeStatus("");
        setAttemptId(makeAttemptId());
        break;
      }
    } catch (error) {
      if (error.name !== "AbortError" && !controller.signal.aborted) setPracticeError(error.message);
    } finally {
      if (practiceController.current === controller) {
        practiceController.current = null;
        setPracticeLoading(false);
      }
    }
  }

  return <div className="ora-step">
    <h4 title={step.activity}>{step.activity}</h4>
    <CompactText text={step.reason} />
    <CompactText text={step.completion_check} label="Hoàn thành khi" />
    <div className="ora-actions">
      {canCompare && <button type="button" className="secondary-button" aria-expanded={practiceOpen}
        onClick={() => setPracticeOpen(value => !value)}>
        {practiceOpen ? "Đóng phần luyện tập" : "Luyện và nhận đối chiếu AI"}
      </button>}
      {eligible && step.id && <button type="button" className="secondary-button" aria-pressed={selected}
        disabled={!selected && limit} onClick={() => toggle(step)}>
        {selected ? "Đã chọn · Bỏ chọn" : "Chọn cho kế hoạch"}
      </button>}
      {sources.filter(source => source.id !== active).map(source =>
        <button className="ora-text-button" key={source.id} type="button" onClick={() => openFinding(source.id, true)}>
          Về nhận xét: {findingTitle(source) || source.type}
        </button>)}
    </div>
    {practiceOpen && canCompare && <div className="ora-practice">
      <strong>Thực hành chủ động</strong>
      <label>Phần bạn tự làm
        <textarea rows={3} value={attempt} disabled={practiceLoading} onChange={event => {
          setAttempt(event.target.value);
          setPracticeResult(null);
          setPracticeError("");
          setAttemptId(makeAttemptId());
        }} placeholder="Viết lời giải hoặc giải thích bằng cách hiểu của bạn…" />
      </label>
      <div className="ora-actions">
        <button type="button" className="ai-button" disabled={!attempt.trim() || practiceLoading} onClick={evaluatePractice}>
          {practiceLoading ? "Đang đối chiếu…" : "Gửi bài luyện tập để AI đánh giá"}
        </button>
        {practiceLoading && <button type="button" className="secondary-button" onClick={() => {
          const current = practiceController.current;
          practiceController.current = null;
          current?.abort();
          setPracticeLoading(false);
          setPracticeStatus("Đã dừng chờ trên trang; tác vụ AI đang chạy có thể vẫn hoàn tất ở backend.");
        }}>
          Dừng chờ trên trang
        </button>}
      </div>
      <small>AI chỉ đối chiếu với nhận xét của bài gốc; không thay điểm Open edX.</small>
      {practiceStatus && <p role="status">{practiceStatus}</p>}
      {practiceError && <PracticeError message={practiceError} />}
      <PracticeComparison result={practiceResult} />
    </div>}
  </div>;
}

function OraItem({ item, report, result, courseId, scope, chapterId, onPlan, onViewPlans }) {
  const diagnosis = report?.danh_gia?.find(row => row.question_id === item.block_id);
  const steps = report?.lo_trinh?.find(row => row.question_id === item.block_id)?.steps ?? [];
  const findings = [...new Map([
    ...(diagnosis?.errors ?? []).map(error => [error.id, { ...error, type: "Cần sửa", tone: "error" }]),
    ...(diagnosis?.missing_items ?? []).map(missing => [missing.id, { ...missing, type: "Cần bổ sung", tone: "missing" }]),
  ]).values()];
  const related = finding => steps.filter(step => step.finding_ids?.includes(finding.id));
  const general = steps.filter(step => !findings.some(finding => step.finding_ids?.includes(finding.id)));
  const [active, setActive] = useState(() => findings.find(finding => related(finding).length)?.id ?? findings[0]?.id);
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState([]);
  const [copyStatus, setCopyStatus] = useState("");
  const findingButtons = useRef(new Map());
  const answer = item.answer ?? "";
  const quote = findings.find(finding => finding.id === active)?.quote;
  const start = quote ? answer.indexOf(quote) : -1;
  const uniqueQuote = start >= 0 && answer.indexOf(quote, start + 1) === -1;
  const eligible = Number.isInteger(result.history_id) && result.history_id > 0 &&
    Boolean(result.learning_path?.trim());
  const practiceContext = result.scope === "chapter" ? {
    course_id: courseId, scope, chapter_id: chapterId,
    assessment_context_id: result.assessment_context_id, block_id: item.block_id,
  } : null;
  const picked = [...new Map(steps.filter(step => selected.includes(step.id)).map(step => [step.id, step])).values()];

  function openFinding(id, focus = false) {
    setActive(id);
    if (focus) findingButtons.current.get(id)?.focus();
  }

  function toggle(step) {
    setSelected(previous => previous.includes(step.id) ? previous.filter(id => id !== step.id) :
      previous.length < 20 ? [...previous, step.id] : previous);
  }

  async function copyAnswer() {
    try {
      await navigator.clipboard.writeText(answer);
      setCopyStatus("Đã sao chép bài làm.");
    } catch {
      setCopyStatus("Hãy chọn văn bản và sao chép bằng trình duyệt.");
    }
  }

  function renderStep(step, index, finding) {
    return <RoadmapStep key={`${practiceContext?.assessment_context_id ?? "no-context"}:${step.id ?? index}`}
      step={step} eligible={eligible}
      selected={selected.includes(step.id)} limit={selected.length >= 20} toggle={toggle}
      sources={findings.filter(source => step.finding_ids?.includes(source.id))}
      active={finding?.id} openFinding={openFinding} practiceContext={practiceContext} />;
  }

  return <>
    <div className="ora-summary">
      <p>{item.chapter_name || "Chưa rõ chương"} · {
        answer.trim() ? "Có bài nộp dạng văn bản" : "Chưa có văn bản bài nộp"
      }</p>
      <dl><div><dt>Điểm chính thức · Open edX</dt><dd>{grade(item)}</dd></div>
        <div><dt>Nhận xét AI</dt><dd>{labels[item.status] ?? "Chưa có kết quả"}</dd></div>
        <div><dt>Cải thiện</dt><dd>{findings.length} phát hiện · {steps.length} bước</dd></div></dl>
    </div>
    <div className="ora-columns">
      <section className="ora-original-panel" aria-label="Đề bài và bài làm gốc">
        <h3>Đề bài</h3>
        {item.prompts?.length > 0 ? <details className="ora-prompts">
          <summary>Hiện đề bài ({item.prompts.length} câu)</summary>
          <ol>{item.prompts.map((prompt, index) => <li key={index}>{prompt}</li>)}</ol>
        </details> : <p>Chưa có đề bài từ Open edX.</p>}
        <h3>Bài đã nộp trên Open edX</h3>
        <div className={`ora-answer${!expanded && answer.length > 520 ? " ora-answer-preview" : ""}`}>
          {uniqueQuote ? <>{answer.slice(0, start)}<mark>{quote}</mark>{answer.slice(start + quote.length)}</> :
            answer || "Chưa có văn bản bài làm để đối chiếu."}
        </div>
        <div className="ora-actions">
          {answer.length > 520 && <button type="button" className="ora-text-button"
            aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            {expanded ? "Thu gọn bài làm" : "Xem toàn bộ bài làm"}
          </button>}
          {answer.trim() && <button type="button" className="ora-text-button" onClick={copyAnswer}>Sao chép bài làm</button>}
        </div>
        {copyStatus && <p role="status">{copyStatus}</p>}
        <details className="ora-rubric"><summary>Tiêu chí đánh giá</summary><Rubric rubric={item.rubric} /></details>
      </section>
      <section className="ora-feedback" aria-label="Nhận xét AI và hướng cải thiện">
        <h3>Nhận xét AI và hướng cải thiện</h3>
        {item.message && <CompactText text={item.message} />}
        {diagnosis?.label && <p><strong>{diagnosis.label}</strong></p>}
        {diagnosis?.strength && diagnosis.strength_quote && answer.includes(diagnosis.strength_quote) ?
          <div className="ora-strength"><CompactText text={diagnosis.strength} label="Điểm làm tốt" />
            <CompactText text={diagnosis.strength_quote} />
          </div> : diagnosis && <p>{diagnosis.status === "correct_complete" ?
            "Chưa có điểm mạnh riêng kèm dẫn chứng đã xác minh." :
            "Chưa xác định được nội dung kiến thức đáp ứng yêu cầu đề bài."}</p>}
        {!diagnosis && !item.message && <p>Chưa có nhận xét AI cho bài này.</p>}
        {diagnosis && !findings.length && <p>Phản hồi này không có phát hiện cần sửa.</p>}
        {findings.map((finding, index) => {
          const isOpen = active === finding.id;
          const linked = related(finding);
          return <article className="ora-finding" key={finding.id} data-open={isOpen}>
            <h4><button ref={element => {
              if (element) findingButtons.current.set(finding.id, element);
              else findingButtons.current.delete(finding.id);
            }} type="button" aria-expanded={isOpen} aria-controls={`ora-finding-body-${index}`}
              onClick={() => openFinding(isOpen ? null : finding.id)}>
              <span className="ora-tag" data-tone={finding.tone}>{finding.type}</span>
              <span>{findingTitle(finding) || "Xem nhận xét AI"}</span>
            </button></h4>
            <div className="ora-finding-body" id={`ora-finding-body-${index}`} hidden={!isOpen}>
              {finding.quote ? <blockquote><strong>Dẫn chứng từ bài làm</strong><CompactText text={finding.quote} /></blockquote> :
                <p>Chưa có đoạn trích cho nhận xét này.</p>}
              <CompactText text={finding.text} />
              <CompactText text={finding.why_wrong} label="Vì sao cần sửa" />
              <CompactText text={finding.correction} label="Hướng sửa" />
              {linked.length ? <div className="ora-steps"><strong>Bước cải thiện</strong>
                {linked.map((step, number) => renderStep(step, number, finding))}
              </div> : <p>Chưa có bước cải thiện được xác minh cho nhận xét này.</p>}
            </div>
          </article>;
        })}
        {general.length > 0 && <div className="ora-steps"><h4>Khuyến nghị chung cho bài này</h4>
          {general.map((step, index) => renderStep(step, index))}
        </div>}
        {!steps.length && <p>Chưa có bước cải thiện cho bài này.</p>}
      </section>
    </div>
    <footer className="ora-plan-bar">
      <p role="status">{picked.length ? `Đã chọn ${picked.length}/20 bước. Mở bản nháp rồi lưu để giữ nhiệm vụ.` :
        eligible && steps.some(step => step.id) ? "Chọn bước muốn thực hiện để tạo kế hoạch." :
          steps.length && !eligible ? "Cần lưu kết quả đánh giá trước khi tạo kế hoạch." : ""}</p>
      <div className="ora-actions">
        <button type="button" className={picked.length ? "ai-button" : "secondary-button"}
          onClick={() => picked.length ? onPlan(picked, { id: item.block_id, title: item.title }) : onViewPlans()}>
          {picked.length ? `Mở bản nháp · ${picked.length} việc đã chọn` : "Xem kế hoạch"}
        </button>
      </div>
    </footer>
  </>;
}

function ChapterKnowledgeMap({ learningData, result }) {
  const questions = learningData?.questions ?? [];
  if (!questions.length) return null;

  const byBlock = new Map((result.ora_items ?? []).map(item => [item.block_id, item]));
  const diagnoses = new Map((result.ora_results ?? []).flatMap(envelope =>
    (envelope.result?.danh_gia ?? []).map(row => [row.question_id, row])));
  const rows = questions.map(question => {
    const ora = byBlock.get(question.block_id);
    if (question.question_type === "openassessment") {
      const diagnosis = diagnoses.get(question.block_id);
      if (diagnosis?.status === "correct_complete") {
        return { id: question.block_id, title: question.question_title, label: "Đáp ứng trong bài đã đánh giá", tone: "good",
          detail: "Kết luận chỉ áp dụng cho bài tự luận này và các tiêu chí AI đã nhận được." };
      }
      if (diagnosis && (diagnosis.errors?.length || diagnosis.missing?.length)) {
        return { id: question.block_id, title: question.question_title, label: "Có nội dung cần cải thiện", tone: "review",
          detail: `${diagnosis.errors?.length ?? 0} nội dung cần sửa · ${diagnosis.missing?.length ?? 0} ý cần bổ sung.` };
      }
      if (ora?.status === "failed") return { id: question.block_id, title: question.question_title, label: "Đánh giá gặp lỗi", tone: "unknown", detail: ora.message || "Chưa có kết luận AI cho bài này." };
      if (ora?.status === "insufficient_evidence" || diagnosis?.status === "insufficient_evidence") {
        return { id: question.block_id, title: question.question_title, label: "Chưa đủ căn cứ", tone: "unknown", detail: ora?.message || "Cần dữ liệu bài làm/đề bài phù hợp để đánh giá." };
      }
      return { id: question.block_id, title: question.question_title, label: "Chưa có kết quả AI", tone: "unknown",
        detail: ora?.message || (ora?.status === "not_processed" ? "Bài chưa được xử lý trong lượt này." : "Không suy ra năng lực khi chưa có nhận xét.") };
    }

    const earned = question.earned;
    const possible = question.possible;
    if (earned == null || possible == null) {
      return { id: question.block_id, title: question.question_title, label: "Chưa có điểm chính thức", tone: "unknown",
        detail: question.grading_status ? `Trạng thái Open edX: ${question.grading_status}.` : "Không xem dữ liệu thiếu là điểm 0." };
    }
    const earnedNumber = Number(earned);
    const possibleNumber = Number(possible);
    if (!Number.isFinite(earnedNumber) || !Number.isFinite(possibleNumber) || possibleNumber <= 0 ||
        earnedNumber < 0 || earnedNumber > possibleNumber) {
      return { id: question.block_id, title: question.question_title, label: "Dữ liệu điểm cần kiểm tra", tone: "unknown",
        detail: `${earned}/${possible} điểm · chưa diễn giải kết quả ngoài phạm vi điểm hợp lệ.` };
    }
    if (earnedNumber === possibleNumber) {
      return { id: question.block_id, title: question.question_title, label: "Đạt điểm tối đa ở dữ liệu hiện có", tone: "good",
        detail: `${earned}/${possible} điểm · chỉ phản ánh câu hỏi này.` };
    }
    return { id: question.block_id, title: question.question_title, label: "Còn điểm có thể cải thiện", tone: "review",
      detail: `${earned}/${possible} điểm · xem lại phản hồi và tiêu chí của câu hỏi.` };
  });
  const good = rows.filter(row => row.tone === "good").length;
  const review = rows.filter(row => row.tone === "review").length;
  const unknown = rows.length - good - review;

  return <section className="ora-knowledge-map" aria-labelledby="ora-knowledge-title">
    <div><h3 id="ora-knowledge-title">Kết quả theo bài trong chương</h3>
      <p>Trạng thái theo từng bài/câu có trong dữ liệu Open edX; chưa phải kết luận tổng quát về năng lực của cả chương.</p></div>
    <div className="ora-knowledge-summary" aria-label="Tóm tắt trạng thái bài">
      <span data-tone="good">{good} ổn trong bài</span><span data-tone="review">{review} cần xem lại</span>
      <span data-tone="unknown">{unknown} chưa đủ kết luận</span>
    </div>
    <ul>{rows.map(row => <li key={row.id} data-tone={row.tone}>
      <div><strong>{row.title || "Bài chưa có tên"}</strong><span>{row.label}</span></div><CompactText text={row.detail} />
    </li>)}</ul>
  </section>;
}

export default function OraReview({ result, learningData, loadingAI, courseId, scope, chapterId,
  onReassess, onPlan, onViewPlans }) {
  const [choice, setChoice] = useState("");
  const items = result.ora_items ?? [];
  const item = items.find(row => row.block_id === choice) ?? items[0];
  const report = result.ora_results?.find(({ result: row }) =>
    row?.danh_gia?.some(diagnosis => diagnosis.question_id === item?.block_id))?.result;

  return <section className="surface ora-review" aria-label="Bài tự luận">
    {result.scope === "chapter" && <ChapterKnowledgeMap learningData={learningData} result={result} />}
    {item ? <>
      <label className="ora-select">Bài tự luận (ORA)
        <select value={item.block_id} onChange={event => setChoice(event.target.value)}>
          {items.map(row => <option key={row.block_id} value={row.block_id}>
            {row.title}{row.chapter_name ? ` · ${row.chapter_name}` : ""}
          </option>)}
        </select>
      </label>
      <OraItem key={item.block_id} item={item} report={report} result={result}
        courseId={courseId} scope={scope} chapterId={chapterId}
        onPlan={onPlan} onViewPlans={onViewPlans} />
    </> : <p>Chưa có bài tự luận trong phạm vi đang chọn.</p>}
    {result.scope === "chapter" && <div className="ora-reassess">
      <strong>Bước tiếp theo sau khi luyện tập</strong>
      <p>Hãy cập nhật hoặc nộp lại bài trên Open edX trước khi đánh giá lại. Checklist hoàn thành không tự chứng minh kiến thức đã tiến bộ.</p>
      <button type="button" className="ai-button" disabled={loadingAI} onClick={onReassess}>
        {loadingAI ? "Đang đánh giá chương…" : "Đánh giá lại chương"}
      </button>
    </div>}
  </section>;
}
