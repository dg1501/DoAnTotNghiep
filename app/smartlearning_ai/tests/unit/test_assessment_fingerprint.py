from assessment_history import fingerprint_of


def test_fingerprint_is_stable_for_question_order_and_changes_with_snapshot():
    first = {
        "scope": "course",
        "chapter_id": None,
        "questions": [
            {"block_id": "b2", "chapter_id": "c1", "earned": 0, "possible": 2, "attempted": True},
            {"block_id": "b1", "chapter_id": "c1", "earned": None, "possible": 2, "attempted": False},
        ],
    }
    reordered = {**first, "questions": list(reversed(first["questions"]))}
    changed = {**first, "questions": [{**first["questions"][0], "earned": 1}, first["questions"][1]]}

    assert fingerprint_of(first) == fingerprint_of(reordered)
    assert fingerprint_of(first) != fingerprint_of(changed)
