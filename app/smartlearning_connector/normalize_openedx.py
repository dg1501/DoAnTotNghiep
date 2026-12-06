
"""SmartLearning - Open edX Problem Grade Report normalizer.

Reads duplicate CSV headers by column index; preserves other courses,
backs up outputs, and requires confirmation for ambiguous positional mapping.
Python 3.10+; standard library only.
"""
import argparse
import csv
import math
import os
import re
import shutil
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_METADATA = BASE_DIR / "question_metadata.csv"
DEFAULT_OUTPUT = BASE_DIR / "data" / "processed" / "learning_results.csv"
CPP_COURSE = "course-v1:TNUT+CPP101+K58A_2026"
QUESTION_RE = re.compile(r"\bC\d+-B\d+-Q\d+\b", re.IGNORECASE)
SCORE_RE = re.compile(r"^(.*?)\s+\((Earned|Possible)\)$")
FIELDS = [
    "course_id", "student_id", "username", "enrollment_status",
    "course_grade", "question_id", "question_title", "topic",
    "difficulty", "question_type", "attempted", "earned",
    "possible", "score_ratio", "source_report"
]
SOURCE_COURSE_FIELDS = ("Course ID", "Course Key", "course_id")

# Danh muc cau hoi duoc xay dung cho khoa hoc C++.
# C3 Q01/Q02 trung ten cot. Thu tu anh xa la gia dinh
# va phai duoc nguoi dung xac nhan.
CPP_QUESTIONS = {
    "C2-B1-Q01": (
        "Khái niệm hàm tạo",
        "Hàm tạo và hàm hủy",
        "Cơ bản",
        "Trắc nghiệm"
    ),
    "C2-B1-Q02": (
        "Hoạt động của hàm hủy",
        "Hàm tạo và hàm hủy",
        "Trung bình",
        "Trắc nghiệm"
    ),
    "C2-B1-Q03": (
        "Xây dựng lớp sử dụng hàm tạo và hàm hủy",
        "Hàm tạo và hàm hủy",
        "Nâng cao",
        "Tự luận"
    ),
    "C3-B1-Q01": (
        "Khái niệm kế thừa",
        "Kế thừa và đa hình",
        "Cơ bản",
        "Trắc nghiệm"
    ),
    "C3-B1-Q02": (
        "Ghi đè phương thức và đa hình",
        "Kế thừa và đa hình",
        "Trung bình",
        "Trắc nghiệm"
    ),
    "C3-B1-Q03": (
        "Xây dựng chương trình sử dụng kế thừa và đa hình",
        "Kế thừa và đa hình",
        "Nâng cao",
        "Tự luận"
    ),
}


def parse_score(value):
    value = str(value or "").strip()

    if value.lower() in (
        "", "not attempted", "nan", "n/a", "none"
    ):
        return None

    try:
        number = float(value)
    except ValueError as exc:
        raise ValueError(
            f"Gia tri diem khong hop le: {value!r}"
        ) from exc

    if not math.isfinite(number):
        raise ValueError(
            f"Gia tri diem khong huu han: {value!r}"
        )

    return number


def nice_number(value):
    if value is None:
        return ""

    return (
        str(int(value))
        if float(value).is_integer()
        else str(value)
    )


def load_metadata(path):
    if not path.is_file():
        raise FileNotFoundError(
            f"Khong thay metadata: {path}"
        )

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        reader = csv.DictReader(f)

        if (
            not reader.fieldnames
            or "question_id" not in reader.fieldnames
        ):
            raise ValueError(
                "Metadata thieu cot question_id"
            )

        result = {}

        for row in reader:
            qid = (
                row.get("question_id") or ""
            ).strip().upper()

            if qid:
                if qid in result:
                    raise ValueError(
                        f"Metadata trung question_id: {qid}"
                    )

                result[qid] = row

    return result


def load_csv_positions(path):
    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        rows = list(csv.reader(f))

    if not rows:
        raise ValueError("CSV khong co header")

    headers = rows[0]

    duplicates = {
        k: v
        for k, v in Counter(headers).items()
        if v > 1
    }

    for index, row in enumerate(
        rows[1:],
        start=2
    ):
        if len(row) != len(headers):
            raise ValueError(
                f"Dong {index} co {len(row)} cot; "
                f"header co {len(headers)} cot"
            )

    return headers, rows[1:], duplicates


def resolve_course_id(headers, rows, provided):
    found = set()

    for field in SOURCE_COURSE_FIELDS:
        if field in headers:
            idx = headers.index(field)

            found.update(
                row[idx].strip()
                for row in rows
                if row[idx].strip()
            )

    if len(found) > 1:
        raise ValueError(
            "Bao cao chua nhieu Course ID"
        )

    detected = next(iter(found), None)

    if (
        detected
        and provided
        and detected != provided
    ):
        raise ValueError(
            "Course ID trong CSV khac --course-id"
        )

    result = detected or provided

    if (
        not result
        or not result.startswith("course-v1:")
    ):
        raise ValueError(
            "Can --course-id hop le dang course-v1:..."
        )

    return result


def identify_problems(headers, course_id):
    """
    Ghép Earned/Possible theo vị trí cột.
    Không dùng tên cột làm khóa duy nhất.
    """

    specs = []
    unresolved = []
    ambiguous = False
    cpp_generic_2 = 0
    cpp_generic_3 = 0

    i = 0

    while i < len(headers):
        m = SCORE_RE.match(headers[i])

        if not m or m.group(2) != "Earned":
            i += 1
            continue

        base = m.group(1)

        if (
            i + 1 >= len(headers)
            or headers[i + 1] != base + " (Possible)"
        ):
            raise ValueError(
                "Khong co cot Possible ngay sau "
                f"cot {i + 1}: {headers[i]}"
            )

        match = QUESTION_RE.search(base)

        qid = (
            match.group(0).upper()
            if match
            else None
        )

        title = (
            base[match.end():]
            .lstrip(" -–—: ")
            .strip()
            if match
            else base
        )

        if not qid and course_id == CPP_COURSE:

            if base.startswith("Homework 2:"):

                if "Single select" in base:
                    cpp_generic_2 += 1

                    if cpp_generic_2 != 1:
                        raise ValueError(
                            "Homework 2 co nhieu cot "
                            "Single select: khong the gan ID"
                        )

                    qid = "C2-B1-Q01"

                elif (
                    "Câu 3" in base
                    and "hàm tạo" in base.lower()
                ):
                    qid = "C2-B1-Q03"

                elif (
                    "Câu 2" in base
                    and "hàm hủy" in base.lower()
                ):
                    qid = "C2-B1-Q02"

            elif base.startswith("Homework 3:"):

                if "Single select" in base:
                    cpp_generic_3 += 1

                    if cpp_generic_3 > 2:
                        raise ValueError(
                            "Homework 3 co hon 2 cot "
                            "Single select"
                        )

                    qid = (
                        f"C3-B1-Q0{cpp_generic_3}"
                    )

                    ambiguous = True

                elif (
                    "Câu 3" in base
                    and "kế thừa" in base.lower()
                ):
                    qid = "C3-B1-Q03"

        if not qid:
            unresolved.append(
                (i + 1, base)
            )

        else:
            if (
                course_id == CPP_COURSE
                and qid in CPP_QUESTIONS
            ):
                title = CPP_QUESTIONS[qid][0]

            specs.append(
                (qid, title, i, i + 1)
            )

        i += 2

    if unresolved:
        info = "; ".join(
            f"cot {pos}: {name}"
            for pos, name in unresolved
        )

        raise ValueError(
            "Co cau hoi chua nhan dien; "
            "khong bo qua ngam: " + info
        )

    ids = [
        spec[0]
        for spec in specs
    ]

    if len(ids) != len(set(ids)):
        duplicates = [
            qid
            for qid, count in Counter(ids).items()
            if count > 1
        ]

        raise ValueError(
            "Trung question_id sau anh xa: "
            + str(duplicates)
        )

    if not specs:
        raise ValueError(
            "Khong tim thay cap cot Earned/Possible"
        )

    return specs, ambiguous


def build_records(
    headers,
    rows,
    specs,
    course_id,
    metadata,
    excluded,
    source_name
):
    required = (
        "Student ID",
        "Username",
        "Enrollment Status",
        "Grade"
    )

    missing = [
        name
        for name in required
        if name not in headers
    ]

    if missing:
        raise ValueError(
            "CSV thieu cot: "
            + ", ".join(missing)
        )

    at = {
        name: headers.index(name)
        for name in required
    }

    output = []
    users = 0
    attempted_count = 0

    for row in rows:
        username = row[
            at["Username"]
        ].strip()

        if (
            not username
            or username.casefold() in excluded
        ):
            continue

        users += 1

        grade = parse_score(
            row[at["Grade"]]
        )

        for (
            qid,
            detected_title,
            earned_col,
            possible_col
        ) in specs:

            earned = parse_score(
                row[earned_col]
            )

            possible = parse_score(
                row[possible_col]
            )

            if (
                possible is None
                or possible <= 0
            ):
                raise ValueError(
                    "Possible khong hop le: "
                    f"{username} / {qid}"
                )

            if (
                earned is not None
                and not 0 <= earned <= possible
            ):
                raise ValueError(
                    "Earned ngoai 0..Possible: "
                    f"{username} / {qid}"
                )

            is_attempted = earned is not None

            attempted_count += int(
                is_attempted
            )

            source_meta = metadata.get(
                qid,
                {}
            )

            builtin = (
                CPP_QUESTIONS.get(qid)
                if course_id == CPP_COURSE
                else None
            )

            # Metadata hien co duoc uu tien.
            # Danh muc C++ bo sung thong tin thieu.
            def field(name, fallback_index):
                value = (
                    source_meta.get(name) or ""
                ).strip()

                return value or (
                    builtin[fallback_index]
                    if builtin
                    else ""
                )

            output.append({
                "course_id": course_id,

                "student_id": row[
                    at["Student ID"]
                ].strip(),

                "username": username,

                "enrollment_status": row[
                    at["Enrollment Status"]
                ].strip(),

                "course_grade": nice_number(
                    grade
                ),

                "question_id": qid,

                "question_title": (
                    detected_title
                ),

                "topic": field(
                    "topic",
                    1
                ),

                "difficulty": field(
                    "difficulty",
                    2
                ),

                "question_type": field(
                    "question_type",
                    3
                ),

                "attempted": str(
                    is_attempted
                ).lower(),

                "earned": nice_number(
                    earned
                ),

                "possible": nice_number(
                    possible
                ),

                "score_ratio": nice_number(
                    earned / possible
                    if is_attempted
                    else None
                ),

                "source_report": source_name
            })

    if not output:
        raise ValueError(
            "Khong co sinh vien hop le sau khi loc"
        )

    stats = {
        "course_id": course_id,
        "students": users,
        "questions": len(specs),
        "rows": len(output),
        "attempted": attempted_count,
        "not_attempted": (
            len(output) - attempted_count
        )
    }

    return output, stats


def load_existing_data(
    path,
    legacy_course_id=None
):
    if not path.exists():
        return []

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        reader = csv.DictReader(f)

        if not reader.fieldnames:
            return []

        rows = list(reader)

        if not rows:
            return []

        if "course_id" not in reader.fieldnames:

            if not legacy_course_id:
                raise ValueError(
                    "CSV cu thieu course_id, "
                    "can --legacy-course-id"
                )

            for row in rows:
                row["course_id"] = (
                    legacy_course_id
                )

        for row in rows:
            if (
                not row.get("course_id")
                or not row.get("username")
            ):
                raise ValueError(
                    "Du lieu cu thieu "
                    "course_id hoac username"
                )

        return rows


def merge_records(existing, incoming):
    result = {}

    for row in existing:
        key = (
            row["course_id"],
            row["username"],
            row["question_id"]
        )

        result[key] = row

    for row in incoming:
        key = (
            row["course_id"],
            row["username"],
            row["question_id"]
        )

        result[key] = row

    return sorted(
        result.values(),
        key=lambda row: (
            row["course_id"],
            row["username"],
            row["question_id"]
        )
    )


def save_data(output, records):
    output.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    if output.exists():
        stamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        backup = output.with_name(
            output.name
            + "."
            + stamp
            + ".bak"
        )

        shutil.copy2(
            output,
            backup
        )

        print(
            "Da sao luu:",
            backup
        )

    temp_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8-sig",
            newline="",
            delete=False,
            dir=output.parent,
            suffix=".tmp"
        ) as f:

            temp_path = Path(
                f.name
            )

            writer = csv.DictWriter(
                f,
                fieldnames=FIELDS,
                extrasaction="ignore"
            )

            writer.writeheader()
            writer.writerows(records)

        os.replace(
            temp_path,
            output
        )

    finally:
        if (
            temp_path
            and temp_path.exists()
        ):
            temp_path.unlink()


def main():
    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "input_csv",
        type=Path
    )

    parser.add_argument(
        "--course-id"
    )

    parser.add_argument(
        "--legacy-course-id"
    )

    parser.add_argument(
        "--metadata",
        type=Path,
        default=DEFAULT_METADATA
    )

    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT
    )

    parser.add_argument(
        "--exclude-username",
        action="append",
        default=[]
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Kiem tra, khong ghi file"
    )

    parser.add_argument(
        "--confirm-positional-mapping",
        action="store_true",
        help=(
            "Xac nhan C3 Q01/Q02 duoc gan "
            "theo thu tu cot trong CSV"
        )
    )

    args = parser.parse_args()

    if not args.input_csv.is_file():
        parser.error(
            "Khong tim thay CSV dau vao"
        )

    metadata = load_metadata(
        args.metadata
    )

    headers, students, duplicates = (
        load_csv_positions(
            args.input_csv
        )
    )

    course_id = resolve_course_id(
        headers,
        students,
        args.course_id
    )

    specs, ambiguous = identify_problems(
        headers,
        course_id
    )

    incoming, stats = build_records(
        headers,
        students,
        specs,
        course_id,
        metadata,
        {
            name.strip().casefold()
            for name in args.exclude_username
        },
        args.input_csv.name
    )

    print(
        "\nSMARTLEARNING - KIEM TRA CHUAN HOA"
    )

    print(
        "Course ID:",
        course_id
    )

    print(
        "So cot CSV:",
        len(headers),
        "| Trung ten:",
        sum(
            count - 1
            for count in duplicates.values()
        )
    )

    print(
        "So sinh vien:",
        stats["students"],
        "| So cau hoi:",
        stats["questions"]
    )

    print(
        "Da lam:",
        stats["attempted"],
        "| Chua lam:",
        stats["not_attempted"]
    )

    for (
        qid,
        title,
        earned_i,
        possible_i
    ) in specs:

        print(
            f"  {qid} "
            f"| cot {earned_i + 1}/{possible_i + 1} "
            f"| {title}"
        )

    if ambiguous:
        print(
            "CANH BAO: Hai cot Single select "
            "cua Homework 3 trung ten."
        )

        print(
            "GIA DINH: cot xuat hien truoc = "
            "C3-B1-Q01, cot sau = C3-B1-Q02."
        )

        print(
            "Hay xac minh thu tu trong Studio "
            "truoc khi ghi du lieu."
        )

    if args.dry_run:
        print(
            "DRY RUN: KHONG ghi file CSV."
        )
        return

    if (
        ambiguous
        and not args.confirm_positional_mapping
    ):
        parser.error(
            "Chua xac nhan thu tu C3 Q01/Q02. "
            "Dung --dry-run de xem, "
            "sau khi xac minh them "
            "--confirm-positional-mapping"
        )

    existing = load_existing_data(
        args.output,
        args.legacy_course_id
    )

    final = merge_records(
        existing,
        incoming
    )

    save_data(
        args.output,
        final
    )

    print(
        "Tong dong sau gop:",
        len(final)
    )

    print(
        "Output:",
        args.output.resolve()
    )


if __name__ == "__main__":
    main()
