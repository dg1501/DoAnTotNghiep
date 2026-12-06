
"""
SMARTLEARNING - TAO KHOA HOC OPEN EDX
=====================================

3 khoa hoc:
- PY101: Lap trinh Python
- DB101: Co so du lieu
- WEB101: Phat trien ung dung Web

Moi khoa:
- 2 chu de
- 4 cau hoi moi chu de
- 2 trac nghiem + 2 tu luan ORA

Tong:
- 3 khoa hoc
- 6 chu de
- 12 trac nghiem
- 12 tu luan

Khong tao diem gia.
Khong sua khoa hoc cu.
Khong xoa du lieu.
"""

from datetime import datetime, timezone
from xml.sax.saxutils import escape

from django.contrib.auth import get_user_model
from opaque_keys.edx.keys import CourseKey
from xmodule.modulestore.django import modulestore


# =============================================
# 1. CAU HINH
# =============================================

ORG = "TNUT"
RUN = "SL2026B"
CREATOR = "admin"

START = datetime(
    2026, 10, 1,
    tzinfo=timezone.utc
)

END = datetime(
    2027, 12, 31,
    tzinfo=timezone.utc
)


# =============================================
# 2. NGAN HANG CAU HOI
# =============================================

# Moi topic:
# - mcq: 2 cau trac nghiem
# - essay: 2 cau tu luan
#
# Dap an trac nghiem danh so 0-3.


COURSES = [

    {
        "code": "PY101",
        "name": "Lập trình Python",
        "topics": [

            {
                "name": "Biến và kiểu dữ liệu",

                "mcq": [
                    (
                        "Kiểu dữ liệu nào lưu số nguyên trong Python?",
                        [
                            "str",
                            "int",
                            "list",
                            "dict"
                        ],
                        1
                    ),
                    (
                        "Hàm nào chuyển chuỗi '25' thành số nguyên?",
                        [
                            "str()",
                            "float()",
                            "list()",
                            "int()"
                        ],
                        3
                    )
                ],

                "essay": [
                    (
                        "Giải thích khái niệm biến và kiểu "
                        "dữ liệu trong Python. Cho ví dụ "
                        "về int, float và str."
                    ),
                    (
                        "Viết chương trình Python nhập tên "
                        "và tuổi của sinh viên, sau đó "
                        "hiển thị thông tin. Giải thích "
                        "cách xử lý dữ liệu đầu vào."
                    )
                ]
            },

            {
                "name": "Câu lệnh điều kiện và vòng lặp",

                "mcq": [
                    (
                        "Từ khóa nào dùng để kiểm tra điều kiện?",
                        [
                            "for",
                            "if",
                            "def",
                            "while"
                        ],
                        1
                    ),
                    (
                        "Lệnh nào dùng để thoát khỏi vòng lặp?",
                        [
                            "continue",
                            "break",
                            "pass",
                            "print"
                        ],
                        1
                    )
                ],

                "essay": [
                    (
                        "Trình bày cấu trúc if, elif, else "
                        "trong Python. Viết ví dụ phân loại "
                        "điểm học tập của sinh viên."
                    ),
                    (
                        "Viết chương trình tính tổng các số "
                        "nguyên từ 1 đến n bằng vòng lặp. "
                        "Giải thích thuật toán."
                    )
                ]
            }
        ]
    },

    {
        "code": "DB101",
        "name": "Cơ sở dữ liệu",
        "topics": [

            {
                "name": "Mô hình quan hệ và khóa",

                "mcq": [
                    (
                        "Khóa chính có chức năng gì?",
                        [
                            "Sắp xếp dữ liệu",
                            "Mã hóa dữ liệu",
                            "Xác định duy nhất bản ghi",
                            "Xóa bảng"
                        ],
                        2
                    ),
                    (
                        "Khóa ngoại dùng để làm gì?",
                        [
                            "Liên kết các bảng",
                            "Đổi kiểu dữ liệu",
                            "Tạo mật khẩu",
                            "Xóa cơ sở dữ liệu"
                        ],
                        0
                    )
                ],

                "essay": [
                    (
                        "Trình bày mô hình dữ liệu quan hệ. "
                        "Phân biệt khóa chính và khóa ngoại."
                    ),
                    (
                        "Thiết kế hai bảng SinhVien và LopHoc. "
                        "Xác định khóa chính, khóa ngoại "
                        "và giải thích mối quan hệ."
                    )
                ]
            },

            {
                "name": "Truy vấn SQL",

                "mcq": [
                    (
                        "Câu lệnh SQL nào truy vấn dữ liệu?",
                        [
                            "INSERT",
                            "SELECT",
                            "UPDATE",
                            "DELETE"
                        ],
                        1
                    ),
                    (
                        "Mệnh đề nào lọc các bản ghi?",
                        [
                            "ORDER BY",
                            "GROUP BY",
                            "WHERE",
                            "JOIN"
                        ],
                        2
                    )
                ],

                "essay": [
                    (
                        "Trình bày cấu trúc SELECT, FROM, "
                        "WHERE trong SQL. Cho ví dụ."
                    ),
                    (
                        "Viết truy vấn SQL lấy danh sách "
                        "sinh viên có điểm trung bình từ 7 "
                        "trở lên, sắp xếp điểm giảm dần."
                    )
                ]
            }
        ]
    },

    {
        "code": "WEB101",
        "name": "Phát triển ứng dụng Web",
        "topics": [

            {
                "name": "HTML và CSS",

                "mcq": [
                    (
                        "Thẻ HTML nào tạo siêu liên kết?",
                        [
                            "p",
                            "a",
                            "div",
                            "span"
                        ],
                        1
                    ),
                    (
                        "Thuộc tính CSS nào đổi màu chữ?",
                        [
                            "color",
                            "margin",
                            "padding",
                            "display"
                        ],
                        0
                    )
                ],

                "essay": [
                    (
                        "Trình bày cấu trúc một trang HTML "
                        "và vai trò của head, body."
                    ),
                    (
                        "Viết mã HTML và CSS tạo biểu mẫu "
                        "đăng nhập gồm tên tài khoản, "
                        "mật khẩu và nút đăng nhập."
                    )
                ]
            },

            {
                "name": "JavaScript và REST API",

                "mcq": [
                    (
                        "Phương thức HTTP nào thường dùng "
                        "để lấy tài nguyên?",
                        [
                            "POST",
                            "PUT",
                            "GET",
                            "DELETE"
                        ],
                        2
                    ),
                    (
                        "Mã HTTP 404 có ý nghĩa gì?",
                        [
                            "Thành công",
                            "Không tìm thấy tài nguyên",
                            "Lỗi nội bộ máy chủ",
                            "Đã tạo tài nguyên"
                        ],
                        1
                    )
                ],

                "essay": [
                    (
                        "Giải thích sự khác nhau giữa "
                        "let và const trong JavaScript. "
                        "Cho ví dụ."
                    ),
                    (
                        "Thiết kế REST API quản lý sinh viên "
                        "với các phương thức GET, POST, "
                        "PUT và DELETE."
                    )
                ]
            }
        ]
    }
]


# =============================================
# 3. TAO XML TRAC NGHIEM
# =============================================

def make_mcq_xml(question, options, correct):

    choices_xml = ""

    for index, option in enumerate(options):

        value = (
            "true"
            if index == correct
            else "false"
        )

        choices_xml += (
            f'<choice correct="{value}">'
            f'{escape(option)}'
            '</choice>'
        )

    return (
        '<problem>'
        f'<p>{escape(question)}</p>'
        '<multiplechoiceresponse>'
        '<choicegroup type="MultipleChoice">'
        f'{choices_xml}'
        '</choicegroup>'
        '</multiplechoiceresponse>'
        '</problem>'
    )


# =============================================
# 4. RUBRIC CHAM TU LUAN
# =============================================

def make_rubric():

    return [
        {
            "name": "knowledge",
            "label": "Kiến thức và khả năng vận dụng",
            "prompt": (
                "Đánh giá tính chính xác, "
                "mức độ đầy đủ và khả năng "
                "giải thích kiến thức."
            ),
            "order_num": 0,
            "feedback": "optional",
            "options": [
                {
                    "name": "level_0",
                    "label": "Chưa đạt",
                    "points": 0,
                    "order_num": 0,
                    "explanation": "Sai hoặc không trả lời"
                },
                {
                    "name": "level_1",
                    "label": "Cần cải thiện",
                    "points": 1,
                    "order_num": 1,
                    "explanation": "Đúng rất ít"
                },
                {
                    "name": "level_2",
                    "label": "Trung bình",
                    "points": 2,
                    "order_num": 2,
                    "explanation": "Đúng một phần"
                },
                {
                    "name": "level_3",
                    "label": "Khá",
                    "points": 3,
                    "order_num": 3,
                    "explanation": "Đúng kiến thức chính"
                },
                {
                    "name": "level_4",
                    "label": "Tốt",
                    "points": 4,
                    "order_num": 4,
                    "explanation": "Đúng và giải thích rõ"
                },
                {
                    "name": "level_5",
                    "label": "Xuất sắc",
                    "points": 5,
                    "order_num": 5,
                    "explanation": "Đầy đủ và vận dụng tốt"
                }
            ]
        }
    ]


# =============================================
# 5. TAO BLOCK TU LUAN ORA
# =============================================

def create_essay(
    store,
    admin_id,
    unit,
    title,
    question
):

    # Khong publish rieng block.
    # Unit se duoc publish sau khi du 4 cau.

    fields = {
        "title": title,
        "prompt": question,
        "text_response_raw": "required",
        "rubric_criteria": make_rubric(),
        "rubric_assessments": [
            {
                "name": "staff-assessment",
                "start": "2026-10-01T00:00",
                "due": "2027-12-30T23:59",
                "required": True
            }
        ],
        "submission_start": "2026-10-01T00:00",
        "submission_due": "2027-12-30T23:59"
    }

    block = store.create_child(
        admin_id,
        unit.location,
        "openassessment",
        fields=fields
    )

    return block


# =============================================
# 6. TAO CAU TRAC NGHIEM
# =============================================

def create_mcq(
    store,
    admin_id,
    unit,
    title,
    question,
    options,
    correct
):

    return store.create_child(
        admin_id,
        unit.location,
        "problem",
        fields={
            "display_name": title,
            "data": make_mcq_xml(
                question,
                options,
                correct
            ),
            "max_attempts": 3
        }
    )


# =============================================
# 7. TAO MOT KHOA HOC
# =============================================

def create_course(
    store,
    admin_id,
    spec
):

    code = spec["code"]
    name = spec["name"]

    course_id = (
        f"course-v1:{ORG}+{code}+{RUN}"
    )

    course_key = CourseKey.from_string(
        course_id
    )

    # Khong ghi de khoa hoc da ton tai.
    if store.get_course(course_key) is not None:

        print(
            "[DA TON TAI - BO QUA]",
            course_id
        )

        return

    print()
    print("[TAO KHOA HOC]", name)

    course = store.create_course(
        ORG,
        code,
        RUN,
        admin_id,
        fields={
            "display_name": name,
            "start": START,
            "end": END,
            "enrollment_start": START,
            "self_paced": True
        }
    )

    total_mcq = 0
    total_essay = 0

    for chapter_number, topic in enumerate(
        spec["topics"],
        start=1
    ):

        print(
            "  [CHU DE]",
            chapter_number,
            topic["name"]
        )

        # 1. Section
        chapter = store.create_child(
            admin_id,
            course.location,
            "chapter",
            fields={
                "display_name": (
                    f"Chương {chapter_number}: "
                    f"{topic['name']}"
                )
            }
        )

        # 2. Subsection
        subsection = store.create_child(
            admin_id,
            chapter.location,
            "sequential",
            fields={
                "display_name": (
                    f"Bài kiểm tra chương "
                    f"{chapter_number}"
                ),
                "graded": True,
                "format": "Homework"
            }
        )

        # 3. Unit
        unit = store.create_child(
            admin_id,
            subsection.location,
            "vertical",
            fields={
                "display_name": (
                    f"Bài tập: {topic['name']}"
                )
            }
        )

        # 4. Tao 4 cau hoi xen ke
        order = [
            "mcq",
            "essay",
            "mcq",
            "essay"
        ]

        mcq_index = 0
        essay_index = 0

        for question_number, kind in enumerate(
            order,
            start=1
        ):

            question_id = (
                f"C{chapter_number}"
                f"-B1-Q{question_number:02d}"
            )

            title = (
                f"{question_id} - "
                f"{topic['name']}"
            )

            if kind == "mcq":

                question, options, correct = (
                    topic["mcq"][mcq_index]
                )

                create_mcq(
                    store,
                    admin_id,
                    unit,
                    title,
                    question,
                    options,
                    correct
                )

                mcq_index += 1
                total_mcq += 1

            else:

                question = (
                    topic["essay"][essay_index]
                )

                create_essay(
                    store,
                    admin_id,
                    unit,
                    title,
                    question
                )

                essay_index += 1
                total_essay += 1

            print(
                "    [CAU HOI]",
                question_id,
                kind
            )

        # QUAN TRONG:
        # Tao du 4 cau hoi roi moi publish Unit.
        #
        # Khong publish tung Problem / ORA
        # truoc khi Unit cha duoc publish.

        store.publish(
            unit.location,
            admin_id
        )

        print(
            "  [PUBLISHED UNIT]",
            topic["name"]
        )

    print(
        "[HOAN THANH]",
        course_id,
        "| Trac nghiem:",
        total_mcq,
        "| Tu luan:",
        total_essay
    )


# =============================================
# 8. KIEM TRA NGAN HANG
# =============================================

def validate_bank():

    assert len(COURSES) == 3

    for course in COURSES:

        assert len(course["topics"]) == 2

        for topic in course["topics"]:

            assert len(topic["mcq"]) == 2
            assert len(topic["essay"]) == 2

            for question, options, correct in topic["mcq"]:

                assert question.strip()
                assert len(options) == 4
                assert 0 <= correct < 4


# =============================================
# 9. CHUONG TRINH CHINH
# =============================================

def main():

    validate_bank()

    User = get_user_model()

    admin = User.objects.get(
        username=CREATOR
    )

    if not admin.is_active:
        raise RuntimeError(
            "Tai khoan admin khong hoat dong"
        )

    store = modulestore()

    print()
    print("===================================")
    print(" SMARTLEARNING COURSE SETUP")
    print("===================================")

    print("Organization:", ORG)
    print("Course Run:", RUN)
    print("So khoa hoc:", len(COURSES))

    for spec in COURSES:

        create_course(
            store,
            admin.id,
            spec
        )

    print()
    print("===================================")
    print(" KET THUC CHUONG TRINH")
    print("===================================")

    print(
        "Mo Studio kiem tra 3 khoa hoc, "
        "cau hoi, ORA va trang thai Published."
    )


if __name__ == "__main__":
    main()
