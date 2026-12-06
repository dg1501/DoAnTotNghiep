"""Course content contract. The deployed provider is disabled pending sandbox verification."""
import re
from dataclasses import dataclass
from typing import Protocol

from fastapi import HTTPException


@dataclass(frozen=True)
class CourseUnit:
    content_id: str
    course_id: str
    chapter_id: str
    title: str


class CourseContentProvider(Protocol):
    def list_accessible_content(self, user: dict, course_id: str) -> list[dict]: ...
    def validate_content_access(self, user: dict, course_id: str, content_id: str) -> CourseUnit: ...
    def resolve_learning_url(self, user: dict, course_id: str, content_id: str) -> str: ...


class OpenEdxContentProvider:
    @staticmethod
    def unavailable():
        raise HTTPException(503, "Tích hợp bài học Open edX chưa khả dụng.")

    def list_accessible_content(self, user, course_id):
        self.unavailable()

    def validate_content_access(self, user, course_id, content_id):
        self.unavailable()

    def resolve_learning_url(self, user, course_id, content_id):
        self.unavailable()


def provider_call(operation, *args):
    try:
        return operation(*args)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(503, "Không thể xác minh quyền xem bài học.") from None


def check_unit_key(course_id, content_id):
    run = course_id.removeprefix("course-v1:")
    if not re.fullmatch(r"block-v1:" + re.escape(run) + r"\+type@vertical\+block@[\w.-]+",
                        content_id, flags=re.ASCII):
        raise HTTPException(404, "Không tìm thấy bài học trong khóa này.")

