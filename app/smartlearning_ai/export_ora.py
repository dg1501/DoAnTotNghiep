
"""
SmartLearning - Xuat du lieu bai tu luan ORA tu Open edX.

Chay tren Windows + WSL + Docker Tutor.

Lenh:
    python export_ora.py check
    python export_ora.py export
    python export_ora.py plan
    python export_ora.py all

Khong xuat bai lam, diem hay thong tin ca nhan sinh vien.
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


# =====================================================
# 1. DUONG DAN
# =====================================================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

COURSES_FILE = DATA_DIR / "courses.json"
ESSAYS_FILE = DATA_DIR / "essays.jsonl"
PLAN_FILE = DATA_DIR / "scenario_plan.jsonl"

DEFAULT_CONTAINER = "tutor_local-lms-1"

JSON_PREFIX = "SMARTLEARNING_ORA_JSON:"


# =====================================================
# 2. CAC TINH HUONG HUAN LUYEN
# =====================================================

SCENARIOS = [
    "Tra loi dung va day du",
    "Dung nhung thieu vi du",
    "Dung mot phan",
    "Nham lan hai khai niem",
    "Sai nguyen ly",
    "Dung sai thuat ngu",
    "Thieu giai thich",
    "Thieu ket luan",
    "Lap luan mau thuan",
    "Ket luan thieu can cu",
    "Thieu buoc suy luan",
    "So sanh thieu tieu chi",
    "Co nhieu huong giai hop ly",
    "Thuat toan dung",
    "Phan tich do phuc tap sai",
    "Bo sot truong hop bien",
    "Code dung nhung giai thich thieu",
    "Code co loi cu phap",
    "Code co loi logic",
    "Thiet ke dung yeu cau",
    "Thiet ke thieu thanh phan",
    "Phan tich so do sai",
    "Giai phap chua toi uu",
    "Tra loi ngan nhung du y",
    "Tra loi dai nhung thieu trong tam",
    "Dien dat kho hieu",
    "Co loi chinh ta",
    "Dung thuat ngu tieng Anh",
    "Khac dap an mau nhung van dung",
    "Co vi du thuc te phu hop",
    "Vi du thuc te sai",
    "Bo trong cau tra loi",
    "Tra loi lac de",
    "De bai mo ho",
    "Co nhieu cach giai dung",
    "Thieu dieu kien ap dung",
    "Nham nguyen nhan va ket qua",
    "Phan tich dung nhung ket luan sai",
    "Giai thich day du co dan chung",
    "Dung kien thuc nhung sai pham vi",
]


# =====================================================
# 3. PYTHON CHAY BEN TRONG OPEN EDX LMS
# =====================================================

LMS_SCRIPT = r'''
import json
import traceback

from opaque_keys.edx.keys import CourseKey
from openedx.core.djangoapps.content.course_overviews.models import CourseOverview
from xmodule.modulestore.django import modulestore

PREFIX = "SMARTLEARNING_ORA_JSON:"


def clean(value, depth=0):
    if depth > 8:
        return str(value)[:2000]

    if value is None:
        return None

    if isinstance(value, (bool, int, float, str)):
        return value

    if isinstance(value, (list, tuple)):
        return [
            clean(item, depth + 1)
            for item in value[:100]
        ]

    if isinstance(value, dict):
        return {
            str(key): clean(item, depth + 1)
            for key, item in list(value.items())[:100]
        }

    return str(value)[:2000]


def get_field(block, name):
    try:
        return clean(getattr(block, name, None))
    except Exception:
        return None


def main():
    requested_ids = __COURSE_IDS__

    if requested_ids:
        course_ids = requested_ids
    else:
        course_ids = [
            str(course.id)
            for course in CourseOverview.objects.all()
        ]

    store = modulestore()

    courses = []
    essays = []
    errors = []

    for course_id in course_ids:
        try:
            course_key = CourseKey.from_string(
                course_id
            )

            course = store.get_course(course_key)

            if course is None:
                errors.append({
                    "course_id": course_id,
                    "error": "Khong tim thay khoa hoc",
                })
                continue

            course_name = (
                get_field(course, "display_name")
                or course_id
            )

            course_info = {
                "course_id": course_id,
                "course_name": course_name,
                "ora_count": 0,
            }

            courses.append(course_info)

            blocks = store.get_items(
                course_key,
                qualifiers={
                    "category": "openassessment"
                },
            )

            for block in blocks:
                essay = {
                    "course_id": course_id,
                    "course_name": course_name,
                    "question_id": str(block.location),
                    "type": "openassessment",
                    "title": get_field(
                        block, "display_name"
                    ),
                    "prompts": get_field(
                        block, "prompts"
                    ),
                    "prompt": get_field(
                        block, "prompt"
                    ),
                    "rubric_criteria": get_field(
                        block, "rubric_criteria"
                    ),
                    "rubric_assessments": get_field(
                        block, "rubric_assessments"
                    ),
                    "rubric": get_field(
                        block, "rubric"
                    ),
                    "assessment_modules": get_field(
                        block, "assessment_modules"
                    ),
                }

                essays.append(essay)
                course_info["ora_count"] += 1

        except Exception as exc:
            errors.append({
                "course_id": course_id,
                "error": str(exc),
            })

    result = {
        "courses": courses,
        "essays": essays,
        "errors": errors,
    }

    print(
        PREFIX
        + json.dumps(
            result,
            ensure_ascii=False,
            default=str,
        )
    )


try:
    main()

except Exception as exc:
    print(
        PREFIX
        + json.dumps({
            "fatal_error": str(exc),
            "traceback": traceback.format_exc(),
        })
    )
'''


# =====================================================
# 4. GOI DOCKER QUA WSL
# =====================================================

def docker_command(container):
    command = [
        "docker",
        "exec",
        "-i",
        "-w",
        "/openedx/edx-platform",
        container,
        "python",
        "manage.py",
        "lms",
        "shell",
    ]

    if os.name == "nt":
        return ["wsl.exe", "--", *command]

    return command


def run_lms(container, course_ids):
    # Truyen danh sach khoa hoc vao Python script.
    # Khong can truyen bien moi truong qua WSL.
    script = LMS_SCRIPT.replace(
        "__COURSE_IDS__",
        repr(course_ids),
    )

    try:
        result = subprocess.run(
            docker_command(container),
            input=script,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )

    except FileNotFoundError as exc:
        raise RuntimeError(
            "Khong tim thay WSL hoac Docker."
        ) from exc

    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "LMS khong phan hoi trong 300 giay."
        ) from exc

    records = []

    for line in result.stdout.splitlines():
        if JSON_PREFIX in line:
            records.append(
                line.split(JSON_PREFIX, 1)[1]
            )

    if not records:
        raise RuntimeError(
            "Khong nhan duoc JSON tu LMS.\n"
            f"Exit code: {result.returncode}\n"
            f"STDERR:\n{result.stderr[-4000:]}\n"
            f"STDOUT:\n{result.stdout[-2000:]}"
        )

    data = json.loads(records[-1])

    if "fatal_error" in data:
        raise RuntimeError(
            data["fatal_error"]
            + "\n"
            + data.get("traceback", "")
        )

    if result.returncode != 0:
        raise RuntimeError(
            f"LMS exit={result.returncode}\n"
            + result.stderr[-3000:]
        )

    return data


# =====================================================
# 5. KIEM TRA CONTAINER
# =====================================================

def check_container(container):
    command = [
        "docker",
        "ps",
        "--format",
        "{{.Names}}",
    ]

    if os.name == "nt":
        command = ["wsl.exe", "--", *command]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )

    if result.returncode != 0:
        raise RuntimeError(
            result.stderr.strip()
            or "Khong chay duoc docker ps"
        )

    containers = result.stdout.splitlines()

    print("Container dang chay:")

    for name in containers:
        print(" -", name)

    if container not in containers:
        raise RuntimeError(
            f"Khong tim thay container: {container}"
        )

    print()
    print("OK: Da tim thay LMS container.")


# =====================================================
# 6. XUAT DU LIEU ORA
# =====================================================

def export_ora(container, course_ids):
    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    print("=" * 55)
    print("SMARTLEARNING - XUAT DU LIEU ORA")
    print("=" * 55)

    print("Dang ket noi Open edX LMS...")

    result = run_lms(
        container,
        course_ids,
    )

    courses = result.get("courses", [])
    essays = result.get("essays", [])
    errors = result.get("errors", [])

    if errors:
        print(
            f"Canh bao: {len(errors)} khoa hoc co loi."
        )

        for error in errors:
            print(
                "LOI:",
                json.dumps(
                    error,
                    ensure_ascii=False,
                ),
            )

    if not courses:
        raise RuntimeError(
            "Khong doc duoc khoa hoc nao. "
            "Chua ghi de file du lieu cu."
        )

    # Chi ghi file sau khi LMS tra ve du lieu.
    COURSES_FILE.write_text(
        json.dumps(
            courses,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    with ESSAYS_FILE.open(
        "w",
        encoding="utf-8",
    ) as file:
        for essay in essays:
            file.write(
                json.dumps(
                    essay,
                    ensure_ascii=False,
                )
                + "\n"
            )

    print()
    print("XUAT DU LIEU HOAN TAT")
    print("-" * 55)

    print("So khoa hoc:", len(courses))
    print("So bai ORA:", len(essays))
    print("So khoa hoc loi:", len(errors))

    print()
    print("File khoa hoc:", COURSES_FILE)
    print("File bai tu luan:", ESSAYS_FILE)

    print()
    print(
        "Luu y: Can kiem tra prompt va rubric "
        "trong essays.jsonl truoc khi train."
    )


# =====================================================
# 7. TAO KE HOACH TINH HUONG
# =====================================================

def has_content(value):
    return value not in (
        None,
        "",
        [],
        {},
    )


def create_plan():
    if not ESSAYS_FILE.exists():
        raise RuntimeError(
            "Chua co essays.jsonl. "
            "Hay chay lenh export truoc."
        )

    DATA_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    count = 0
    question_count = 0
    missing_prompt = 0
    missing_rubric = 0

    with ESSAYS_FILE.open(
        "r",
        encoding="utf-8-sig",
    ) as source:

        with PLAN_FILE.open(
            "w",
            encoding="utf-8",
        ) as output:

            for line_number, line in enumerate(
                source, 1
            ):
                if not line.strip():
                    continue

                try:
                    essay = json.loads(line)

                except json.JSONDecodeError as exc:
                    raise RuntimeError(
                        f"JSON sai dong {line_number}: "
                        f"{exc}"
                    ) from exc

                # CHI XU LY BAI TU LUAN ORA
                if essay.get("type") != "openassessment":
                    continue

                question_count += 1

                prompt = (
                    essay.get("prompts")
                    or essay.get("prompt")
                )

                rubric = (
                    essay.get("rubric_criteria")
                    or essay.get("rubric")
                )

                if not has_content(prompt):
                    missing_prompt += 1

                if not has_content(rubric):
                    missing_rubric += 1

                for index, scenario in enumerate(
                    SCENARIOS, 1
                ):
                    row = {
                        "course_id": essay["course_id"],
                        "question_id": essay["question_id"],
                        "scenario_id": index,
                        "scenario": scenario,
                        "is_synthetic": True,
                        "status": (
                            "needs_answer_and_teacher_review"
                        ),
                    }

                    output.write(
                        json.dumps(
                            row,
                            ensure_ascii=False,
                        )
                        + "\n"
                    )

                    count += 1

    print("=" * 55)
    print("SMARTLEARNING - KE HOACH DU LIEU AI")
    print("=" * 55)

    print("So de tu luan:", question_count)
    print("So tinh huong moi de:", len(SCENARIOS))
    print("Tong dong ke hoach:", count)

    print("De thieu prompt:", missing_prompt)
    print("De thieu rubric:", missing_rubric)

    print()
    print("File ket qua:", PLAN_FILE)

    print()
    print(
        "CHUA HUAN LUYEN AI. "
        "CHUA SINH BAI LAM HAY DIEM MAU."
    )


# =====================================================
# 8. CHUONG TRINH CHINH
# =====================================================

def main():
    parser = argparse.ArgumentParser(
        description=(
            "SmartLearning - Export ORA Open edX"
        )
    )

    parser.add_argument(
        "command",
        choices=[
            "check",
            "export",
            "plan",
            "all",
        ],
    )

    parser.add_argument(
        "--container",
        default=DEFAULT_CONTAINER,
    )

    parser.add_argument(
        "--course-id",
        action="append",
        default=[],
    )

    args = parser.parse_args()

    try:
        if args.command == "check":
            check_container(
                args.container
            )

        elif args.command == "export":
            export_ora(
                args.container,
                args.course_id,
            )

        elif args.command == "plan":
            create_plan()

        elif args.command == "all":
            check_container(
                args.container
            )

            export_ora(
                args.container,
                args.course_id,
            )

            create_plan()

    except Exception as exc:
        print()
        print("LOI:", exc)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
