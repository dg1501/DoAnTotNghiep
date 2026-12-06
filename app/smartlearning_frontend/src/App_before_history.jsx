
import { useEffect, useState } from "react";
import "./App.css";
import SmartLearningChat from "./SmartLearningChat";


// ==========================================
// 1. CAU HINH
// ==========================================

const BACKEND_URL = "http://127.0.0.1:8000";


// ==========================================
// 2. HAM GOI FASTAPI
// ==========================================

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

function App() {

  // Thong tin tai khoan Open edX
  const [currentUser, setCurrentUser] = useState(null);

  // Danh sach khoa hoc tu Open edX
  const [courses, setCourses] = useState([]);

  // Khoa hoc dang duoc chon
  const [selectedCourseId, setSelectedCourseId] = useState("");
  const [assessmentScope, setAssessmentScope] = useState("course");
  const [selectedChapterId, setSelectedChapterId] = useState("");
  const [chapters, setChapters] = useState([]);
  const [chapterError, setChapterError] = useState("");

  // Ket qua hoc tap va AI
  const [learningData, setLearningData] = useState(null);
  const [aiResult, setAiResult] = useState(null);

  // Trang thai xu ly
  const [loadingUser, setLoadingUser] = useState(true);
  const [loadingData, setLoadingData] = useState(false);
  const [loadingAI, setLoadingAI] = useState(false);

  // Thong bao loi
  const [userError, setUserError] = useState("");
  const [dataError, setDataError] = useState("");
  const [aiError, setAiError] = useState("");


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

  function handleSelectCourse(courseId) {

    setSelectedCourseId(courseId);
    setAssessmentScope("course");
    setSelectedChapterId("");
    setChapters([]);
    setChapterError("");

    setLearningData(null);
    setAiResult(null);

    setDataError("");
    setAiError("");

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


  // Lay danh sach chuong that su tu cay noi dung Open edX.
  useEffect(() => {
    if (!selectedCourseId || loadingUser || userError) {
      setChapters([]);
      return;
    }
    const controller = new AbortController();
    setChapterError("");
    const query = new URLSearchParams({ course_id: selectedCourseId });
    getApiData(`/api/me/chapters?${query.toString()}`, {
      signal: controller.signal,
    })
      .then((result) => {
        if (!controller.signal.aborted) setChapters(result.chapters || []);
      })
      .catch((error) => {
        if (!controller.signal.aborted) setChapterError(error.message);
      });
    return () => controller.abort();
  }, [selectedCourseId, loadingUser, userError]);

  function handleScopeChange(scope) {
    setAssessmentScope(scope);
    setSelectedChapterId("");
    setLearningData(null);
    setAiResult(null);
    setAiError("");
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

  }, [selectedCourseId, loadingUser, userError, assessmentScope, selectedChapterId]);


  // ========================================
  // 7. GOI GEMINI / AI ENGINE
  // ========================================

  async function handleGenerateAssessment() {

    if (
      !selectedCourseId ||
      !learningData ||
      loadingAI
    ) {
      return;
    }

    try {

      setLoadingAI(true);
      setAiError("");

      const query = new URLSearchParams({
        course_id: selectedCourseId,
        scope: assessmentScope,
      });
      if (assessmentScope === "chapter") {
        query.set("chapter_id", selectedChapterId);
      }

      const data = await getApiData(
        `/api/me/assessment?${query.toString()}`
      );

      setAiResult(data);

    } catch (error) {

      setAiError(error.message);

    } finally {

      setLoadingAI(false);

    }

  }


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

    window.location.href =
      `${BACKEND_URL}/auth/login`;

  }


  // ========================================
  // 11. GIAO DIEN
  // ========================================

  return (

    <div className="app">

      {/* THANH TREN */}

      <header className="topbar">

        <div className="brand">

          <div className="brand-icon">
            SL
          </div>

          <div>

            <h2>SmartLearning</h2>

            <span>
              Hệ thống AI hỗ trợ học tập
            </span>

          </div>

        </div>

        <div className="user-info">

          <span className="user-avatar">
            SV
          </span>

          <span>
            {currentUser?.username || "Chưa xác thực"}
          </span>

        </div>

      </header>


      {/* NOI DUNG CHINH */}

      <main className="main-content">

        <div className="breadcrumb">
          Trang chủ / Khóa học / Đánh giá & Tư vấn
        </div>


        {/* GIOI THIEU */}

        <section className="welcome">

          <span className="tag">
            SMARTLEARNING AI
          </span>

          <h1>
            Đánh giá & Tư vấn học tập
          </h1>

          <p>
            Theo dõi kết quả học tập và nhận tư vấn
            lộ trình học tập phù hợp với năng lực.
          </p>

          <div className="course-name">
            Môn học: {courseName}
          </div>

        </section>


        {/* THONG BAO */}

        {/* LOI XAC THUC */}

        {userError && (

          <div className="error-message">

            Không thể tải tài khoản hoặc khóa học:
            {" "}{userError}

            <div style={{ marginTop: "12px" }}>

              <button
                className="ai-button"
                onClick={handleLogin}
              >
                Đăng nhập Open edX
              </button>

            </div>

          </div>

        )}


        {/* DANG TAI DANH SACH KHOA HOC */}

        {loadingUser && (

          <div className="loading-message">
            Đang lấy thông tin từ Open edX...
          </div>

        )}


        {/* CHON KHOA HOC */}

        {!loadingUser && !userError && (

          <section
            className="action-panel"
            style={{ marginBottom: "24px" }}
          >

            <div>

              <h3>
                Chọn khóa học cần đánh giá
              </h3>

              <p>
                Hệ thống lấy danh sách khóa học từ
                tài khoản Open edX đang đăng nhập.
              </p>

            </div>

            <select
              value={selectedCourseId}
              onChange={(event) =>
                handleSelectCourse(event.target.value)
              }
              aria-label="Chọn khóa học"
              style={{
                minWidth: "280px",
                maxWidth: "100%",
                padding: "12px",
                borderRadius: "8px",
                border: "1px solid #ccd6e4",
                fontSize: "15px",
                backgroundColor: "#ffffff",
                color: "#173b72"
              }}
            >

              <option value="">
                -- Chọn khóa học --
              </option>

              {courses.map((course) => (

                <option
                  key={course.course_id}
                  value={course.course_id}
                >
                  {course.course_name || course.course_id}
                </option>

              ))}

            </select>

          </section>

        )}


        {/* CHON PHAM VI DANH GIA */}
        {!loadingUser && !userError && selectedCourseId && (
          <section className="action-panel" style={{ marginBottom: "24px", display: "block" }}>
            <h3>Phạm vi đánh giá</h3>
            <p>Chọn đánh giá toàn bộ khóa học hoặc chỉ một chương.</p>
            <div style={{ display: "flex", gap: "20px", flexWrap: "wrap", margin: "12px 0" }}>
              <label>
                <input type="radio" name="assessment-scope" value="course"
                  checked={assessmentScope === "course"}
                  onChange={() => handleScopeChange("course")} />{" "}
                Toàn bộ khóa học
              </label>
              <label>
                <input type="radio" name="assessment-scope" value="chapter"
                  checked={assessmentScope === "chapter"}
                  onChange={() => handleScopeChange("chapter")} />{" "}
                Theo chương
              </label>
            </div>
            {assessmentScope === "chapter" && (
              <div>
                <select aria-label="Chọn chương" value={selectedChapterId}
                  onChange={(event) => {
                    setSelectedChapterId(event.target.value);
                    setLearningData(null);
                    setAiResult(null);
                    setAiError("");
                  }}
                  style={{ minWidth: "280px", maxWidth: "100%", padding: "12px",
                    borderRadius: "8px", border: "1px solid #ccd6e4" }}>
                  <option value="">-- Chọn chương cần đánh giá --</option>
                  {chapters.map((chapter) => (
                    <option value={chapter.chapter_id} key={chapter.chapter_id}>
                      {chapter.chapter_name} ({chapter.question_count} bài)
                    </option>
                  ))}
                </select>
                {chapterError && <div className="error-message">{chapterError}</div>}
                <p>Điểm và nhận xét chỉ áp dụng cho chương đã chọn, không đại diện cho toàn khóa học.</p>
              </div>
            )}
          </section>
        )}

        {/* CHUA CHON KHOA HOC */}

        {!loadingUser &&
          !userError &&
          courses.length > 1 &&
          !selectedCourseId && (

          <div className="demo-notice">

            Bạn đang tham gia nhiều khóa học.
            Hãy chọn một khóa học để AI phân tích
            đúng dữ liệu của môn học đó.

          </div>

        )}


        {/* KHONG CO KHOA HOC */}

        {!loadingUser &&
          !userError &&
          courses.length === 0 && (

          <div className="demo-notice">
            Hiện chưa có khóa học đang ghi danh.
          </div>

        )}


        {/* DANG TAI DU LIEU */}

        {loadingData && (

          <div className="loading-message">
            Đang tải kết quả học tập của khóa học...
          </div>

        )}


        {/* LOI DU LIEU */}

        {dataError && (

          <div className="error-message">

            Không thể tải dữ liệu: {dataError}

          </div>

        )}


        {/* CHI HIEN THI KHI CO DU LIEU */}

        {learningData &&
          selectedCourseId &&
          !loadingData && (

          <>

            {/* THONG KE */}

            <section className="stats-grid">

              <div className="stat-card">

                <span>
                  Bài tập đã có điểm
                </span>

                <h2>
                  {completedQuestions}
                  <small>/{totalQuestions}</small>
                </h2>

                <p>
                  Trên tổng số câu hỏi
                </p>

              </div>


              <div className="stat-card">

                <span>
                  Điểm trên bài đã có điểm
                </span>

                <h2>
                  {earned}
                  <small>/{possible}</small>
                </h2>

                <p>
                  Không tính câu chưa thực hiện
                </p>

              </div>


              <div className="stat-card">

                <span>
                  Tiến độ hoàn thành
                </span>

                <h2>
                  {progress}%
                </h2>

                <div className="progress-bar">

                  <div
                    className="progress-fill"
                    style={{
                      width: `${progress}%`
                    }}
                  />

                </div>

              </div>

            </section>


            {/* HAI KET QUA AI */}

            <section className="result-grid">

              {/* DANH GIA HOC TAP */}

              <article className="result-card">

                <div className="card-heading">

                  <div className="heading-icon assessment-icon">
                    01
                  </div>

                  <div>

                    <h2>
                      Đánh giá học tập
                    </h2>

                    <p>
                      Phân tích kết quả và năng lực học tập
                    </p>

                  </div>

                </div>

                <div className="result-content">

                  {aiResult?.assessment ||
                    "Chưa có đánh giá AI. Nhấn nút bên dưới để bắt đầu phân tích."}

                </div>

              </article>


              {/* TU VAN LO TRINH */}

              <article className="result-card">

                <div className="card-heading">

                  <div className="heading-icon path-icon">
                    02
                  </div>

                  <div>

                    <h2>
                      Tư vấn lộ trình học tập
                    </h2>

                    <p>
                      Đề xuất nội dung và kế hoạch học tập
                    </p>

                  </div>

                </div>

                <div className="result-content">

                  {aiResult?.learning_path ||
                    "Chưa có tư vấn lộ trình. AI sẽ đề xuất kế hoạch dựa trên kết quả học tập của khóa học được chọn."}

                </div>

              </article>

            </section>


            {/* NUT PHAN TICH AI */}

            <section className="action-panel">

              <div>

                <h3>
                  Phân tích kết quả học tập bằng AI
                </h3>

                <p>
                  AI phân tích dữ liệu học tập
                  trong phạm vi đang được chọn.
                </p>

              </div>

              <button
                className="ai-button"
                onClick={handleGenerateAssessment}
                disabled={
                  !learningData ||
                  !selectedCourseId ||
                  loadingAI
                }
              >

                {loadingAI
                  ? "AI đang phân tích..."
                  : aiResult
                    ? "Phân tích lại"
                    : "Nhận đánh giá AI"
                }

              </button>

            </section>


            {/* LOI AI */}

            {aiError && (

              <div className="error-message">
                Lỗi phân tích AI: {aiError}
              </div>

            )}

          </>

        )}

      </main>


      {/* TRO LY AI N8N - CHAT NOI */}
      {aiResult && selectedCourseId && !loadingAI && (
        <SmartLearningChat
          key={`${selectedCourseId}-${assessmentScope}-${selectedChapterId}`}
          courseId={selectedCourseId}
          courseName={courseName}
          assessment={aiResult}
        />
      )}

      {/* CHAN TRANG */}

      <footer className="footer">
        SmartLearning AI - Hệ thống đánh giá
        và tư vấn học tập
      </footer>

    </div>

  );
}

export default App;
