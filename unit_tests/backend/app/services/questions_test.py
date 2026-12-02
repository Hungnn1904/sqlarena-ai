"""Unit tests cho `backend/app/services/questions.py` (chặn khôi phục câu đã phát hành & chặn vượt cổng kiểm duyệt)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import questions


def test_restore_blocks_non_retired_already_published_and_needs_human_drafts():
    admin = {"user_id": 1, "role": "admin"}

    # 1) Không tồn tại -> 404
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            questions.restore(object(), admin, 99, None)
        assert e_nf.value.status == 404

    # 2) Đang ready -> 409 INVALID_STATE
    with patch.object(questions, "q1", return_value={"status": "ready", "source_draft_id": 1}):
        with pytest.raises(ApiError) as e_st:
            questions.restore(object(), admin, 99, None)
        assert e_st.value.status == 409 and e_st.value.code == "INVALID_STATE"

    # 3) Đã từng lên kệ published hoặc có bài nộp -> 409 QUESTION_ALREADY_USED
    with patch.object(questions, "q1", side_effect=[{"status": "retired", "source_draft_id": 1}, {"x": 1}]):
        with pytest.raises(ApiError) as e_used:
            questions.restore(object(), admin, 99, None)
        assert e_used.value.status == 409 and e_used.value.code == "QUESTION_ALREADY_USED"

    # 4) Chưa lên kệ nhưng bản nháp đang ở needs_human -> 409 INVALID_STATE (chống bypass cổng kiểm định)
    with patch.object(questions, "q1", side_effect=[{"status": "retired", "source_draft_id": 12}, None, {"status": "needs_human"}]):
        with pytest.raises(ApiError) as e_gate:
            questions.restore(object(), admin, 99, None)
        assert e_gate.value.status == 409 and e_gate.value.code == "INVALID_STATE"
