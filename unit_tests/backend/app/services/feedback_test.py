"""Unit tests cho `backend/app/services/feedback.py` (chuẩn hóa mã báo lỗi, cổng vote sau nộp bài & xử lý báo lỗi)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import feedback


@contextmanager
def _fake_begin():
    yield object()


def test_normalize_reason_type_accepts_codes_and_vietnamese_labels():
    assert feedback.normalize_reason_type("ambiguous_prompt") == "ambiguous_prompt"
    label = feedback.REASON_LABELS["wrong_answer_or_testcase"]
    assert feedback.normalize_reason_type(label) == "wrong_answer_or_testcase"

    with pytest.raises(ApiError) as exc_info:
        feedback.normalize_reason_type("unlisted_reason")
    assert exc_info.value.status == 400


def test_cast_vote_requires_valid_vote_value_and_prior_submission():
    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
    ):
        with pytest.raises(ApiError) as e_bad:
            feedback.cast_vote(object(), user_id=5, question_id=10, vote=2)
        assert e_bad.value.status == 400

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
        patch.object(feedback, "q1", return_value={"n": 0}),
    ):
        with pytest.raises(ApiError) as exc_info:
            feedback.cast_vote(object(), user_id=5, question_id=10, vote=1)
        assert exc_info.value.status == 409 and exc_info.value.code == "SUBMISSION_REQUIRED"


def test_resolve_report_validates_rework_sql_and_rejects_already_closed_reports():
    admin = {"user_id": 1, "role": "admin"}

    # Báo lỗi đã xử lý trước đó -> 409 INVALID_STATE
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", return_value={"report_id": 9, "question_id": 10, "status": "resolved"}),
    ):
        with pytest.raises(ApiError) as e_dup:
            feedback.resolve_report(admin, 9, {"action": "dismiss"})
        assert e_dup.value.status == 409 and e_dup.value.code == "INVALID_STATE"

    # Sửa SQL trả về 0 dòng -> 400 VALIDATION_ERROR
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[{"question_id": 10, "status": "open"}, {"reference_sql": "SELECT 1"}]),
        patch.object(feedback.submissions, "execute_sandbox_sql", return_value={"columns": ["x"], "rows": [], "row_count": 0}),
    ):
        with pytest.raises(ApiError) as e_zero:
            feedback.resolve_report(admin, 9, {"action": "rework", "updated_sql": "SELECT 1 WHERE 1=0"})
        assert e_zero.value.status == 400 and "0 dòng" in e_zero.value.message
