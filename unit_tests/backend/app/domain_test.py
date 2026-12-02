"""Unit tests cho `backend/app/domain.py` (hằng số miền & ánh xạ độ khó)."""
from __future__ import annotations

from app import domain


def test_difficulty_bijection_and_status_tuples():
    assert domain.DIFF_NAME == {1: "easy", 2: "medium", 3: "hard"}
    assert domain.DIFF_NUM == {"easy": 1, "medium": 2, "hard": 3}
    for num, name in domain.DIFF_NAME.items():
        assert domain.DIFF_NUM[name] == num

    assert domain.DRAFT_STATUSES == ("pending", "reviewing", "approved", "rejected", "needs_human")
    assert domain.JOB_STATUSES == ("queued", "running", "done", "failed")
    assert domain.QUESTION_STATUSES == ("ready", "archived", "retired")
