
from pathlib import Path
import json

import joblib
import numpy as np
import pandas as pd

from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
)


BASE_DIR = Path(__file__).resolve().parent

DATA_PATH = BASE_DIR / "learning_data.csv"
MODEL_DIR = BASE_DIR / "trained_models"

MODEL_PATH = MODEL_DIR / "smartlearning_model.joblib"
INFO_PATH = MODEL_DIR / "model_info.json"

PASS_THRESHOLD = 0.60

# Nguong toi thieu de thu huan luyen.
# Khong phai bao dam ve chat luong mo hinh.
MIN_STUDENTS = 8
MIN_SAMPLES = 40

FEATURES = [
    "previous_count",
    "average_score",
    "latest_score",
    "lowest_score",
    "score_std",
    "score_trend",
]


def load_real_data():
    if not DATA_PATH.exists():
        raise FileNotFoundError(
            f"Khong tim thay file du lieu: {DATA_PATH}"
        )

    df = pd.read_csv(
        DATA_PATH,
        dtype={
            "student_id": "string",
            "course_id": "string",
            "module_id": "string",
        },
        encoding="utf-8-sig",
    )

    required = [
        "student_id",
        "course_id",
        "module_id",
        "submitted_at",
        "score",
        "max_score",
    ]

    missing = [
        col for col in required if col not in df.columns
    ]

    if missing:
        raise ValueError(
            "File CSV thieu cot: " + ", ".join(missing)
        )

    df["submitted_at"] = pd.to_datetime(
        df["submitted_at"],
        errors="coerce",
        utc=True,
    )

    df["score"] = pd.to_numeric(
        df["score"],
        errors="coerce",
    )

    df["max_score"] = pd.to_numeric(
        df["max_score"],
        errors="coerce",
    )

    df = df.dropna(subset=required).copy()

    df = df[
        (df["max_score"] > 0)
        & (df["score"] >= 0)
        & (df["score"] <= df["max_score"])
    ].copy()

    df["score_ratio"] = (
        df["score"] / df["max_score"]
    )

    # Moi dong StudentModule la trang thai hien tai
    # cua mot XBlock, khong nhat thiet la moi lan nop.
    df = df.sort_values("submitted_at")

    df = df.drop_duplicates(
        subset=[
            "student_id",
            "course_id",
            "module_id",
        ],
        keep="last",
    )

    df = df.sort_values(
        [
            "student_id",
            "course_id",
            "submitted_at",
            "module_id",
        ]
    ).reset_index(drop=True)

    return df


def build_training_samples(df):
    """
    Du doan bai Problem tiep theo co dat >= 60% hay khong.

    Dau vao:
       Chi su dung diem cua NHUNG BAI TRUOC.

    Nhan:
       Ket qua cua BAI TIEP THEO.

    Khong su dung diem cua bai can du doan lam dau vao.
    """

    rows = []

    for (student_id, course_id), group in df.groupby(
        ["student_id", "course_id"],
        sort=False,
    ):
        group = group.sort_values(
            ["submitted_at", "module_id"]
        )

        scores = group["score_ratio"].to_numpy(
            dtype=float
        )

        # Can it nhat 2 bai truoc do
        # moi du doan bai tiep theo.
        if len(scores) < 3:
            continue

        for index in range(2, len(scores)):
            history = scores[:index]

            previous_mean = float(
                np.mean(history)
            )

            previous_std = float(
                np.std(history)
            )

            trend = float(
                history[-1] - history[0]
            )

            next_score = float(scores[index])

            row = {
                "student_id": str(student_id),
                "course_id": str(course_id),
                "previous_count": len(history),
                "average_score": previous_mean,
                "latest_score": float(history[-1]),
                "lowest_score": float(np.min(history)),
                "score_std": previous_std,
                "score_trend": trend,
                "target": int(
                    next_score >= PASS_THRESHOLD
                ),
            }

            rows.append(row)

    return pd.DataFrame(rows)


def train():
    print("=" * 55)
    print("SMARTLEARNING - TRAIN AI TREN DU LIEU THAT")
    print("=" * 55)

    try:
        data = load_real_data()
    except Exception as exc:
        print(f"LOI DOC DU LIEU: {exc}")
        return

    print(f"So ban ghi diem hop le: {len(data)}")
    print(
        "So sinh vien: "
        f"{data['student_id'].nunique()}"
    )
    print(
        "So khoa hoc: "
        f"{data['course_id'].nunique()}"
    )

    samples = build_training_samples(data)

    if samples.empty:
        print()
        print("CHUA THE TRAIN.")
        print(
            "Can sinh vien co it nhat 3 bai Problem "
            "duoc cham diem trong cung khoa hoc."
        )
        return

    student_count = samples["student_id"].nunique()

    print(f"So mau train tao duoc: {len(samples)}")
    print(f"So sinh vien co du mau: {student_count}")

    if (
        student_count < MIN_STUDENTS
        or len(samples) < MIN_SAMPLES
    ):
        print()
        print("CHUA DU DU LIEU HUAN LUYEN.")
        print(
            f"Can it nhat {MIN_STUDENTS} sinh vien "
            f"va {MIN_SAMPLES} mau du doan."
        )
        print(
            "Hay cho them sinh vien lam bai "
            "va cap nhat learning_data.csv."
        )
        return

    if samples["target"].nunique() < 2:
        print()
        print(
            "CHUA TRAIN DUOC: Tat ca nhan "
            "deu thuoc cung mot lop."
        )
        print(
            "Can co du lieu bai dat va "
            "bai chua dat."
        )
        return

    X = samples[FEATURES]
    y = samples["target"]

    # Tach theo SINH VIEN, khong tach ngau nhien
    # tung dong. Mot sinh vien khong duoc xuat hien
    # o ca train va test.
    splitter = GroupShuffleSplit(
        n_splits=1,
        test_size=0.25,
        random_state=42,
    )

    train_idx, test_idx = next(
        splitter.split(
            X,
            y,
            groups=samples["student_id"],
        )
    )

    X_train = X.iloc[train_idx]
    X_test = X.iloc[test_idx]

    y_train = y.iloc[train_idx]
    y_test = y.iloc[test_idx]

    if y_train.nunique() < 2:
        print(
            "CHUA TRAIN DUOC: Tap train "
            "khong du hai nhom ket qua."
        )
        return

    model = RandomForestClassifier(
        n_estimators=200,
        max_depth=6,
        min_samples_leaf=2,
        random_state=42,
        class_weight="balanced",
        n_jobs=-1,
    )

    print()
    print("Dang huan luyen Random Forest...")

    model.fit(X_train, y_train)

    predictions = model.predict(X_test)

    accuracy = accuracy_score(
        y_test,
        predictions,
    )

    balanced_acc = balanced_accuracy_score(
        y_test,
        predictions,
    )

    print()
    print("========== KET QUA ==========")

    print(
        f"So mau train: {len(X_train)}"
    )

    print(
        f"So mau test: {len(X_test)}"
    )

    print(
        f"Accuracy: {accuracy:.4f}"
    )

    print(
        f"Balanced Accuracy: {balanced_acc:.4f}"
    )

    print()
    print(
        classification_report(
            y_test,
            predictions,
            labels=[0, 1],
            target_names=[
                "Chua dat",
                "Dat",
            ],
            zero_division=0,
        )
    )

    print(
        "Confusion matrix:"
    )

    print(
        confusion_matrix(
            y_test,
            predictions,
            labels=[0, 1],
        )
    )

    MODEL_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    joblib.dump(
        {
            "model": model,
            "features": FEATURES,
            "pass_threshold": PASS_THRESHOLD,
        },
        MODEL_PATH,
    )

    info = {
        "model_name": "RandomForestClassifier",
        "problem": "predict_next_problem_pass",
        "pass_threshold": PASS_THRESHOLD,
        "total_grade_records": len(data),
        "training_samples": len(samples),
        "unique_students": student_count,
        "train_samples": len(X_train),
        "test_samples": len(X_test),
        "accuracy": round(float(accuracy), 4),
        "balanced_accuracy": round(
            float(balanced_acc), 4
        ),
        "features": FEATURES,
        "limitations": (
            "Du doan bai Problem tiep theo "
            "theo thu tu thoi gian cap nhat "
            "StudentModule; khong phai "
            "du doan theo tung chu de."
        ),
    }

    INFO_PATH.write_text(
        json.dumps(
            info,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print()
    print("DA LUU MO HINH:")
    print(MODEL_PATH)

    print()
    print("DA LUU THONG TIN DANH GIA:")
    print(INFO_PATH)

    if student_count < 30:
        print()
        print(
            "CANH BAO: So sinh vien con it. "
            "Chi nen xem ket qua la thu nghiem, "
            "chua du tin cay de tu dong "
            "danh gia nang luc sinh vien."
        )


if __name__ == "__main__":
    train()
