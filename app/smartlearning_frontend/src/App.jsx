
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import "./App.css";
import SmartLearningChat from "./SmartLearningChat";
import HistoryPanel from "./HistoryPanel";
import StudyPlans from "./StudyPlans";
import OraReview from "./OraReview";
import CourseLearningPanel from "./CourseLearningPanel";


// ==========================================
// 1. CAU HINH
// ==========================================


const tabs = [["Tổng quan", "grid"], ["Đánh giá & Tư vấn", "spark"], ["Lịch sử đánh giá", "history"]];
const learningTabs = [
  ["Phân tích bài làm", "book", "Nhận xét từng bài và dẫn chứng cụ thể"],
  ["Đánh giá năng lực", "chart", "Kiến thức đã vững và nội dung cần củng cố"],
  ["Tư vấn học tập", "road", "Việc nên học tiếp và cách cải thiện"],
  ["Kế hoạch học tập", "history", "Theo dõi các bước bạn chọn thực hiện"],
];
const workspaceNav = [
  ["Tổng quan", "grid", 0, null],
  ["Phân tích bài làm", "book", 1, 0],
  ["Đánh giá năng lực", "chart", 1, 1],
  ["Tư vấn học tập", "road", 1, 2],
  ["Kế hoạch học tập", "history", 1, 3],
  ["Lịch sử đánh giá", "history", 2, null],
];

const iconPaths = {
  brand: "M3 10l9-5 9 5-9 5-9-5zm4 3v4c3 3 7 3 10 0v-4",
  spark: "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5L12 2z",
  book: "M4 5h6l2 2 2-2h6v13h-6l-2 2-2-2H4zM12 7v13",
  sliders: "M4 7h16M4 17h16M8 4v6m8 4v6",
  grid: "M4 4h6v6H4zm10 0h6v6h-6zM4 14h6v6H4zm10 0h6v6h-6z",
  road: "M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm12-10a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8 17h6a3 3 0 0 0 0-6h-4a2 2 0 0 1 0-4h6",
  history: "M3 12a9 9 0 1 1 3 7m-3-7V6m0 6h6m3-5v5l3 2",
  chart: "M4 4v16h16M8 16v-4m5 4V8m5 8v-6",
};

function DashboardIcon({ name }) {
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={iconPaths[name]} /></svg>;
}

const DEMO_MODE = import.meta.env.DEV && import.meta.env.SMARTLEARNING_DEMO === true;
const BACKEND_URL = "";


// ==========================================
// 2. HAM GOI FASTAPI
// ==========================================


async function getCourseAdvice(options = {}) {
  const signal = options.signal;

  let data = await getApiData("/api/me/course-advice", {
    ...options,
    headers: {
      ...(options.headers || {}),
      "X-SmartLearning-Advice": "poll-v1",
    },
  });

  const job = data?.advice_job;

  if (!job) return data;

  const deadline = Date.now() + 30 * 60 * 1000;

  while (data?.advice_job) {
    if (signal?.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }

    if (Date.now() >= deadline) {
      throw new Error(
        "Tư vấn đang mất nhiều thời gian. Bạn có thể thử nhận lại kết quả."
      );
    }

    await new Promise(resolve => setTimeout(resolve, 2500));

    if (signal?.aborted) {
      throw new DOMException("Aborted", "AbortError");
    }

    data = await getApiData(
      `/api/me/course-advice/jobs/${encodeURIComponent(job)}`,
      { signal, cache: "no-store" },
    );
  }

  return data;
}

async function getApiData(url, options = {}) {

  const response = await fetch(url, {
    cache: "no-store",
    credentials: "same-origin",
    ...options
  });

  if (!response.ok) {

    let message = `Lỗi HTTP ${response.status}`;

    try {

      const error = await response.json();

      if (typeof error.detail === "string") {
        message = error.detail;
        if (typeof error.request_id === "string" && /^[a-f0-9]{16}$/.test(error.request_id)) {
          message += ` (Mã đối chiếu: ${error.request_id})`;
        }
        if (Array.isArray(error.ora_items)) {
          const reasons = error.ora_items
            .filter(item => typeof item?.title === "string" && typeof item?.message === "string")
            .map(item => `${item.title}: ${item.message}`);
          if (reasons.length) message += ` ${reasons.join(" · ")}`;
        }
      }

    } catch {
      // Giu nguyen thong bao loi HTTP
    }

    throw new Error(message);
  }

  return response.json();
}


// ==========================================
// 3. GIAO DIEN SMARTLEARNING
// ==========================================

function matchesAssessment(result, { course_id, scope, chapter_id, block_id }) {
  return result != null && result.course_id === course_id &&
    result.scope === scope &&
    (result.chapter_id ?? null) === chapter_id &&
    (block_id ? result.selected_block_id === block_id : result.selected_block_id == null);
}

function App() {

  // Thong tin tai khoan Open edX
  const [planToOpen, setPlanToOpen] = useState(null);
  const [planDraftRequest, setPlanDraftRequest] = useState(null);
  const [planContext, setPlanContext] = useState(null);
  const [activeTab, setActiveTab] = useState(0);
  const [activeLearningTab, setActiveLearningTab] = useState(0);
  const [currentUser, setCurrentUser] = useState(null);
  const [courseAiProvider, setCourseAiProvider] = useState("qwen");
  const [qwenService, setQwenService] = useState({ enabled: false, available: false, model: null, loading: true });
  const activeCourseAdvice = useRef(null);

  // Danh sach khoa hoc tu Open edX
  const [courses, setCourses] = useState([]);

  // Khoa hoc dang duoc chon
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [assessmentScope, setAssessmentScope] = useState("course");
  const [selectedChapterId, setSelectedChapterId] = useState("");
  const [selectedOraBlockId, setSelectedOraBlockId] = useState("");
  const [chapters, setChapters] = useState([]);
  const [chaptersLoadedFor, setChaptersLoadedFor] = useState(null);
  const [chapterError, setChapterError] = useState("");
  const [chapterRetry, setChapterRetry] = useState(0);
  const [dataRetry, setDataRetry] = useState(0);

  // Ket qua hoc tap va AI
  const [learningData, setLearningData] = useState(null);
  const oraChoices = (learningData?.questions || []).filter(
    question => question.question_type === "openassessment" && question.block_id
  );
  const activeOraBlockId = oraChoices.some(question => question.block_id === selectedOraBlockId)
    ? selectedOraBlockId : (oraChoices[0]?.block_id || "");
  const [assessmentResult, setAiResult] = useState(null);
  const activeAssessment = useRef(null);
  const [courseInsights, setCourseInsights] = useState(null);
  const [courseAdvice, setCourseAdvice] = useState(null);
  const [courseAdviceLoading, setCourseAdviceLoading] = useState(false);
  const [courseAdviceError, setCourseAdviceError] = useState("");
  const [savedCourseAssessment, setSavedCourseAssessment] = useState(null);
  const [courseSnapshot, setCourseSnapshot] = useState(null);
  const [courseHistoryLoading, setCourseHistoryLoading] = useState(false);
  const [courseInsightsError, setCourseInsightsError] = useState("");
  const [loadingCourseInsights, setLoadingCourseInsights] = useState(false);
  const activeCourseInsights = useRef(null);
  const selection = {
    course_id: selectedCourseId,
    scope: assessmentScope,
    chapter_id: assessmentScope === "chapter" ? selectedChapterId : null,
    block_id: activeTab === 1 && activeLearningTab === 0 && assessmentScope === "chapter"
      ? activeOraBlockId || null : null,
  };
  const aiResult = matchesAssessment(assessmentResult, selection) ? assessmentResult : null;
  const [historyRefresh, setHistoryRefresh] = useState(0);

  useEffect(() => {
    const username = currentUser?.username;
    if (!username) return;
    const controller = new AbortController();
    const storageKey = `smartlearning-course-ai-provider:${encodeURIComponent(username)}`;
    let storedProvider = "gemini";
    try {
      storedProvider = window.localStorage.getItem(storageKey) === "gemini" ? "gemini" : "qwen";
    } catch { /* Keep the safe Gemini default. */ }
    Promise.resolve().then(() => {
      if (!controller.signal.aborted) setCourseAiProvider(storedProvider);
    });
    getApiData("/api/me/course-ai/status", { signal: controller.signal }).then(data => {
      setQwenService({ ...(data.providers?.qwen || {}), loading: false });
    }).catch(error => {
      if (error.name !== "AbortError") setQwenService({ enabled: false, available: false, loading: false });
    });
    return () => controller.abort();
  }, [currentUser?.username]);

  function changeCourseAiProvider(provider) {
    if (provider !== "gemini" && provider !== "qwen") return;
    if (provider === courseAiProvider) return;
    const pendingAssessment = activeCourseInsights.current;
    activeCourseInsights.current = null;
    pendingAssessment?.controller.abort();
    setLoadingCourseInsights(false);
    const pendingAdvice = activeCourseAdvice.current;
    activeCourseAdvice.current = null;
    pendingAdvice?.controller.abort();
    setCourseAdviceLoading(false);
    setCourseAiProvider(provider);
    if (currentUser?.username) {
      try {
        window.localStorage.setItem(`smartlearning-course-ai-provider:${encodeURIComponent(currentUser.username)}`, provider);
      } catch {
        // Provider selection still applies for this page view if storage is unavailable.
      }
    }
  }

  // Trang thai xu ly
  const [loadingUser, setLoadingUser] = useState(true);
  const [loadingData, setLoadingData] = useState(false);
  const [loadingAI, setLoadingAI] = useState(false);

  // Thong bao loi
  const [userError, setUserError] = useState("");
  const [dataError, setDataError] = useState("");
  const [aiError, setAiError] = useState("");

  useLayoutEffect(() => () => {
    const pending = activeAssessment.current;
    activeAssessment.current = null;
    pending?.controller.abort();
  }, [selectedCourseId, assessmentScope, selectedChapterId, selectedOraBlockId]);


  // ========================================
  // 4. LAY TAI KHOAN VA DANH SACH KHOA HOC
  // ========================================

  useEffect(() => {

    const controller = new AbortController();

    async function initialize() {

      try {

        setLoadingUser(true);
        setUserError("");

        // Lay tai khoan da dang nhap OAuth
        const me = await getApiData("/api/me", {
          signal: controller.signal
        });

        if (controller.signal.aborted) {
          return;
        }

        setCurrentUser(me);

        // Lay khoa hoc dang ghi danh
        const response = await getApiData(
          "/api/me/courses",
          { signal: controller.signal }
        );

        if (controller.signal.aborted) {
          return;
        }

        // Backend tra ve course_details
        const courseDetails = Array.isArray(
          response.course_details
        )
          ? response.course_details
          : (response.courses || []).map((id) => ({
              course_id: id,
              course_name: id
            }));

        setCourses(courseDetails);

        // Doc course_id trong URL neu duoc
        // chuyen tu tab AI cua Open edX
        const params = new URLSearchParams(
          window.location.search
        );

        const requestedCourseId = params.get("course_id");

        const exists = courseDetails.some(
          (course) => course.course_id === requestedCourseId
        );

        if (exists) {

          setSelectedCourseId(requestedCourseId);

        } else if (courseDetails.length === 1) {

          // Chi co 1 khoa hoc thi tu dong chon
          setSelectedCourseId(
            courseDetails[0].course_id
          );

        } else {

          // Nhieu khoa hoc: sinh vien tu chon
          setSelectedCourseId("");

        }

      } catch (error) {

        if (!controller.signal.aborted) {
          setUserError(error.message);
        }

      } finally {

        if (!controller.signal.aborted) {
          setLoadingUser(false);
        }

      }

    }

    initialize();

    return () => controller.abort();

  }, []);


  // ========================================
  // 5. XU LY KHI CHON KHOA HOC
  // ========================================

  function invalidateAssessment() {
    const pending = activeAssessment.current;
    activeAssessment.current = null;
    pending?.controller.abort();
    setLoadingAI(false);
    setAiResult(null);
    setAiError("");
  }

  function handleSelectCourse(courseId) {
    invalidateAssessment();
    const pendingInsights = activeCourseInsights.current;
    activeCourseInsights.current = null;
    pendingInsights?.controller.abort();
    const pendingAdvice = activeCourseAdvice.current;
    activeCourseAdvice.current = null;
    pendingAdvice?.controller.abort();
    setCourseInsights(null);
    setSavedCourseAssessment(null);
    setCourseSnapshot(null);
    setCourseInsightsError("");
    setLoadingCourseInsights(false);
    setCourseHistoryLoading(false);
    setPlanContext(null);
    setPlanDraftRequest(null);

    setSelectedCourseId(courseId);
    setAssessmentScope("course");
    setSelectedChapterId("");
    setSelectedOraBlockId("");
    setChapters([]);
    setChaptersLoadedFor(null);
    setChapterError("");
    setChapterError("");

    setLearningData(null);
    setDataError("");

    // Cap nhat URL ma khong tai lai trang
    const url = new URL(window.location.href);

    if (courseId) {
      url.searchParams.set("course_id", courseId);
    } else {
      url.searchParams.delete("course_id");
    }

    window.history.replaceState(
      {},
      "",
      url.toString()
    );

  }

  function handleAnalysisCourseChange(courseId) {
    handleSelectCourse(courseId);
    setAssessmentScope("chapter");
  }


  // Lay danh sach chuong that su tu cay noi dung Open edX.
  useEffect(() => {
    if (!selectedCourseId || loadingUser || userError || assessmentScope !== "chapter" ||
        chaptersLoadedFor === selectedCourseId) return;
    const controller = new AbortController();
    setChapterError("");
    const query = new URLSearchParams({ course_id: selectedCourseId });
    getApiData(`/api/me/chapters?${query.toString()}`, {
      signal: controller.signal,
    })
      .then((result) => {
        if (!controller.signal.aborted) {
          setChapters(result.chapters || []);
          setChaptersLoadedFor(selectedCourseId);
        }
      })
      .catch((error) => {
        if (!controller.signal.aborted) setChapterError(error.message);
      });
    return () => controller.abort();
  }, [selectedCourseId, loadingUser, userError, assessmentScope, chaptersLoadedFor, chapterRetry]);

  function openRelatedPlan(plan) {
    if (plan.course_id !== selectedCourseId) return;
    if (plan.scope !== assessmentScope || (plan.chapter_id ?? null) !== selection.chapter_id) {
      handleScopeChange(plan.scope);
      if (plan.scope === "chapter") handleChapterChange(plan.chapter_id);
    }
    const source = [courseInsights, aiResult].find(item => item?.history_id === plan.history_id);
    setPlanContext({ courseId: plan.course_id, scope: plan.scope,
      chapterId: plan.chapter_id ?? null, result: source ?? null });
    setPlanToOpen({ ...plan });
    setActiveTab(1);
    setActiveLearningTab(3);
  }

  function handleScopeChange(scope) {
    invalidateAssessment();
    setPlanContext(null);
    setAssessmentScope(scope);
    setSelectedChapterId("");
    setSelectedOraBlockId("");
    setLearningData(null);
  }

  function handleChapterChange(chapterId) {
    invalidateAssessment();
    setPlanContext(null);
    setSelectedChapterId(chapterId);
    setSelectedOraBlockId("");
    setLearningData(null);
  }

  // ========================================
  // 6. LAY DU LIEU DUNG KHOA HOC
  // ========================================

  useEffect(() => {

    if (!selectedCourseId || loadingUser || userError ||
        (assessmentScope === "chapter" && !selectedChapterId)) {
      setLearningData(null);
      setAiResult(null);
      setLoadingData(false);
      return;
    }

    const controller = new AbortController();

    async function loadLearningResults() {

      try {

        setLoadingData(true);
        setDataError("");

        setLearningData(null);
        setAiResult(null);

        const query = new URLSearchParams({
          course_id: selectedCourseId,
          scope: assessmentScope,
        });
        if (assessmentScope === "chapter") {
          query.set("chapter_id", selectedChapterId);
        }

        const data = await getApiData(
          `/api/me/learning-results?${query.toString()}`,
          { signal: controller.signal }
        );

        if (!controller.signal.aborted) {
          setLearningData(data);
          if (data.scope === "course") setCourseSnapshot(data);
        }

      } catch (error) {

        if (!controller.signal.aborted) {
          setDataError(error.message);
        }

      } finally {

        if (!controller.signal.aborted) {
          setLoadingData(false);
        }

      }

    }

    loadLearningResults();

    return () => controller.abort();

  }, [selectedCourseId, loadingUser, userError, assessmentScope, selectedChapterId, dataRetry]);

  useEffect(() => {
    if (!selectedCourseId || !courseSnapshot || courseSnapshot.course_id !== selectedCourseId) return;
    const controller = new AbortController();
    const courseId = selectedCourseId;
    async function restoreCourseAssessment() {
      setCourseHistoryLoading(true);
      try {
        const query = new URLSearchParams({ course_id: courseId, scope: "course", limit: "100" });
        const history = await getApiData(`/api/me/assessment-history?${query}`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const latest = history.items?.find(item => item.scope === "course" && item.course_id === courseId &&
          (item.course_ai?.provider || "gemini") === courseAiProvider);
        if (!latest) {
          setSavedCourseAssessment(null);
          return;
        }
        const detail = await getApiData(`/api/me/assessment-history/${latest.id}`, { signal: controller.signal });
        if (controller.signal.aborted || selectedCourseId !== courseId) return;
        const fresh = typeof detail.data_fingerprint === "string" &&
          detail.data_fingerprint === courseSnapshot.data_fingerprint;
        const restored = {
          history_id: detail.id,
          course_id: detail.course_id,
          scope: detail.scope,
          chapter_id: detail.chapter_id,
          assessment: detail.assessment,
          learning_path: detail.learning_path,
          competency: detail.result?.competency,
          course_ai: detail.result?.course_ai || detail.result?.competency?.ai_metadata || { provider: "gemini" },
          evaluated_at: detail.created_at,
          data_fingerprint: detail.data_fingerprint,
          restored_from_history: true,
          stale: !fresh,
        };
        setSavedCourseAssessment(restored);
        if ((detail.advice_variants?.[courseAiProvider]?.revision === 2 ||
             (courseAiProvider === "gemini" && detail.advice?.revision === 2)) && detail.result?.competency?.revision === 2) {
          try {
            const advice = await getCourseAdvice( { signal: controller.signal,
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ course_id: detail.course_id, history_id: detail.id,
                course_ai_provider: courseAiProvider }) });
            if (!controller.signal.aborted) setCourseAdvice(advice);
          } catch {
            if (!controller.signal.aborted) setCourseAdvice(null);
          }
        } else setCourseAdvice(null);
        if (fresh) setCourseInsights(current => current?.course_id === courseId &&
          (current.course_ai?.provider || "gemini") === courseAiProvider ? current : restored);
      } catch (error) {
        if (!controller.signal.aborted) setSavedCourseAssessment({ error: error.message });
      } finally {
        if (!controller.signal.aborted) setCourseHistoryLoading(false);
      }
    }
    restoreCourseAssessment();
    return () => controller.abort();
  }, [selectedCourseId, courseSnapshot, courseAiProvider]);

  // ========================================
  // 7. GOI GEMINI / AI ENGINE
  // ========================================

  async function handleGenerateAssessment(blockId = activeOraBlockId) {
    if (!selection.course_id || !learningData ||
        selection.scope !== "chapter" || !selection.chapter_id || !blockId) {
      return;
    }

    const previous = activeAssessment.current;
    const request = {
      selection: { ...selection, block_id: blockId },
      controller: new AbortController(),
    };
    activeAssessment.current = request;
    previous?.controller.abort();
    const { signal } = request.controller;
    const isCurrent = () => activeAssessment.current === request && !signal.aborted;

    setLoadingAI(true);
    setAiError("");

    try {
      const query = new URLSearchParams({
        course_id: request.selection.course_id,
        scope: request.selection.scope,
      });
      if (request.selection.scope === "chapter") {
        query.set("chapter_id", request.selection.chapter_id);
      }
      query.set("block_id", request.selection.block_id);

      const data = await getApiData(
        `/api/me/assessment?${query.toString()}`,
        { signal }
      );

      if (!isCurrent()) return;
      if (!matchesAssessment(data, request.selection)) {
        throw new Error("Kết quả đánh giá không thuộc phạm vi đang chọn.");
      }

      setAiResult(data);
      setHistoryRefresh((value) => value + 1);
    } catch (error) {
      if (isCurrent() && error.name !== "AbortError") {
        setAiError(error.message);
      }
    } finally {
      if (isCurrent()) {
        activeAssessment.current = null;
        setLoadingAI(false);
      }
    }
  }

  async function handleGenerateCourseInsights() {
    if (!selectedCourseId || loadingCourseInsights || activeCourseInsights.current) return;
    const previous = activeCourseInsights.current;
    const request = { course_id: selectedCourseId, provider: courseAiProvider, controller: new AbortController() };
    activeCourseInsights.current = request;
    previous?.controller.abort();
    const { signal } = request.controller;
    const isCurrent = () => activeCourseInsights.current === request && !signal.aborted &&
      selectedCourseId === request.course_id && courseAiProvider === request.provider;
    setLoadingCourseInsights(true);
    setCourseInsightsError("");
    try {
      const query = new URLSearchParams({ course_id: request.course_id, scope: "course",
        course_ai_provider: request.provider });
      const data = await getApiData(`/api/me/assessment?${query.toString()}`, { signal });
      if (!isCurrent()) return;
      if (!matchesAssessment(data, { course_id: request.course_id, scope: "course", chapter_id: null })) {
        throw new Error("Kết quả toàn khóa không khớp khóa học đang chọn.");
      }
      const currentResult = { ...data, data_fingerprint: data.data_fingerprint ?? null, stale: false };
      const actualProvider = currentResult.course_ai?.provider ?? currentResult.competency?.ai_metadata?.provider ?? "gemini";
      if (actualProvider !== request.provider) throw new Error("Provider trong kết quả không khớp lựa chọn đã gửi.");
      if (currentResult.data_fingerprint) {
        setCourseSnapshot(current => current?.course_id === selectedCourseId
          ? { ...current, data_fingerprint: currentResult.data_fingerprint } : current);
      }
      setCourseInsights(currentResult);
      setSavedCourseAssessment(currentResult);
      setCourseAdvice(null);
      setCourseAdviceError("");
      setHistoryRefresh(value => value + 1);
    } catch (error) {
      if (isCurrent() && error.name !== "AbortError") setCourseInsightsError(error.message);
    } finally {
      if (isCurrent()) {
        activeCourseInsights.current = null;
        setLoadingCourseInsights(false);
      }
    }
  }

  useEffect(() => () => {
    const pending = activeCourseInsights.current;
    activeCourseInsights.current = null;
    pending?.controller.abort();
  }, [selectedCourseId]);


  // ========================================
  // 8. THONG TIN KHOA HOC
  // ========================================

  const selectedCourse = courses.find(
    (course) => course.course_id === selectedCourseId
  );

  const courseName =
    selectedCourse?.course_name ||
    "Chưa chọn khóa học";


  // ========================================
  // 9. TINH TOAN CHI SO HOC TAP
  // ========================================

  const totalQuestions =
    learningData?.total_questions ?? 0;

  const completedQuestions =
    learningData?.attempted_questions ?? 0;

  const earned =
    learningData?.earned_on_attempted ?? 0;

  const possible =
    learningData?.possible_on_attempted ?? 0;

  const progress =
    totalQuestions > 0
      ? Math.round(
          (completedQuestions / totalQuestions) * 100
        )
      : 0;


  // ========================================
  // 10. DANG NHAP OPEN EDX
  // ========================================

  function handleLogin() {
    if (DEMO_MODE) return;

    window.location.href =
      `${BACKEND_URL}/auth/login`;

  }


  // ========================================
  // 11. GIAO DIEN
  // ========================================


  const scopeLabel = assessmentScope === "course" ? "Toàn khóa học" :
    chapters.find(chapter => chapter.chapter_id === selectedChapterId)?.chapter_name || "Chưa chọn chương";
  const hasData = Boolean(learningData && selectedCourseId && !loadingData);
  const coverage = aiResult?.ora_coverage;
  const hasCoverage = coverage && [coverage.evaluated, coverage.submitted, coverage.skipped]
    .every(value => Number.isInteger(value) && value >= 0);
  const status = loadingAI ? "Đang phân tích" : aiError ? "Có lỗi đánh giá" :
    aiResult ? "Đã có kết quả hợp lệ" : !hasData || !totalQuestions ? "Chưa đủ dữ liệu" : "Chưa phân tích";

  const courseResultCandidate = courseInsights?.course_id === selectedCourseId && courseInsights?.scope === "course"
    ? courseInsights : null;
  const courseResultProvider = courseResultCandidate?.course_ai?.provider ??
    courseResultCandidate?.competency?.ai_metadata?.provider ?? "gemini";
  const courseResult = courseResultProvider === courseAiProvider ? courseResultCandidate : null;
  const courseResultStale = Boolean(courseResult?.data_fingerprint && courseSnapshot?.data_fingerprint &&
    courseResult.data_fingerprint !== courseSnapshot.data_fingerprint) || Boolean(savedCourseAssessment?.stale);
  const competencyReady = Boolean(courseResult?.competency?.revision === 2 &&
    typeof courseResult.assessment === "string" && courseResult.assessment.trim() && !courseResultStale);
  const adviceContentProvider = courseAdvice?.ai_metadata?.components?.direction?.provider ??
    courseAdvice?.ai_metadata?.provider ?? "gemini";
  const adviceReady = Boolean(competencyReady && adviceContentProvider === courseAiProvider && courseAdvice?.revision === 2 &&
    courseAdvice.history_id === courseResult?.history_id && !courseResultStale);
  const courseAdvicePlanReady = Boolean(adviceReady && courseAdvice?.roadmap_source);

  function navigateWorkspace(tab, subtab = 0) {
    setActiveTab(tab);
    if (tab === 1) setActiveLearningTab(subtab);
    if (tab === 1 && subtab === 0 && assessmentScope !== "chapter") handleScopeChange("chapter");
    if (tab === 1 && subtab === 3) {
      setPlanContext({ courseId: selectedCourseId, scope: "course", chapterId: null,
        result: adviceReady ? courseResult : null });
    }
  }

  function changeTabOnKey(event, index) {
    const next = { ArrowRight: (index + 1) % tabs.length,
      ArrowLeft: (index + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setActiveTab(next);
    if (next === 1 && activeLearningTab === 0 && assessmentScope !== "chapter") {
      handleScopeChange("chapter");
    }
    event.currentTarget.parentElement.children[next].focus();
  }

  function changeLearningTabOnKey(event, index) {
    const next = { ArrowRight: (index + 1) % learningTabs.length,
      ArrowLeft: (index + learningTabs.length - 1) % learningTabs.length,
      Home: 0, End: learningTabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setActiveLearningTab(next);
    if (next === 0 && assessmentScope !== "chapter") handleScopeChange("chapter");
    event.currentTarget.parentElement.children[next].focus();
  }

  function createPlanFromCourseAdvice(steps) {
    if (!adviceReady || !steps?.roadmap_source) return;
    const planResult = { ...courseResult, learning_path: steps.direction,
      roadmap_source: steps.roadmap_source, course_advice: steps };
    const planSteps = steps.roadmap.map(phase => ({ ...phase, activity: phase.title }));
    setPlanContext({ courseId: selectedCourseId, scope: "course", chapterId: null, result: planResult });
    setPlanDraftRequest({ source: planResult, steps: planSteps, ora: null });
    navigateWorkspace(1, 3);
  }

  async function handleGenerateCourseAdvice() {
    if (!competencyReady || !courseResult?.history_id || courseAdviceLoading) return;
    const request = { courseId: selectedCourseId, historyId: courseResult.history_id,
      provider: courseAiProvider, controller: new AbortController() };
    activeCourseAdvice.current = request;
    const isCurrent = () => activeCourseAdvice.current === request && !request.controller.signal.aborted &&
      selectedCourseId === request.courseId && courseAiProvider === request.provider;
    setCourseAdviceLoading(true);
    setCourseAdviceError("");
    try {
      const data = await getCourseAdvice( { method: "POST",
        signal: request.controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ course_id: request.courseId, history_id: request.historyId,
          course_ai_provider: request.provider }) });
      if (!isCurrent()) return;
      const actualContentProvider = data.ai_metadata?.components?.direction?.provider ?? data.ai_metadata?.provider ?? "gemini";
      if (actualContentProvider !== request.provider) throw new Error("Provider trong tư vấn không khớp lựa chọn đã gửi.");
      setCourseAdvice(data);
      navigateWorkspace(1, 2);
    } catch (error) {
      if (isCurrent() && error.name !== "AbortError") setCourseAdviceError(error.message);
    } finally {
      if (activeCourseAdvice.current === request) {
        activeCourseAdvice.current = null;
        setCourseAdviceLoading(false);
      }
    }
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand"><span className="brand-icon"><DashboardIcon name="brand" /></span>
            <div><strong>SmartLearning</strong><small>AI Learning Assistant</small></div>
          </div>
          <div className="user-info"><span className="user-avatar" aria-hidden="true">
            {(currentUser?.username || "SV").slice(0, 2).toUpperCase()}
          </span><div><small>Tài khoản Open edX</small><strong>{currentUser?.username || "Chưa xác thực"}</strong></div></div>
        </div>
      </header>

      <main className={`main-content${activeTab === 1 ? " learning-workspace" : ""}`}>
        <div className="student-workspace">
          <aside className="student-sidebar" aria-label="Điều hướng không gian học tập">
            <div className="sidebar-heading"><span className="brand-icon"><DashboardIcon name="brand" /></span>
              <div><strong>Không gian học tập</strong><small>{courseName}</small></div></div>
            <nav className="student-nav" aria-label="Các chức năng">
              {workspaceNav.map(([label, icon, tab, subtab]) => {
                const selected = activeTab === tab && (tab !== 1 || activeLearningTab === subtab);
                const ready = (tab === 1 && subtab === 1 && competencyReady) ||
                  (tab === 1 && subtab === 2 && adviceReady) ||
                  (tab === 1 && subtab === 3 && courseAdvicePlanReady);
                return <button key={label} id={`workspace-nav-${tab}-${subtab ?? "overview"}`} type="button" className={selected ? "is-active" : ""}
                  aria-current={selected ? "page" : undefined} onClick={() => {
                    if (tab === 1 && subtab === 3) { setPlanDraftRequest(null); setPlanToOpen(null); }
                    navigateWorkspace(tab, subtab ?? 0);
                  }}>
                  <DashboardIcon name={icon} /><span>{label}</span>
                  {tab === 1 && subtab > 0 && <small className={ready ? "nav-ready" : "nav-pending"}>{ready ? "✓" : subtab + 1}</small>}
                </button>;
              })}
            </nav>
            {activeTab === 1 && <section className="workflow-steps" aria-label="Tiến trình đánh giá và tư vấn">
              <strong>Quy trình học tập</strong>
              <button type="button" onClick={() => navigateWorkspace(1, 1)}>
                <span className={competencyReady ? "step-done" : ""}>01</span><span>Đánh giá năng lực<small>
                  {loadingCourseInsights || courseHistoryLoading ? "Đang kiểm tra" : courseResultStale ? "Cần cập nhật" : competencyReady ? "Đã có kết quả" : "Chưa thực hiện"}
                </small></span>
              </button>
              <button type="button" onClick={() => navigateWorkspace(1, 2)}>
                <span className={adviceReady ? "step-done" : ""}>02</span><span>Tư vấn học tập<small>{adviceReady ? "Có tư vấn" : "Chờ đánh giá hợp lệ"}</small></span>
              </button>
              <button type="button" onClick={() => navigateWorkspace(1, 3)}>
                <span className={courseAdvicePlanReady ? "step-done" : ""}>03</span><span>Kế hoạch học tập AI<small>{courseAdvicePlanReady ? "Có bước tư vấn để chọn" : adviceReady ? "Bản lưu thiếu bước cấu trúc; có thể lập kế hoạch cá nhân" : "Chờ tư vấn hợp lệ"}</small></span>
              </button>
            </section>}
          </aside>
          <div className="student-content">
        {activeTab !== 1 && <section className="welcome">
          <div className="hero-copy">
            <span className="hero-label"><DashboardIcon name="spark" /> AI Đánh giá &amp; Cải thiện</span>
            <h1>Đánh giá năng lực &amp;<br className="hero-break" /> Tư vấn học tập</h1>
            <p>Khám phá kết quả học tập, nhận đánh giá từ AI và xây dựng lộ trình cải thiện phù hợp với năng lực của bạn.</p>
            <div className="hero-source"><DashboardIcon name="book" /> Dữ liệu từ Open edX</div>
          </div>
          <div className="hero-art" aria-hidden="true"><div className="hero-orbit"/><div className="hero-orbit inner"/><div className="hero-symbol"><DashboardIcon name="spark" /></div><i/><b/></div>
        </section>}

        {userError && <div className="error-message" role="alert">
          {DEMO_MODE ? "Không thể tải tài khoản hoặc khóa học giả lập." : "Không thể tải tài khoản hoặc khóa học."} {userError}
          <div>
            {DEMO_MODE ? (
              <button type="button" className="ai-button" onClick={() => window.location.reload()}>Tải lại demo</button>
            ) : (
              <button type="button" className="ai-button" onClick={handleLogin}>Đăng nhập Open edX</button>
            )}
          </div>
        </div>}
        {loadingUser && <div className="loading-message" role="status"><span className="spinner"/>Đang lấy thông tin từ Open edX…</div>}
        {!loadingUser && !userError && activeTab !== 1 && (
          <section className="surface scope-panel">
            <div className="section-heading"><span className="heading-icon"><DashboardIcon name="sliders" /></span>
              <div><h2>Thiết lập phạm vi đánh giá</h2><p>{selectedCourseId ? `${courseName} · ${scopeLabel}` : "Chọn khóa học từ tài khoản Open edX của bạn."}</p></div>
            </div>
            <div className="scope-grid">
              <label className="scope-field">Khóa học
                <select value={selectedCourseId} onChange={event => handleSelectCourse(event.target.value)}>
                  <option value="">Chọn khóa học</option>
                  {courses.map(course => <option key={course.course_id} value={course.course_id}>{course.course_name || course.course_id}</option>)}
                </select>
              </label>
              {selectedCourseId && <fieldset className="scope-field"><legend>Phạm vi</legend>
                <div className="scope-options">
                  <label><input type="radio" name="assessment-scope" checked={assessmentScope === "course"} onChange={() => handleScopeChange("course")} />Toàn khóa</label>
                  <label><input type="radio" name="assessment-scope" checked={assessmentScope === "chapter"} onChange={() => handleScopeChange("chapter")} />Theo chương</label>
                </div>
              </fieldset>}
              {selectedCourseId && assessmentScope === "chapter" && <label className="scope-field">Chương
                <select value={selectedChapterId} onChange={event => handleChapterChange(event.target.value)}>
                  <option value="">Chọn chương</option>
                  {chapters.map(chapter => <option key={chapter.chapter_id} value={chapter.chapter_id}>{chapter.chapter_name} ({chapter.question_count} bài)</option>)}
                </select>
              </label>}
            </div>
            {selectedCourseId && assessmentScope === "chapter" && chapterError &&
              <div className="error-message" role="alert">{chapterError}{" "}
                <button type="button" className="secondary-button" onClick={() => setChapterRetry(value => value + 1)}>Tải lại danh sách chương</button>
              </div>}
            {selectedCourseId && assessmentScope === "chapter" && !chapterError && chaptersLoadedFor !== selectedCourseId &&
              <p role="status">Đang tải danh sách chương từ Open edX…</p>}
            {selectedCourseId && assessmentScope === "chapter" && !chapterError && chaptersLoadedFor === selectedCourseId && chapters.length === 0 &&
              <p className="notice">Khóa học này chưa có chương để đánh giá.</p>}
            {courses.length === 0 && <p className="notice">Hiện chưa có khóa học đang ghi danh.</p>}
          </section>
        )}

        <div className="dashboard-tabs" role="tablist" aria-label="Nội dung đánh giá và tư vấn">
          {tabs.map(([label, icon], index) => <button key={label} type="button" role="tab"
            id={`learning-tab-${index}`} aria-controls={`learning-panel-${index}`}
            aria-selected={activeTab === index} tabIndex={activeTab === index ? 0 : -1}
            onClick={() => {
              setActiveTab(index);
              if (index === 1 && activeLearningTab === 0 && assessmentScope !== "chapter") {
                handleScopeChange("chapter");
              }
            }} onKeyDown={event => changeTabOnKey(event, index)}>
            <DashboardIcon name={icon} />{label}
          </button>)}
        </div>
        {activeTab === 1 && <article className="surface course-provider-card" aria-label="Lựa chọn mô hình AI"
          style={{ margin: "12px 0", padding: "14px 18px", display: "flex", flexWrap: "wrap", gap: "12px 24px", alignItems: "center", justifyContent: "space-between" }}>
          <label style={{ display: "flex", alignItems: "center", gap: 10, fontWeight: 700 }}>
            <input type="checkbox" checked={courseAiProvider === "qwen"}
              onChange={event => changeCourseAiProvider(event.target.checked ? "qwen" : "gemini")} />
            Sử dụng mô hình Qwen
          </label>
          <span role="status">
            Đang chọn: <strong>{courseAiProvider === "qwen" ? `Qwen${qwenService.model ? ` · ${qwenService.model}` : ""}` : "Gemini"}</strong>
            {courseAiProvider === "qwen" && (qwenService.loading ? " · đang kiểm tra dịch vụ" :
              qwenService.available ? " · dịch vụ sẵn sàng" : " · dịch vụ chưa khả dụng; yêu cầu sẽ báo lỗi, không tự chuyển Gemini")}
          </span>
          <small style={{ flexBasis: "100%" }}>Lựa chọn này chỉ áp dụng cho đánh giá năng lực toàn khóa và nội dung tư vấn; ORA, bài luyện tập, chatbot và các chức năng khác giữ nguyên provider hiện tại. Khi chọn Qwen, định hướng, phương pháp và lộ trình cải thiện đều do Qwen tạo. Gemini phụ trách phân tích bài tự luận, hỗ trợ giảng viên chấm bài và tạo kế hoạch học tập tự động. DeepSeek phụ trách chatbot.</small>
          <span>
            Kết quả đang xem: <strong>{courseAdvice?.ai_metadata?.components?.direction?.provider ||
              courseResult?.course_ai?.provider || courseResult?.competency?.ai_metadata?.provider || "chưa có"}</strong>
            {(courseAdvice?.ai_metadata?.components?.direction?.model || courseResult?.course_ai?.model) &&
              ` · ${courseAdvice?.ai_metadata?.components?.direction?.model || courseResult?.course_ai?.model}`}
          </span>
          <button type="button" className="secondary-button" disabled={qwenService.loading}
            onClick={() => {
              setQwenService(current => ({ ...current, loading: true }));
              getApiData("/api/me/course-ai/status").then(data => setQwenService({ ...(data.providers?.qwen || {}), loading: false }))
                .catch(() => setQwenService({ enabled: false, available: false, loading: false }));
            }}>Kiểm tra Qwen</button>
        </article>}

        <section role="tabpanel" id="learning-panel-0" aria-labelledby="learning-tab-0" tabIndex={0} hidden={activeTab !== 0}>
          {loadingData && <div className="loading-message" role="status"><span className="spinner"/>Đang tải kết quả học tập…</div>}
          {dataError && <p className="error-message" role="alert">Không thể tải dữ liệu. {dataError}</p>}
          {hasData && <div className="stats-grid">
            <article className="surface stat-card"><span className="heading-icon"><DashboardIcon name="book" /></span><h3>Bài tập đã có điểm</h3><strong>{completedQuestions}<small> / {totalQuestions}</small></strong><p>Trên tổng số câu hỏi trong phạm vi</p></article>
            <article className="surface stat-card"><span className="heading-icon violet"><DashboardIcon name="chart" /></span><h3>Điểm học tập</h3><strong>{earned}<small> / {possible}</small></strong><p>Điểm do Open edX ghi nhận</p></article>
            <article className="surface stat-card"><span className="heading-icon teal"><DashboardIcon name="road" /></span><h3>Tỷ lệ bài có lượt làm</h3><strong>{progress}%</strong><div className="progress-bar" aria-hidden="true"><div style={{width: `${progress}%`}} /></div><p>{completedQuestions}/{totalQuestions} bài trong phạm vi · Không phải tỷ lệ hoàn thành nội dung học</p></article>
          </div>}
          {hasData && totalQuestions > 0 && completedQuestions === 0 && <p className="notice" role="status">
            Đã tải danh sách {totalQuestions} bài, nhưng API hiện không có điểm cho bài nào trong phạm vi này.
            Đây là dữ liệu chưa có điểm, không phải kết quả 0 điểm. Hãy kiểm tra đúng tài khoản và trạng thái nộp/chấm bài.
          </p>}
          <button type="button" className="ai-button" onClick={() => {
            setActiveTab(1);
            if (activeLearningTab === 0 && assessmentScope !== "chapter") handleScopeChange("chapter");
            document.getElementById("workspace-nav-1-0")?.focus();
          }}>Mở các phương án Đánh giá &amp; Tư vấn</button>
        </section>
        <section role="tabpanel" id="learning-panel-1" aria-labelledby="learning-tab-1" tabIndex={0} hidden={activeTab !== 1}>
        <div className="dashboard-tabs learning-subtabs" role="tablist" aria-label="Đánh giá và tư vấn học tập">
          {learningTabs.map(([label, icon, description], index) => <button key={label} type="button" role="tab"
            id={`learning-subtab-${index}`} aria-controls={`learning-subpanel-${index}`}
            aria-selected={activeLearningTab === index} tabIndex={activeLearningTab === index ? 0 : -1}
            onClick={() => {
              setActiveLearningTab(index);
              if (index === 0 && assessmentScope !== "chapter") handleScopeChange("chapter");
            }} onKeyDown={event => changeLearningTabOnKey(event, index)}>
            <span className={`learning-subtab-icon learning-subtab-icon-${index}`}><DashboardIcon name={icon} /></span>
            <span className="learning-subtab-copy"><strong>{label}</strong><small>{description}</small></span>
          </button>)}
        </div>

        <section role="tabpanel" id="learning-subpanel-0" aria-labelledby="learning-subtab-0" tabIndex={0}
          hidden={activeTab !== 1 || activeLearningTab !== 0}>
          <article className="surface analysis-action">
            <div className="section-heading"><span className="heading-icon violet"><DashboardIcon name="spark" /></span>
              <div><h2>Phân tích một bài tự luận</h2><p>Chọn khóa học, chương và bài ORA cần nhận xét.</p></div>
            </div>
            <div className="assessment-flow-controls">
              <label className="scope-field">Khóa học
                <select value={selectedCourseId} onChange={event => handleAnalysisCourseChange(event.target.value)}>
                  <option value="">Chọn khóa học</option>
                  {courses.map(course => <option key={course.course_id} value={course.course_id}>{course.course_name || course.course_id}</option>)}
                </select>
              </label>
              <label className="scope-field">Chương
                <select value={selectedChapterId} disabled={!selectedCourseId || chaptersLoadedFor !== selectedCourseId || chapters.length === 0}
                  onChange={event => handleChapterChange(event.target.value)}>
                  <option value="">{chaptersLoadedFor === selectedCourseId && chapters.length === 0 ? "Không có chương" : "Chọn chương"}</option>
                  {chapters.map(chapter => <option key={chapter.chapter_id} value={chapter.chapter_id}>{chapter.chapter_name}</option>)}
                </select>
              </label>
              <label className="scope-field">Bài tự luận (ORA)
                <select value={activeOraBlockId} disabled={!hasData || !oraChoices.length}
                  onChange={event => {
                    invalidateAssessment();
                    setSelectedOraBlockId(event.target.value);
                  }}>
                  <option value="">{loadingData ? "Đang tải bài…" : "Chọn bài tự luận"}</option>
                  {oraChoices.map(question => <option key={question.block_id} value={question.block_id}>
                    {question.question_title || question.topic || question.block_id}
                  </option>)}
                </select>
              </label>
            </div>
            <div className="analysis-controls">
              <span className="status-pill" role="status">{loadingAI && <span className="spinner"/>}{status}</span>
              <button className="ai-button" type="button" onClick={() => handleGenerateAssessment(activeOraBlockId)} disabled={!hasData || !activeOraBlockId || loadingAI}>
                {loadingAI ? "Đang phân tích bài…" : aiResult ? "Phân tích lại bài này" : "Phân tích bài tự luận"}
              </button>
            </div>
            {chapterError && <div className="error-message" role="alert">{chapterError}{" "}
              <button type="button" className="secondary-button" onClick={() => setChapterRetry(value => value + 1)}>Tải lại danh sách chương</button>
            </div>}
            {loadingData && <p role="status">Đang tải kết quả học tập từ Open edX…</p>}
            {dataError && <div className="error-message" role="alert">{dataError}{" "}
              <button type="button" className="secondary-button" onClick={() => setDataRetry(value => value + 1)}>Tải lại kết quả học tập</button>
            </div>}
            {hasData && oraChoices.length === 0 && <p className="notice">Chương này không có bài tự luận ORA để phân tích.</p>}
            {aiError && <p className="error-message" role="alert">{aiError}</p>}
          </article>
          {aiResult?.model && (
            <p className="notice">Nhận xét AI tham khảo ({aiResult.model}). Điểm chính thức lấy từ Open edX.</p>
          )}
          {aiResult && Array.isArray(aiResult.ora_items) && <OraReview
            key={JSON.stringify([selection, aiResult.assessment_context_id, aiResult.history_id])}
            result={aiResult} learningData={learningData} loadingAI={loadingAI}
            courseId={selectedCourseId} scope={assessmentScope} chapterId={selection.chapter_id}
            onReassess={() => handleGenerateAssessment(activeOraBlockId)} onViewPlans={() => {
              setPlanContext({ courseId: selectedCourseId, scope: aiResult.scope,
                chapterId: aiResult.chapter_id ?? null, result: aiResult });
              setActiveTab(1);
              setActiveLearningTab(3);
              document.getElementById("workspace-nav-1-3")?.focus();
            }} onPlan={(steps, ora) => {
              setPlanContext({ courseId: selectedCourseId, scope: aiResult.scope,
                chapterId: aiResult.chapter_id ?? null, result: aiResult });
              setPlanDraftRequest({ source: aiResult, steps, ora });
              setActiveTab(1);
              setActiveLearningTab(3);
              document.getElementById("workspace-nav-1-3")?.focus();
            }} />}
          {aiResult && <details className="surface report-card">
            <summary>{Array.isArray(aiResult.ora_items) ? "Xem bản tóm tắt học tập" : "Xem kết quả dạng văn bản"}</summary>
            <h3>Đánh giá</h3><div className="result-content">{aiResult.assessment}</div>
            <h3>Lộ trình</h3><div className="result-content">{aiResult.learning_path}</div>
          </details>}
          {hasCoverage && <article className="surface coverage-card">
            <div className="section-heading"><span className="heading-icon"><DashboardIcon name="chart" /></span><div>
              <h2>Phạm vi AI đã phân tích</h2>
              <p><strong>{coverage.evaluated}/{coverage.submitted}</strong> bản ghi ORA được phân tích · {coverage.skipped} chưa phân tích</p>
              {Number.isInteger(coverage.failed) && <p>
                {coverage.failed} lỗi · {coverage.insufficient} chưa đủ căn cứ · {coverage.not_processed} chưa xử lý
              </p>}
              <p>Mẫu số là số bản ghi ORA mà hệ thống nhận diện. Tổng số bài đã nộp trên Open edX có thể khác.</p>
            </div></div>
          </article>}
        </section>

        <section role="tabpanel" id="learning-subpanel-1" aria-labelledby="learning-subtab-1" tabIndex={0}
          hidden={activeTab !== 1 || activeLearningTab !== 1}>
          {selectedCourseId ? <CourseLearningPanel mode="competency" result={courseResult}
            courseName={courseName} stale={courseResultStale} loading={loadingCourseInsights || courseHistoryLoading}
            error={courseAdviceError || courseInsightsError || (savedCourseAssessment?.error ?? "")} onRefresh={handleGenerateCourseInsights}
            onAdvice={handleGenerateCourseAdvice} /> :
            <div className="surface empty-state"><p>Chọn khóa học để đánh giá năng lực trên phạm vi toàn khóa.</p></div>}
        </section>

        <section role="tabpanel" id="learning-subpanel-2" aria-labelledby="learning-subtab-2" tabIndex={0}
          hidden={activeTab !== 1 || activeLearningTab !== 2}>
          {selectedCourseId ? (competencyReady ? <CourseLearningPanel mode="advice" result={courseResult}
            advice={adviceReady ? courseAdvice : null} courseName={courseName} loading={loadingCourseInsights}
            adviceLoading={courseAdviceLoading} error={courseAdviceError || courseInsightsError}
            stale={courseResultStale} onAdvice={handleGenerateCourseAdvice} onRefresh={() => navigateWorkspace(1, 1)}
            onMakePlan={createPlanFromCourseAdvice} /> : <section className="surface workflow-gate" aria-labelledby="advice-gate-title">
              <span className="workflow-number">02</span><h2 id="advice-gate-title">Tư vấn dựa trên kết quả đánh giá</h2>
              <p>{courseResultStale ? "Dữ liệu học tập đã thay đổi. Hãy đánh giá lại để nhận tư vấn phù hợp với kết quả mới." : "Hãy hoàn thành đánh giá năng lực toàn khóa trước. Tư vấn sẽ sử dụng kết quả của đúng khóa học đang chọn."}</p>
              <button type="button" className="ai-button" onClick={() => navigateWorkspace(1, 1)}>{courseResultStale ? "Cập nhật đánh giá năng lực" : "Đi tới đánh giá năng lực"}</button>
            </section>) :
            <div className="surface empty-state"><p>Chọn khóa học để nhận tư vấn học tập trên phạm vi toàn khóa.</p></div>}
        </section>
        <section role="tabpanel" id="learning-subpanel-3" aria-labelledby="learning-subtab-3" tabIndex={0}
          hidden={activeTab !== 1 || activeLearningTab !== 3}>
          {selectedCourseId && !loadingUser && !userError ? (() => {
            const activePlanContext = planContext?.courseId === selectedCourseId ? planContext : {
              courseId: selectedCourseId,
              scope: assessmentScope,
              chapterId: selection.chapter_id,
              result: assessmentScope === "course" && adviceReady ? courseResult : aiResult,
            };
            const planResult = activePlanContext.result;
            return <StudyPlans key={JSON.stringify([activePlanContext.courseId, activePlanContext.scope, activePlanContext.chapterId])}
              courseId={activePlanContext.courseId} scope={activePlanContext.scope}
              chapterId={activePlanContext.chapterId} result={planResult}
              draftRequest={planDraftRequest?.source === planResult ? planDraftRequest : null}
              requestedPlan={planToOpen} />;
          })() : <div className="surface empty-state"><p>Chọn khóa học để xem kế hoạch học tập.</p></div>}
        </section>
        </section>

        <section role="tabpanel" id="learning-panel-2" aria-labelledby="learning-tab-2" tabIndex={0} hidden={activeTab !== 2}>
          {selectedCourseId && !loadingUser && !userError ? <HistoryPanel courseId={selectedCourseId}
            scope={assessmentScope} chapterId={selectedChapterId} refreshKey={historyRefresh} active={activeTab === 2} onOpenPlan={openRelatedPlan} /> :
            <div className="surface empty-state"><DashboardIcon name="history"/><h2>Lịch sử đánh giá &amp; Tiến trình học tập</h2><p>Chọn khóa học để xem lịch sử đánh giá.</p></div>}
        </section>
          </div>
        </div>
      </main>

      {aiResult && selectedCourseId && !loadingAI && <div className={activeTab === 1 ? "learning-chat" : undefined}>
        <SmartLearningChat
          key={`${selectedCourseId}-${assessmentScope}-${selectedChapterId}`}
          courseId={selectedCourseId}
          courseName={courseName}
          assessment={aiResult}
        />
      </div>}
      <footer className="footer">SmartLearning AI · Hỗ trợ học tập</footer>
    </div>
  );
}

export default App;

