
"""
SmartLearning - Kiem tra du lieu truc tiep tu Open edX.

Chay ben trong Django LMS.
Chi doc du lieu, khong thay doi diem hoac bai lam.
"""

import os
import json

from django.contrib.auth import get_user_model
from opaque_keys.edx.keys import CourseKey
from xmodule.modulestore.django import modulestore
from lms.djangoapps.courseware.models import StudentModule
from common.djangoapps.student.models.user import AnonymousUserId
from submissions.api import get_scores


# ==========================================
# 1. LAY THONG TIN KIEM THU
# ==========================================

username = os.environ["SL_USERNAME"]
course_id = os.environ["SL_COURSE_ID"]

course_key = CourseKey.from_string(course_id)

user = get_user_model().objects.get(
    username=username
)


# ==========================================
# 2. DOC DIEM TRAC NGHIEM
# ==========================================

problem_scores = {}

modules = StudentModule.objects.filter(
    student=user,
    course_id=course_key,
    module_type="problem"
)

for module in modules:

    block_id = str(module.module_state_key)

    problem_scores[block_id] = {
        "earned": module.grade,
        "possible": module.max_grade
    }


# ==========================================
# 3. DOC DIEM TU LUAN ORA
# ==========================================

ora_scores = {}

anonymous_ids = AnonymousUserId.objects.filter(
    user=user,
    course_id=course_key
).values_list(
    "anonymous_user_id",
    flat=True
)

for anonymous_id in anonymous_ids:

    scores = get_scores(
        course_id,
        anonymous_id
    )

    for block_id, score in scores.items():

        ora_scores[str(block_id)] = {
            "earned": score.get("points_earned"),
            "possible": score.get("points_possible")
        }


# ==========================================
# 4. DOC DANH SACH BAI TAP TRONG KHOA HOC
# ==========================================

store = modulestore()

results = []

for block_type in (
    "problem",
    "openassessment"
):

    blocks = store.get_items(
        course_key,
        qualifiers={
            "category": block_type
        }
    )

    for block in blocks:

        block_id = str(block.location)

        title = str(
            getattr(block, "display_name", "")
            or block_id
        )

        if block_type == "problem":

            score = problem_scores.get(
                block_id,
                {}
            )

        else:

            score = ora_scores.get(
                block_id,
                {}
            )

        earned = score.get("earned")
        possible = score.get("possible")

        # Chua co diem KHONG dong nghia chua lam.
        status = (
            "da_co_diem"
            if earned is not None
            else "chua_co_diem"
        )

        results.append({
            "course_id": course_id,
            "username": username,
            "block_id": block_id,
            "title": title,
            "type": block_type,
            "earned": earned,
            "possible": possible,
            "status": status
        })


# ==========================================
# 5. HIEN THI KET QUA
# ==========================================

results.sort(
    key=lambda item: (
        item["type"],
        item["title"]
    )
)

output = {
    "username": username,
    "course_id": course_id,
    "total_blocks": len(results),
    "blocks": results
}

print("\n===== SMARTLEARNING LIVE RESULTS =====")

print(
    json.dumps(
        output,
        ensure_ascii=False,
        indent=2,
        default=str
    )
)

print("===== END SMARTLEARNING RESULTS =====\n")
