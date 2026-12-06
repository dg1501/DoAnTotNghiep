
"""
SmartLearning Tutor Plugin
Open edX Tutor 22

CHUC NANG:

1. Learning MFE:
   Sinh vien xem AI Danh gia & Tu van.

2. Authoring MFE:
   Giang vien mo trang Thong ke & Bao cao.

3. Dashboard giang vien:
   - Khong co dinh course_id.
   - Giang vien chon khoa hoc minh phu trach.
   - FastAPI kiem tra quyen truy cap du lieu.

4. Dang nhap theo vai tro:
   - Admin -> LMS Administration.
   - Giang vien -> Studio.
   - Sinh vien -> Learner Dashboard.
   - Giu nguyen cac URL next cu the.

Khong sua du lieu khoa hoc, tai khoan,
bai tap hoac diem cua sinh vien.
"""

from tutor import hooks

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

          if (!courseId) {
            return null;
          }

          const dashboardUrl =
            'http://127.0.0.1:8000/teacher/dashboard';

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
# 3. DANG KY HAI MFE PLUGIN HIEN CO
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


# ==================================================
# 4. CAU HINH CHUYEN HUONG BACKEND LMS
# ==================================================

SMARTLEARNING_LMS_REDIRECT_SETTINGS = r"""
# ==================================================
# SMARTLEARNING - ROLE BASED LOGIN REDIRECT
# ==================================================

import json
import logging

from urllib.parse import urlparse, parse_qs

from django.contrib.auth import get_user as sl_get_user
from django.contrib.auth import get_user_model
from django.utils.deprecation import MiddlewareMixin


SMARTLEARNING_LOGIN_REDIRECT_ENABLED = True

SMARTLEARNING_STUDENT_URL = (
    "http://apps.local.openedx.io/learner-dashboard/"
)

SMARTLEARNING_TEACHER_URL = (
    "http://studio.local.openedx.io/"
)

SMARTLEARNING_ADMIN_URL = (
    "http://local.openedx.io/admin/"
)

_sl_logger = logging.getLogger("smartlearning.redirect")


class SmartLearningLoginRedirectMiddleware(MiddlewareMixin):
    '''
    Xu ly redirect_url sau khi dang nhap thanh cong.

    Khong thay doi:
        - Mat khau.
        - Session authentication.
        - Cookie dang nhap.
        - Du lieu tai khoan.
        - Du lieu khoa hoc.
        - Diem so.

    Chi thay doi URL trong JSON response khi:
        - La login_session API.
        - Dang nhap thanh cong.
        - URL hien tai la trang mac dinh.
        - Khong co next cu the can bao toan.
    '''

    DEFAULT_PATHS = {
        "",
        "/",
        "/dashboard",
        "/dashboard/",
        "/learner-dashboard",
        "/learner-dashboard/",
    }

    DEFAULT_HOSTS = {
        "",
        "local.openedx.io",
        "apps.local.openedx.io",
    }

    def _is_login_endpoint(self, request):

        if request.method != "POST":
            return False

        path = request.path.rstrip("/")

        if not path.endswith("/account/login_session"):
            return False

        return "/api/user/" in path

    def _is_default_destination(self, value):

        if not isinstance(value, str):
            return False

        parsed = urlparse(value.strip())

        if parsed.scheme not in ("", "http", "https"):
            return False

        if parsed.netloc not in self.DEFAULT_HOSTS:
            return False

        if parsed.path not in self.DEFAULT_PATHS:
            return False

        if parsed.query or parsed.fragment:
            return False

        return True

    def _has_specific_next(self, request):

        candidates = []

        for source in (
            request.GET,
            request.POST,
        ):
            for name in ("next", "redirect_url"):
                value = source.get(name)

                if value:
                    candidates.append(value)

        referer = request.META.get("HTTP_REFERER", "")

        if referer:
            parsed = urlparse(referer)

            if parsed.hostname in self.DEFAULT_HOSTS:
                query = parse_qs(parsed.query)

                candidates.extend(
                    query.get("next", [])
                )

        for value in candidates:
            if not self._is_default_destination(value):
                return True

        return False

    def _is_teacher(self, user):

        try:
            from common.djangoapps.student.roles import (
                CourseCreatorRole,
            )

            if CourseCreatorRole().has_user(user):
                return True

        except Exception:
            _sl_logger.exception(
                "Could not check CourseCreatorRole"
            )
            return None

        try:
            from common.djangoapps.student.models import (
                CourseAccessRole,
            )

            return CourseAccessRole.objects.filter(
                user=user,
                role__in=("instructor", "staff"),
            ).exists()

        except Exception:
            _sl_logger.exception(
                "Could not check CourseAccessRole"
            )
            return None

    def _destination_for_user(self, user):

        if user.is_superuser:
            return SMARTLEARNING_ADMIN_URL

        is_teacher = self._is_teacher(user)

        if is_teacher is None:
            return None

        if is_teacher:
            return SMARTLEARNING_TEACHER_URL

        return SMARTLEARNING_STUDENT_URL

    def process_response(self, request, response):

        if not SMARTLEARNING_LOGIN_REDIRECT_ENABLED:
            return response

        if not self._is_login_endpoint(request):
            return response

        if response.status_code != 200:
            return response

        content_type = response.get(
            "Content-Type", ""
        ).lower()

        if "application/json" not in content_type:
            return response

        try:
            payload = json.loads(
                response.content.decode("utf-8")
            )

            if not isinstance(payload, dict):
                return response

            if payload.get("success") is not True:
                return response

            old_redirect = payload.get("redirect_url")

            if not self._is_default_destination(
                old_redirect
            ):
                return response

            if self._has_specific_next(request):
                return response

            user = sl_get_user(request)

            if not user.is_authenticated:
                return response

            new_redirect = self._destination_for_user(
                user
            )

            if not new_redirect:
                return response

            payload["redirect_url"] = new_redirect

            response.content = json.dumps(
                payload,
                ensure_ascii=False,
            ).encode("utf-8")

            if response.has_header("Content-Length"):
                response["Content-Length"] = str(
                    len(response.content)
                )

            _sl_logger.info(
                "SmartLearning role redirect applied"
                " for user_id=%s",
                user.pk,
            )

        except Exception:
            _sl_logger.exception(
                "SmartLearning login redirect failed"
            )

        return response


MIDDLEWARE.append(
    __name__ + ".SmartLearningLoginRedirectMiddleware"
)

# ==================================================
# END SMARTLEARNING LOGIN REDIRECT
# ==================================================
"""


hooks.Filters.ENV_PATCHES.add_item(
    (
        "openedx-lms-common-settings",
        SMARTLEARNING_LMS_REDIRECT_SETTINGS,
    )
)
