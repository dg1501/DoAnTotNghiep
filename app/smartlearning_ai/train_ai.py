from __future__ import annotations

import json
import math
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import GroupShuffleSplit

BASE_DIR = Path(__file__).resolve().parent
DATA_PATH = BASE_DIR / "learning_data.csv"
MODEL_DIR = BASE_DIR / "trained_models"
MODEL_PATH = MODEL_DIR / "smartlearning_model.joblib"
INFO_PATH = MODEL_DIR / "model_info.json"

COLUMNS = ["student_id", "course_id", "module_id", "submitted_at", "score", "max_score"]
FEATURES = ["previous_count", "average_score", "latest_score", "lowest_score", "score_std", "score_trend"]
MIN_STUDENTS = 8
MIN_SAMPLES = 40
RANDOM_STATE = 42


def read_csv() -> pd.DataFrame:
    if not DATA_PATH.is_file():
        raise FileNotFoundError(f"Khong tim thay: {DATA_PATH}")
    first = pd.read_csv(DATA_PATH, header=None, nrows=1, encoding="utf-8-sig", dtype=str)
    if first.shape[1] != len(COLUMNS):
        raise ValueError(f"CSV phai co dung 6 cot, hien co {first.shape[1]} cot.")
    has_header = [str(x).strip().lower() for x in first.iloc[0].tolist()] == COLUMNS
    df = pd.read_csv(
        DATA_PATH, header=0 if has_header else None,
        names=COLUMNS, encoding="utf-8-sig",
        dtype={"student_id": "string", "course_id": "string", "module_id": "string"},
        on_bad_lines="error",
    )
    original = len(df)
    for col in ("student_id", "course_id", "module_id"):
        df[col] = df[col].astype("string").str.strip()
        df.loc[df[col] == "", col] = pd.NA
    df["submitted_at"] = pd.to_datetime(df["submitted_at"], errors="coerce", utc=True)
    df["score"] = pd.to_numeric(df["score"], errors="coerce")
    df["max_score"] = pd.to_numeric(df["max_score"], errors="coerce")
    df = df.dropna(subset=COLUMNS).copy()
    df = df.loc[
        np.isfinite(df["score"]) & np.isfinite(df["max_score"])
        & (df["max_score"] > 0) & (df["score"] >= 0)
        & (df["score"] <= df["max_score"])
    ].copy()
    df["module_type"] = df["module_id"].str.extract(r"type@([^+]+)", expand=False).str.lower()
    print(f"Dong CSV: {original}; hop le: {len(df)}; bi loai: {original - len(df)}")
    print("Loai bai tap (sau khi loc hop le):")
    print(df["module_type"].fillna("khong_ro").value_counts().to_string())
    print(f"So khoa hoc trong CSV: {df['course_id'].nunique()}")
    print(f"So sinh vien trong CSV: {df['student_id'].nunique()}")
    return df


def make_training_rows(df: pd.DataFrame) -> pd.DataFrame:
    # Only explicit ORA/openassessment modules; 'problem' is excluded.
    ora = df.loc[df["module_type"] == "openassessment"].copy()
    print(f"Ban ghi ORA da cham hop le: {len(ora)}")
    if ora.empty:
        return pd.DataFrame()
    ora["normalized_score"] = ora["score"] / ora["max_score"]
    ora = ora.sort_values(["course_id", "student_id", "submitted_at", "module_id"], kind="stable")
    rows = []
    for (course_id, student_id), group in ora.groupby(["course_id", "student_id"], sort=False):
        history = []
        for item in group.itertuples(index=False):
            current = float(item.normalized_score)
            if len(history) >= 2:
                arr = np.asarray(history, dtype=float)
                # Target: next graded ORA result. No current score in features.
                label = "can_ho_tro" if current < 0.5 else ("trung_binh" if current < 0.8 else "tot")
                rows.append({
                    "course_id": str(course_id),
                    "student_id": str(student_id),
                    "group_id": f"{course_id}::{student_id}",
                    "previous_count": len(history),
                    "average_score": float(arr.mean()),
                    "latest_score": float(arr[-1]),
                    "lowest_score": float(arr.min()),
                    "score_std": float(arr.std()),
                    "score_trend": float(arr[-1] - arr[0]),
                    "target": label,
                })
            history.append(current)
    return pd.DataFrame(rows)


def main() -> None:
    print("=" * 62)
    print("SMARTLEARNING - HUAN LUYEN XU HUONG DIEM BAI TU LUAN ORA")
    print("KHONG phai AI cham noi dung tu luan")
    print("=" * 62)
    df = read_csv()
    data = make_training_rows(df)
    if data.empty:
        print("\nCHUA THE TRAIN: Khong co mau lich su ORA phu hop.")
        print("Can cac module type@openassessment da cham; moi sinh vien can it nhat 3 ket qua ORA theo thoi gian.")
        print("Khong dung type@problem vi co the la trac nghiem.")
        return
    students = data["group_id"].nunique()
    print(f"Mau du doan tu lich su: {len(data)}")
    print(f"Nhom sinh vien-khoa hoc: {students}")
    print("Nhan ket qua:")
    print(data["target"].value_counts().to_string())
    if len(data) < MIN_SAMPLES or students < MIN_STUDENTS:
        print(f"\nCHUA THE TRAIN: can it nhat {MIN_SAMPLES} mau va {MIN_STUDENTS} nhom sinh vien-khoa hoc.")
        return
    if data["target"].nunique() < 2:
        print("\nCHUA THE TRAIN: Chi co 1 nhom ket qua; can du lieu da dang hon.")
        return
    splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=RANDOM_STATE)
    train_idx, test_idx = next(splitter.split(data[FEATURES], data["target"], groups=data["group_id"]))
    train = data.iloc[train_idx]
    test = data.iloc[test_idx]
    if train["target"].nunique() < 2 or test.empty:
        print("\nCHUA THE TRAIN: Phep chia theo sinh vien khong du nhom de danh gia.")
        return
    model = RandomForestClassifier(n_estimators=200, max_depth=8, min_samples_leaf=2,
                                   class_weight="balanced", random_state=RANDOM_STATE, n_jobs=-1)
    model.fit(train[FEATURES], train["target"])
    predicted = model.predict(test[FEATURES])
    baseline = DummyClassifier(strategy="most_frequent")
    baseline.fit(train[FEATURES], train["target"])
    baseline_pred = baseline.predict(test[FEATURES])
    labels = sorted(set(data["target"]))
    accuracy = accuracy_score(test["target"], predicted)
    balanced = balanced_accuracy_score(test["target"], predicted)
    baseline_accuracy = accuracy_score(test["target"], baseline_pred)
    print("\n--- DANH GIA TREN SINH VIEN GIU LAI ---")
    print(f"Accuracy: {accuracy:.3f}; balanced accuracy: {balanced:.3f}")
    print(f"Baseline (du doan nhom pho bien nhat): {baseline_accuracy:.3f}")
    print(classification_report(test["target"], predicted, labels=labels, zero_division=0))
    print("Confusion matrix, thu tu nhan:", labels)
    print(confusion_matrix(test["target"], predicted, labels=labels))
    info = {
        "purpose": "Predict next ORA score band from previous graded ORA history; NOT essay grading",
        "data_file": DATA_PATH.name,
        "source_type": "openassessment_only",
        "features": FEATURES,
        "labels": labels,
        "training_samples": int(len(train)),
        "test_samples": int(len(test)),
        "total_samples": int(len(data)),
        "groups": int(students),
        "courses_with_ora_history": int(data["course_id"].nunique()),
        "accuracy": round(float(accuracy), 4),
        "balanced_accuracy": round(float(balanced), 4),
        "baseline_accuracy": round(float(baseline_accuracy), 4),
        "note": "Not validated for essay-content scoring or personalized subject feedback. Synthetic data must not be reported as real-world validation.",
    }
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump({"model": model, "features": FEATURES, "labels": labels}, MODEL_PATH)
    INFO_PATH.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nDa luu model: {MODEL_PATH}")
    print(f"Da luu thong tin: {INFO_PATH}")
    if accuracy <= baseline_accuracy:
        print("CANH BAO: Mo hinh chua vuot baseline; khong nen su dung de tu van thuc te.")
    print("Khong tu dong tich hop vao API cham bai tu luan.")


if __name__ == "__main__":
    try:
        main()
    except (FileNotFoundError, ValueError, pd.errors.ParserError) as exc:
        print("LOI DU LIEU:", exc)
        raise SystemExit(1)
