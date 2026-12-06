import { randomUUID } from "node:crypto";

const courses = [
  { course_id: "course-v1:DEMO+DATA+2026", course_name: "Nhập môn phân tích dữ liệu", topics: ["Làm sạch dữ liệu", "Trực quan hóa"] },
  { course_id: "course-v1:DEMO+WEB+2026", course_name: "Phát triển Web", topics: ["HTML có ngữ nghĩa", "Bố cục responsive"] },
].map(({ topics, ...course }, index) => ({
  ...course,
  chapters: topics.map((chapter_name, chapter) => ({
    chapter_id: `demo-${index + 1}-${chapter + 1}`, chapter_name, question_count: 4,
  })),
}));

function courseContent(course) {
  return course.chapters.map(chapter => ({
    chapter_id: chapter.chapter_id,
    chapter_name: chapter.chapter_name,
    lessons: [
      { content_id: chapter.chapter_id + "-intro", lesson_title: "Giới thiệu · " + chapter.chapter_name },
      { content_id: chapter.chapter_id + "-practice", lesson_title: "Bài thực hành · " + chapter.chapter_name },
      { content_id: chapter.chapter_id + "-locked", lesson_title: "Bài đọc mở rộng · " + chapter.chapter_name, locked: true },
    ],
  }));
}

function findLesson(course, id) {
  for (const chapter of courseContent(course)) {
    const lesson = chapter.lessons.find(item => item.content_id === id);
    if (lesson) return { chapter_id: chapter.chapter_id, chapter_name: chapter.chapter_name, ...lesson };
  }
  return null;
}

const scenarios = new Set(["normal", "slow", "409", "429", "503"]);
const ttl = 30 * 60 * 1000;
const assistantLimit = 8;

function stats(chapter) {
  const first = chapter?.chapter_id.endsWith("-1");
  return {
    total_questions: chapter?.question_count ?? 8,
    attempted_questions: chapter ? first ? 3 : 2 : 5,
    earned_on_attempted: chapter ? first ? 24 : 12 : 36,
    possible_on_attempted: chapter ? first ? 30 : 20 : 50,
  };
}

function learningQuestions(course, chapter) {
  const chapters = chapter ? [chapter] : course.chapters;
  return chapters.flatMap(item => {
    const blockA = item.chapter_id + "-ora-a";
    const blockB = item.chapter_id + "-ora-b";
    return [
      { question_id: item.chapter_id + "-problem-1", block_id: item.chapter_id + "-problem-1",
        chapter_id: item.chapter_id, question_title: "Bài trắc nghiệm · " + item.chapter_name,
        question_type: "problem", attempted: true, grading_status: "da_co_diem", earned: 8, possible: 10 },
      { question_id: blockA, block_id: blockA, chapter_id: item.chapter_id,
        question_title: "ORA 1 · " + item.chapter_name, question_type: "openassessment",
        attempted: true, grading_status: "da_co_diem", earned: 6, possible: 10 },
      { question_id: blockB, block_id: blockB, chapter_id: item.chapter_id,
        question_title: "ORA 2 · " + item.chapter_name, question_type: "openassessment",
        attempted: null, grading_status: "chua_co_diem", earned: null, possible: null },
    ];
  });
}

function findSelection(query) {
  const course = courses.find(item => item.course_id === query.get("course_id"));
  if (!course) return null;
  const scope = query.get("scope") || "course";
  const chapter = course.chapters.find(item => item.chapter_id === query.get("chapter_id"));
  if (scope === "chapter" ? !chapter : scope !== "course" || query.has("chapter_id")) return null;
  return { course, scope, chapter: chapter ?? null };
}

function selectionKey(selection, blockId = null) {
  return JSON.stringify([selection.course.course_id, selection.scope, selection.chapter?.chapter_id ?? null, blockId]);
}

function assessment(selection, blockId = null) {
  const { course, scope, chapter } = selection;
  const topic = chapter?.chapter_name || course.chapters.map(item => item.chapter_name).join(" và ");
  const selected = chapter ?? course.chapters[0];
  const blockA = selected.chapter_id + "-ora-a";
  const blockB = selected.chapter_id + "-ora-b";
  const link = { question_id: blockA, finding_ids: ["synthetic-error", "synthetic-missing"] };
  const step = {id: "synthetic-step", activity: "Lập bảng chân trị để phân biệt AND và XOR",
    reason: "Đối chiếu trường hợp hai đầu vào đều bằng 1 và bổ sung ví dụ.",
    completion_check: "Ghi đủ bốn tổ hợp đầu vào và giải thích hai đầu ra ở hàng 11.",
    finding_ids: link.finding_ids};
  const common = {chapter_id: selected.chapter_id, chapter_name: selected.chapter_name, possible: 10};
  const statusB = selected === course.chapters[0] ? "insufficient_evidence" : "failed";
  const result = {
    course_id: course.course_id,
    scope,
    chapter_id: chapter?.chapter_id ?? null,
    chapter_name: chapter?.chapter_name ?? null,
    assessment: `Kết quả giả lập cho ${course.course_name} · ${chapter?.chapter_name || "Toàn khóa"}.\n\nHãy xem lại phản hồi ở bài về ${topic} và đối chiếu với tiêu chí của đề.`,
    learning_path: `Ôn lại ${topic}, sau đó sửa một bài đã nhận phản hồi.\n\nĐối chiếu bài đã sửa với từng tiêu chí và tự giải thích điều bạn đã cải thiện.`,
    ora_coverage: { submitted: 2, evaluated: 1, skipped: 1,
      failed: Number(statusB === "failed"), insufficient: Number(statusB === "insufficient_evidence"), not_processed: 0 },
    ora_items: [
      { ...common, block_id: blockA, title: "ORA 1 · Cổng logic", status: "evaluated", earned: 6,
        prompts: ["So sánh AND và XOR. Minh họa bằng bảng chân trị."],
        rubric: [{label: "Bảng chân trị", prompt: "Đối chiếu đủ bốn tổ hợp."}],
        answer: "AND và XOR đều cho 1 khi hai đầu vào bằng 1." },
      { ...common, block_id: blockB, title: "ORA 2 · Mạch tổ hợp", status: statusB, earned: null,
        prompts: ["Giải thích vai trò của mạch tổ hợp."], rubric: ["Nêu ví dụ."],
        answer: statusB === "failed" ? "Ví dụ: bộ cộng nửa." : null,
        message: statusB === "failed" ? "Phản hồi AI sai cấu trúc." : "Thiếu văn bản để đối chiếu." },
    ],
    ora_results: [{provider: "local_v3", result: {
      danh_gia: [{question_id: blockA, status: "has_error", strength: "Đã xét hai đầu vào.",
        errors: [{id: "synthetic-error", quote: "AND và XOR đều cho 1 khi hai đầu vào bằng 1.",
          why_wrong: "XOR cho 0 khi hai đầu vào bằng nhau.", correction: "Đối chiếu hàng 11 của hai cổng."}],
        missing_items: [{id: "synthetic-missing", text: "Bổ sung các hàng còn lại của bảng chân trị."}]}],
      lo_trinh: [{question_id: blockA, steps: [step]}],
    }}],
    ...(!chapter ? {ora_chapters: [{...common, title: selected.chapter_name, evaluated: 1,
      failed: Number(statusB === "failed"), insufficient_evidence: Number(statusB === "insufficient_evidence"), not_processed: 0}]} : {}),
  };
  if (blockId) {
    const item = result.ora_items.find(row => row.block_id === blockId);
    if (!item) return null;
    result.selected_block_id = blockId;
    result.ora_items = [item];
    result.ora_results = result.ora_results.filter(envelope =>
      envelope.result?.danh_gia?.some(diagnosis => diagnosis.question_id === blockId));
    result.ora_coverage = {
      submitted: 1,
      evaluated: Number(item.status === "evaluated"),
      skipped: Number(item.status !== "evaluated"),
      failed: Number(item.status === "failed"),
      insufficient: Number(item.status === "insufficient_evidence"),
      not_processed: 0,
    };
  }
  return result;
}

async function readJson(request) {
  let body = "";
  for await (const chunk of request) {
    body += chunk.toString();
    if (Buffer.byteLength(body) > 32768) return null;
  }
  try {
    return JSON.parse(body);
  } catch {
    return null;
  }
}

export function studentDemoApi(scenario) {
  if (!scenarios.has(scenario)) {
    throw new Error("SL_DEMO_SCENARIO chỉ nhận normal, slow, 409, 429 hoặc 503.");
  }
  const jobs = new Map();
  const contexts = new Map();
  const history = [];
  const plans = new Map();
  const planRequests = new Map();
  let nextPlanId = 1;
  let nextId = 1;

  function save(selection, result, time = Date.now()) {
    const values = stats(selection.chapter);
    const row = {
      ...result, ...values,
      earned_points: values.earned_on_attempted, possible_points: values.possible_on_attempted,
      model_name: "local_v3",
      id: nextId++, created_at: new Date(time).toISOString(),
      score_percent: Math.round((values.earned_on_attempted / values.possible_on_attempted) * 100),
      data_changed: !history.some(item => item.course_id === result.course_id &&
        item.scope === result.scope && item.chapter_id === result.chapter_id),
    };
    row.roadmap_source = "synthetic-source-" + row.id;
    history.unshift(row);
    if (history.length > 300) history.pop();
    return row;
  }

  for (const course of courses) {
    const selections = [{ course, scope: "course", chapter: null },
      ...course.chapters.map(chapter => ({ course, scope: "chapter", chapter }))];
    selections.forEach((selection, index) => save(selection, assessment(selection), Date.now() - (3 - index) * 86400000));
  }

  // The demo explicitly knows which synthetic snapshots share the same scoring basis.
  for (const course of courses) {
    const selections = [{ course, scope: "course", chapter: null },
      { course, scope: "chapter", chapter: course.chapters[0] }];
    for (const selection of selections) {
      const { possible_on_attempted, total_questions, attempted_questions } = stats(selection.chapter);
      [50, 80, 65, 65, 65, null, 75].forEach((score, index) => {
        const row = save(selection, assessment(selection), Date.now() - (10 - index) * 86400000);
        Object.assign(row, {
          score_percent: score,
          earned_points: score === null ? null : possible_on_attempted * score / 100,
          possible_points: score === null ? null : possible_on_attempted,
          total_questions,
          attempted_questions,
          model_name: "local_v3",
          score_source: "fixture_openedx",
          score_basis_id: index === 6 ? "fixture-rubric-b" : "fixture-rubric-a",
          snapshot_fingerprint: index === 4 ? "fixture-3" : "fixture-" + index,
          data_changed: index !== 4,
        });
        if (index === 2) {
          const time = row.created_at;
          const plan = { id: nextPlanId++, course_id: row.course_id, scope: row.scope, chapter_id: row.chapter_id,
            history_id: row.id, learning_path: row.learning_path, created_at: time, updated_at: time,
            tasks: [{ id: 1, title: "Ôn lại bài đã làm", completed: true, note: "", updated_at: time },
              { id: 2, title: "Tự kiểm tra theo đề", completed: false, note: "", updated_at: time }] };
          plans.set(plan.id, plan);
        }
      });
    }
  }

  function complete(job) {
    if (job.result) return;
    const result = assessment(job.selection, job.blockId);
    const id = randomUUID();
    const row = save(job.selection, result);
    contexts.set(id, { result, expires: Date.now() + ttl, questions: 0 });
    job.result = {
      ...result, provider: "local_v3", assessment_context_id: id,
      history_id: row.id, evaluated_at: row.created_at, data_changed: row.data_changed, roadmap_source: row.roadmap_source,
    };
  }

  async function route(request, response, url) {
    const send = (status, data) => {
      response.writeHead(status, { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" });
      response.end(JSON.stringify(data));
    };
    const error = (status, detail) => send(status, { detail });
    const { pathname: path, searchParams: query } = url;
    const method = request.method;
    if (method === "GET" && path === "/api/me") return send(200, { username: "sinhvien_demo" });
    if (method === "GET" && path === "/api/me/courses") {
      return send(200, { course_details: courses.map(({ course_id, course_name }) => ({ course_id, course_name })) });
    }


    if (method === "GET" && path === "/api/me/course-content") {
      const course = courses.find(item => item.course_id === query.get("course_id"));
      if (!course) return error(403, "Bạn không có quyền xem khóa học demo này.");
      return send(200, { course_id: course.course_id, chapters: courseContent(course) });
    }

    if (method === "GET" && path.startsWith("/api/me/demo-lesson/")) {
      const id = path.slice("/api/me/demo-lesson/".length);
      const lesson = courses.map(course => findLesson(course, id)).find(Boolean);
      if (!lesson || lesson.locked) return error(404, "Bài học demo không còn khả dụng.");
      response.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
      // Only fixed titles and chapter names from the local mock catalog enter this HTML.
      return response.end(`<!doctype html><html lang="vi"><meta charset="utf-8"><title>Bài học demo</title>
        <main><p>DEMO – Dữ liệu giả lập</p><h1>${lesson.lesson_title}</h1>
        <p>Chương ${lesson.chapter_name}</p><p>Quay lại tab SmartLearning để cập nhật tiến độ.</p></main></html>`);
    }

    if (path === "/api/me/study-plans" || path.startsWith("/api/me/study-plans/")) {
      if (path === "/api/me/study-plans") {
        if (method === "GET") {
          const selection = findSelection(query);
          if (!selection) return error(400, "Phạm vi kế hoạch demo không hợp lệ.");
          const { course, scope, chapter } = selection;
          return send(200, { items: [...plans.values()].reverse().filter(plan =>
            plan.course_id === course.course_id && plan.scope === scope && plan.chapter_id === (chapter?.chapter_id ?? null)) });
        }
        if (method !== "POST") return error(405, "Phương thức không được hỗ trợ.");
        const key = request.headers["idempotency-key"];
        if (typeof key !== "string" || !/^[a-f0-9]{32}$/.test(key)) {
          return error(422, "Idempotency-Key demo không hợp lệ.");
        }
        const body = await readJson(request);
        if (!body || !Array.isArray(body.tasks) || body.tasks.length < 1 || body.tasks.length > 20 ||
            !body.tasks.every(title => typeof title === "string" && title.trim() && title.trim().length <= 160) ||
            Object.keys(body).some(key => !["course_id", "scope", "chapter_id", "history_id", "tasks", "roadmap_source", "step_ids"].includes(key))) {
          return error(422, "Nhiệm vụ demo không hợp lệ.");
        }
        const signature = JSON.stringify([body.course_id, body.scope, body.chapter_id ?? null,
          body.history_id, body.tasks.map(title => title.trim()), body.roadmap_source, body.step_ids]);
        const previous = planRequests.get(key);
        if (previous && previous.signature !== signature) {
          return error(409, "Yêu cầu lưu này đã được dùng với nội dung khác.");
        }
        const source = history.find(row => row.id === body.history_id);
        if (!source) return error(404, "Không tìm thấy bản đánh giá demo.");
        if (source.course_id !== body.course_id || source.scope !== body.scope || source.chapter_id !== (body.chapter_id ?? null)) {
          return error(400, "Bản đánh giá demo không thuộc phạm vi đã chọn.");
        }
        if (previous) return send(201, plans.get(previous.planId));
        const stepLinks = new Map(source.ora_results.flatMap(item => item.result.lo_trinh.flatMap(row =>
          row.steps.map(step => [step.id, {step_id: step.id, question_id: row.question_id, finding_ids: step.finding_ids}]))));
        if (body.roadmap_source != null || body.step_ids != null) {
          if (body.roadmap_source !== source.roadmap_source || !Array.isArray(body.step_ids) ||
              body.step_ids.length !== body.tasks.length ||
              body.step_ids.some(id => id !== null && !stepLinks.has(id)) ||
              new Set(body.step_ids.filter(Boolean)).size !== body.step_ids.filter(Boolean).length) {
            return error(422, "Nguồn lộ trình demo không hợp lệ.");
          }
        }
        const { course_id, scope, chapter_id, learning_path } = source;
        const timestamp = new Date().toISOString();
        const plan = { id: nextPlanId++, course_id, scope, chapter_id, history_id: source.id, learning_path,
          created_at: timestamp, updated_at: timestamp, tasks: body.tasks.map((title, index) => ({
            id: index + 1, title: title.trim(), note: "", completed: false, updated_at: timestamp,
            ...(body.step_ids?.[index] ? {roadmap: stepLinks.get(body.step_ids[index])} : {}),
          })) };
        plans.set(plan.id, plan);
        planRequests.set(key, { signature, planId: plan.id });
        return send(201, plan);
      }
      const match = /^\/api\/me\/study-plans\/(\d+)(?:\/tasks\/(\d+)(\/learning-link(?:\/open)?)?)?$/.exec(path);
      const plan = match && plans.get(Number(match[1]));
      if (!plan) return error(404, "Không tìm thấy kế hoạch demo.");
      if (method === "GET" && !match[2]) return send(200, plan);
      if (method === "GET" && match[3] === "/learning-link/open") {
        const task = plan.tasks.find(item => item.id === Number(match[2]));
        const course = courses.find(item => item.course_id === plan.course_id);
        const lesson = findLesson(course, task?.learning_link?.content_id);
        if (!lesson || lesson.locked) return error(404, "Bài học demo không còn khả dụng.");
        response.writeHead(303, { Location: "/api/me/demo-lesson/" + lesson.content_id, "Cache-Control": "no-store" });
        return response.end();
      }
      if (method !== "PATCH" || !match[2]) return error(405, "Phương thức không được hỗ trợ.");
      const task = plan.tasks.find(item => item.id === Number(match[2]));
      if (!task) return error(404, "Không tìm thấy nhiệm vụ demo.");
      const body = await readJson(request);
      if (match[3] === "/learning-link/open") return error(405, "Phương thức không được hỗ trợ.");
      if (match[3]) {
        if (!body || Object.keys(body).length !== 1 ||
            (body.content_id !== null && typeof body.content_id !== "string")) {
          return error(422, "Chỉ chấp nhận định danh bài học demo.");
        }
        let metadata = null;
        if (body.content_id !== null) {
          const course = courses.find(item => item.course_id === plan.course_id);
          const lesson = findLesson(course, body.content_id);
          if (!lesson || lesson.locked) return error(404, "Không tìm thấy bài học có thể xem trong khóa này.");
          metadata = { content_id: lesson.content_id, course_id: plan.course_id, chapter_id: lesson.chapter_id,
            chapter_name: lesson.chapter_name, title: lesson.lesson_title };
        }
        if (JSON.stringify(metadata) !== JSON.stringify(task.learning_link ?? null)) {
          plan.updated_at = new Date().toISOString();
          Object.assign(task, { learning_link: metadata, updated_at: plan.updated_at });
        }
        return send(200, plan);
      }
      if (!body || Object.keys(body).length === 0 ||
          ("completed" in body && typeof body.completed !== "boolean") ||
          ("note" in body && (typeof body.note !== "string" || body.note.length > 1000)) ||
          Object.keys(body).some(key => !["completed", "note"].includes(key))) {
        return error(422, "Tiến độ hoặc ghi chú demo không hợp lệ.");
      }
      plan.updated_at = new Date().toISOString();
      Object.assign(task, body, { updated_at: plan.updated_at });
      return send(200, plan);
    }

    const now = Date.now();
    for (const [id, job] of jobs) {
      if (job.ready <= now) complete(job);
      if (job.ready + ttl <= now) jobs.delete(id);
    }
    for (const [id, context] of contexts) {
      if (context.expires <= now) contexts.delete(id);
    }

    if ((method === "POST" && path === "/api/me/assistant/ask") ||
        (method === "GET" && path === "/api/me/assistant/status")) {
      const input = method === "POST" ? await readJson(request) : Object.fromEntries(query);
      const context = contexts.get(input?.assessment_context_id);
      if (scenario === "409" || !context || context.result.course_id !== input.course_id ||
          context.result.scope !== input.scope || context.result.chapter_id !== (input.chapter_id ?? null)) {
        return error(409, {
          code: input?.assessment_context_id ? "assessment_context_unavailable" : "assessment_context_required",
          message: "Ngữ cảnh demo đã hết hạn hoặc không hợp lệ. Hãy tạo lại đánh giá AI.",
        });
      }
      const remaining = assistantLimit - context.questions;
      if (method === "GET") return send(200, { ready: true, message: "Trợ lý đã sẵn sàng." });
      if (typeof input.question !== "string" || !input.question.trim() || input.question.length > 800) {
        return error(422, "Câu hỏi demo phải có từ 1 đến 800 ký tự.");
      }
      if (!remaining) return error(429, "Đã hết lượt hỏi trong ngữ cảnh demo này.");
      context.questions++;
      return send(200, {
        answer: `Gợi ý demo cho ${context.result.chapter_name || "toàn khóa"} · ${courses.find(course => course.course_id === context.result.course_id).course_name}.\n\n${context.result.learning_path}`,
        provider: "demo", remaining: remaining - 1,
      });
    }

    const detail = /^\/api\/me\/assessment-history\/(\d+)$/.exec(path);
    if (method === "GET" && detail) {
      const row = history.find(item => item.id === Number(detail[1]));
      return row ? send(200, row) : error(404, "Không tìm thấy bản ghi demo.");
    }
    if (method !== "GET" || !["chapters", "learning-results", "assessment-history", "assessment"]
      .some(endpoint => path === `/api/me/${endpoint}`)) return error(404, "API này không có trong Demo Mode.");

    const selection = findSelection(query);
    const pollId = query.get("v3_job");
    if (!selection) return error(pollId ? 404 : 400, "Phạm vi demo không hợp lệ.");
    const { course, scope, chapter } = selection;
    if (path.endsWith("/chapters")) return send(200, { chapters: course.chapters });
    if (path.endsWith("/learning-results")) return send(200, {
      ...stats(chapter), questions: learningQuestions(course, chapter),
      chapters: course.chapters, course_id: course.course_id, scope, chapter_id: chapter?.chapter_id ?? null,
    });
    if (path.endsWith("/assessment-history")) return send(200, {
      course_id: course.course_id, scope, chapter_id: chapter?.chapter_id ?? null,
      items: history.filter(row => row.course_id === course.course_id &&
        (!chapter || row.chapter_id === chapter.chapter_id)),
    });

    const blockId = query.get("block_id") || null;
    if (blockId && scope !== "chapter") return error(400, "Chọn chương trước khi phân tích một bài tự luận demo.");
    if (blockId && !learningQuestions(course, chapter).some(question =>
      question.block_id === blockId && question.question_type === "openassessment")) {
      return error(404, "Không tìm thấy bài tự luận trong khóa và chương demo đã chọn.");
    }
    const key = selectionKey(selection, blockId);
    const pending = (id) => send(202, { v3_job: id, detail: "Đang phân tích dữ liệu giả lập…" });
    if (pollId) {
      const job = jobs.get(pollId);
      if (!job || job.key !== key) return error(404, "Không tìm thấy lượt đánh giá demo.");
      return job.result ? send(200, job.result) : pending(pollId);
    }
    if (request.headers["x-smartlearning-v3"] !== "poll-v1") return error(409, "Hãy tải lại trang để nạp polling V3.");
    if (scenario === "429") return error(429, "Tài khoản demo đang có lượt đánh giá chưa hoàn tất.");
    if (scenario === "503") return error(503, "Hàng đợi demo đang đầy. Hãy thử lại sau.");
    for (const [id, job] of jobs) {
      if (!job.result) return job.key === key ? pending(id) :
        error(429, "Tài khoản demo đang có lượt đánh giá chưa hoàn tất.");
    }
    const id = randomUUID();
    jobs.set(id, { key, selection, blockId, ready: now + (scenario === "slow" ? 12000 : 1200) });
    return pending(id);
  }

  return {
    name: "smartlearning-student-demo",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const url = new URL(request.url, "http://127.0.0.1");
        if (!/^\/(api|auth)(\/|$)/.test(url.pathname)) return next();
        route(request, response, url).catch(() => {
          if (response.destroyed || response.headersSent) return;
          response.writeHead(500, { "Content-Type": "application/json", "Cache-Control": "no-store" });
          response.end(JSON.stringify({ detail: "Không thể xử lý yêu cầu demo." }));
        });
      });
    },
    transformIndexHtml() {
      return [{
        tag: "div", injectTo: "body-prepend",
        attrs: { style: "padding:6px 16px;background:#f0ebff;color:#49368c;font:600 13px system-ui;text-align:center" },
        children: `DEMO – Dữ liệu giả lập · ${scenario}`,
      }];
    },
  };
}

