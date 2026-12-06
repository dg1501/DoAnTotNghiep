
"""
SMARTLEARNING - TAO TAI KHOAN

Tao:
    giangvien2
    sinhvien2
    sinhvien3
    sinhvien4
    sinhvien5

Mat khau ban dau: 12345

Phan cong giangvien2 day 3 khoa hoc.
Ghi danh 4 sinh vien vao ca 3 khoa hoc.

Khong sua:
    admin
    giangvien1 / giangvien
    sinhvien1

Khong tao diem gia.
"""

from django.contrib.auth import get_user_model

from opaque_keys.edx.keys import CourseKey

from common.djangoapps.student.models import (
    CourseEnrollment,
    UserProfile
)

from common.djangoapps.student.roles import (
    CourseInstructorRole
)

from xmodule.modulestore.django import modulestore


PASSWORD = "12345"

TEACHER = "giangvien2"

STUDENTS = [
    "sinhvien2",
    "sinhvien3",
    "sinhvien4",
    "sinhvien5"
]

COURSES = [
    "course-v1:TNUT+PY101+SL2026B",
    "course-v1:TNUT+DB101+SL2026B",
    "course-v1:TNUT+WEB101+SL2026B"
]


# =============================================
# 1. KIEM TRA KHOA HOC
# =============================================

def check_courses():

    store = modulestore()

    for course_id in COURSES:

        key = CourseKey.from_string(
            course_id
        )

        course = store.get_course(key)

        if course is None:
            raise RuntimeError(
                f"Chua co khoa hoc: {course_id}"
            )

        print("[KHOA HOC OK]", course_id)


# =============================================
# 2. TAO TAI KHOAN
# =============================================

def create_user(username, fullname):

    User = get_user_model()

    user = User.objects.filter(
        username=username
    ).first()

    if user is None:

        user = User.objects.create_user(
            username=username,
            email=f"{username}@example.invalid",
            password=PASSWORD,
            is_active=True
        )

        print("[TAO MOI]", username)

    else:

        # Khong doi mat khau tai khoan cu.
        print("[DA TON TAI]", username)

    UserProfile.objects.get_or_create(
        user=user,
        defaults={
            "name": fullname
        }
    )

    return user


# =============================================
# 3. GIANG VIEN
# =============================================

def setup_teacher():

    teacher = create_user(
        TEACHER,
        "Giảng viên 2"
    )

    if teacher.is_superuser:
        raise RuntimeError(
            "Tai khoan giang vien la superuser"
        )

    for course_id in COURSES:

        key = CourseKey.from_string(
            course_id
        )

        role = CourseInstructorRole(key)

        if not role.has_user(teacher):

            role.add_users(teacher)

        print(
            "[PHAN CONG]",
            teacher.username,
            "->",
            course_id
        )


# =============================================
# 4. SINH VIEN
# =============================================

def setup_students():

    for index, username in enumerate(
        STUDENTS,
        start=2
    ):

        student = create_user(
            username,
            f"Sinh viên {index}"
        )

        if student.is_staff or student.is_superuser:

            raise RuntimeError(
                f"{username} co quyen quan tri"
            )

        for course_id in COURSES:

            key = CourseKey.from_string(
                course_id
            )

            if CourseInstructorRole(key).has_user(student):
                raise RuntimeError(
                    f"{username} co quyen giang vien"
                )

            if not CourseEnrollment.is_enrolled(
                student,
                key
            ):

                CourseEnrollment.enroll(
                    student,
                    key
                )

            print(
                "[GHI DANH]",
                username,
                "->",
                course_id
            )


# =============================================
# 5. THONG KE
# =============================================

def summary():

    print()
    print("===== KET QUA SMARTLEARNING =====")

    User = get_user_model()

    for username in [TEACHER] + STUDENTS:

        user = User.objects.filter(
            username=username
        ).first()

        print(
            "Tai khoan:",
            username,
            "| Ton tai:",
            user is not None
        )

    for course_id in COURSES:

        key = CourseKey.from_string(
            course_id
        )

        count = CourseEnrollment.objects.filter(
            course_id=key,
            is_active=True,
            user__username__in=STUDENTS
        ).count()

        print(
            course_id,
            "| Sinh vien:",
            count
        )

    print("Mat khau tai khoan MOI: 12345")
    print("Khong tao diem hoc tap.")
    print("================================")


# =============================================
# 6. MAIN
# =============================================

def main():

    check_courses()

    setup_teacher()

    setup_students()

    summary()


if __name__ == "__main__":
    main()
