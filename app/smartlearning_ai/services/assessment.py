
def generate_assessment(student_data: dict) -> dict:
    """
    Phân tích dữ liệu học tập của sinh viên.

    Đây là phiên bản rule-based để kiểm thử.
    Sau này sẽ thay bằng mô hình AI tự huấn luyện.
    """

    username = student_data["username"]
    questions = student_data["questions"]

    total_questions = len(questions)

    completed = [
        q for q in questions
        if q["attempted"] is True
    ]

    not_completed = [
        q for q in questions
        if q["attempted"] is False
    ]

    completed_count = len(completed)
    missing_count = len(not_completed)

    earned = sum(
        q["earned"] or 0
        for q in completed
    )

    possible = sum(
        q["possible"]
        for q in completed
    )

    score_percent = (
        earned / possible * 100
        if possible > 0
        else None
    )

    # --------------------------------------
    # 1. ĐÁNH GIÁ HỌC TẬP
    # --------------------------------------

    if total_questions == 0:
        assessment = (
            "Chưa có dữ liệu câu hỏi để đánh giá học tập."
        )

    elif completed_count == 0:
        assessment = (
            f"Sinh viên {username} chưa thực hiện câu hỏi nào. "
            "Hệ thống chưa có đủ dữ liệu để đánh giá "
            "kết quả học tập."
        )

    else:
        assessment = (
            f"Sinh viên {username} đã hoàn thành "
            f"{completed_count}/{total_questions} câu hỏi. "
            f"Đạt {earned:g}/{possible:g} điểm "
            f"({score_percent:.1f}%) trên các câu đã làm. "
        )

        if score_percent >= 80:
            assessment += (
                "Kết quả trên các câu đã làm ở mức tốt. "
            )

        elif score_percent >= 50:
            assessment += (
                "Kết quả trên các câu đã làm ở mức trung bình. "
            )

        else:
            assessment += (
                "Kết quả trên các câu đã làm còn thấp, "
                "cần ôn tập thêm. "
            )

        if missing_count > 0:
            missing_names = ", ".join(
                q["question_title"]
                for q in not_completed
            )

            assessment += (
                f"Còn {missing_count} câu chưa thực hiện, "
                f"bao gồm: {missing_names}. "
                "Chưa thể kết luận mức độ nắm vững "
                "toàn bộ nội dung."
            )

        else:
            assessment += (
                "Sinh viên đã thực hiện tất cả câu hỏi "
                "trong bộ dữ liệu hiện tại. "
                "Cần thêm bài kiểm tra và lịch sử học tập "
                "để đánh giá năng lực ổn định."
            )

    # --------------------------------------
    # 2. TƯ VẤN LỘ TRÌNH HỌC TẬP
    # --------------------------------------

    recommendations = []

    if not_completed:
        topics = list(dict.fromkeys(
            q["question_title"]
            for q in not_completed
        ))

        recommendations.append(
            "Ưu tiên hoàn thành các câu chưa làm: "
            + ", ".join(topics) + "."
        )

    weak_questions = [
        q for q in completed
        if q["score_ratio"] is not None
        and q["score_ratio"] < 0.5
    ]

    if weak_questions:
        weak_topics = list(dict.fromkeys(
            q["topic"]
            for q in weak_questions
        ))

        recommendations.append(
            "Ôn tập lại các chủ đề có kết quả thấp: "
            + ", ".join(weak_topics) + "."
        )

    recommendations.append(
        "Luyện tập thêm các bài tập có mức độ khó "
        "cao hơn để kiểm tra khả năng vận dụng kiến thức."
    )

    recommendations.append(
        "Tiếp tục làm bài và theo dõi kết quả qua "
        "nhiều lần đánh giá để xây dựng lộ trình "
        "học tập chính xác hơn."
    )

    learning_path = " ".join(recommendations)

    # --------------------------------------
    # TRẢ VỀ ĐÚNG HAI ĐẦU RA CHÍNH
    # --------------------------------------

    return {
        "assessment": assessment,
        "learning_path": learning_path
    }
