
"""
SmartLearning Tutor Plugin
Open edX Tutor 22

CHUC NANG:

1. Learning MFE:
   Sinh vien xem AI Danh gia & Tu van.

2. Authoring MFE:
   Giang vien xem Thong ke & Bao cao.

3. Nut Thong ke trong Studio mo
   Dashboard RIENG cua SmartLearning.

Frontend:
    http://127.0.0.1:8000/teacher/dashboard

Khong sua du lieu khoa hoc, tai khoan,
bai tap hoac diem cua sinh vien.
"""

from tutormfe.hooks import (
    PLUGIN_SLOTS,
    FRONTEND_COMPAT_SLOTS,
)


# ==================================================
# 1. TAB AI DANH GIA & TU VAN CHO SINH VIEN
# ==================================================

SMARTLEARNING_STUDENT_TAB = (
    "learning",
    "org.openedx.frontend.learning.course_tab_links.v1",
    r"""
    {
      op: PLUGIN_OPERATIONS.Insert,

      widget: {
        id: 'smartlearning_ai_tab',
        priority: 80,
        type: DIRECT_PLUGIN,

        RenderWidget: () => {

          const match = window.location.pathname.match(
            /\/learning\/course\/([^/]+)/
          );

          if (!match) {
            return null;
          }

          let courseId = '';

          try {
            courseId = decodeURIComponent(match[1]);
          } catch (error) {
            return null;
          }

          const studentUrl =
            'http://127.0.0.1:8000/auth/login'
            + '?course_id='
            + encodeURIComponent(courseId);

          const metadataUrl =
            'http://local.openedx.io'
            + '/api/course_home/v1/course_metadata/'
            + encodeURIComponent(courseId);

          return (
            <a
              href={studentUrl}
              className="nav-link"

              style={{
                display: 'none',
                color: '#1765a7',
                fontWeight: 600,
                padding: '8px 12px',
                textDecoration: 'none'
              }}

              ref={(element) => {

                if (!element) {
                  return;
                }

                if (
                  element.dataset.slCourseId === courseId
                ) {
                  return;
                }

                element.dataset.slCourseId = courseId;
                element.style.display = 'none';

                fetch(metadataUrl, {
                  method: 'GET',
                  credentials: 'include',
                  headers: {
                    'Accept': 'application/json'
                  }
                })

                .then((response) => {

                  if (!response.ok) {
                    throw new Error(
                      'Metadata HTTP ' + response.status
                    );
                  }

                  return response.json();
                })

                .then((data) => {

                  if (
                    !element.isConnected ||
                    element.dataset.slCourseId !== courseId
                  ) {
                    return;
                  }

                  if (data.course_id !== courseId) {
                    return;
                  }

                  const username =
                    typeof data.username === 'string'
                      ? data.username.trim().toLowerCase()
                      : '';

                  const teacherUsernames = [
                    'admin',
                    'giangvien',
                    'giangvien1',
                    'giangvien2'
                  ];

                  const isTeacher =
                    teacherUsernames.includes(username)
                    || data.is_staff === true
                    || data.original_user_is_staff === true
                    || data.studio_access === true;

                  if (
                    data.is_enrolled === true
                    && !isTeacher
                  ) {
                    element.style.display = 'inline-block';
                  }

                })

                .catch((error) => {
                  console.warn(
                    '[SmartLearning] Student tab:',
                    error
                  );
                });

              }}
            >
              AI Đánh giá &amp; Tư vấn
            </a>
          );
        },
      },
    }
    """
)


# ==================================================
# 2. NUT THONG KE & BAO CAO TRONG STUDIO
# ==================================================

SMARTLEARNING_TEACHER_BUTTON = (
    "authoring",
    "org.openedx.frontend.authoring.course_outline_header_actions.v1",
    r"""
    {
      op: PLUGIN_OPERATIONS.Insert,

      widget: {
        id: 'smartlearning_teacher_statistics',
        priority: 50,
        type: DIRECT_PLUGIN,

        RenderWidget: () => {

          // Lay Course ID tu duong dan Studio.

          let courseId = '';

          try {

            const pathname = decodeURIComponent(
              window.location.pathname
            );

            const match = pathname.match(
              /course-v1:[A-Za-z0-9._+~%-]+/
            );

            if (match) {
              courseId = match[0];
            }

          } catch (error) {

            console.warn(
              '[SmartLearning] Course ID:',
              error
            );

          }

          // Chi hien nut khi dang mo khoa hoc.

          if (!courseId) {
            return null;
          }

          // QUAN TRONG:
          // Mo Dashboard SmartLearning moi,
          // khong mo Instructor Dashboard Open edX.

          const dashboardUrl =
            'http://127.0.0.1:8000'
            + '/teacher/dashboard'
            + '?course_id='
            + encodeURIComponent(courseId);

          return (
            <a
              href={dashboardUrl}
              target="_blank"
              rel="noopener noreferrer"

              title="Mở Dashboard Thống kê SmartLearning"

              style={{
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '8px',
                padding: '10px 15px',
                borderRadius: '7px',
                border: '1px solid #1765a7',
                backgroundColor: '#1765a7',
                color: '#ffffff',
                fontSize: '14px',
                fontWeight: 600,
                textDecoration: 'none',
                whiteSpace: 'nowrap',
                margin: '4px'
              }}
            >
              <span aria-hidden="true">
                📊
              </span>

              <span>
                Thống kê &amp; Báo cáo
              </span>
            </a>
          );
        },
      },
    }
    """
)


# ==================================================
# 3. DANG KY PLUGIN
# ==================================================

PLUGIN_SLOTS.add_item(
    SMARTLEARNING_STUDENT_TAB
)

FRONTEND_COMPAT_SLOTS.add_item(
    SMARTLEARNING_STUDENT_TAB
)


PLUGIN_SLOTS.add_item(
    SMARTLEARNING_TEACHER_BUTTON
)

FRONTEND_COMPAT_SLOTS.add_item(
    SMARTLEARNING_TEACHER_BUTTON
)
