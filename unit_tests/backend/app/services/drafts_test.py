"""Unit tests cho `backend/app/services/drafts.py` (máy trạng thái kiểm duyệt, trả về needs_human & duyệt hàng loạt)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import drafts


@contextmanager
def _fake_begin():
    yield object()


def test_edit_and_requeue_validate_inputs_and_allowed_states():
    admin = {"user_id": 1, "role": "admin"}

    # edit thiếu cả title lẫn question -> 400
    with pytest.raises(ApiError) as e_empty:
        drafts.edit(object(), admin, 10, None, None, "note")
    assert e_empty.value.status == 400

    # requeue trên draft đang approved -> 409 INVALID_STATE
    with patch.object(drafts, "q1", return_value={"draft_id": 10, "status": "approved"}):
        with pytest.raises(ApiError) as e_state:
            drafts.requeue(object(), admin, 10, "re-run")
        assert e_state.value.status == 409 and e_state.value.code == "INVALID_STATE"


def test_return_needs_human_and_reject_enforce_status_transitions():
    admin = {"user_id": 1, "role": "admin"}

    # return_needs_human chỉ nhận draft đang approved
    with patch.object(drafts, "q1", return_value={"draft_id": 12, "status": "needs_human"}):
        with pytest.raises(ApiError) as e_ret:
            drafts.return_needs_human(object(), admin, 12, "note")
        assert e_ret.value.status == 409 and e_ret.value.code == "INVALID_STATE"

    # reject trả 404 khi không tìm thấy và chỉ nhận needs_human hoặc approved (chặn pending/reviewing/rejected)
    with patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            drafts.reject(object(), admin, 12, "trùng")
        assert e_nf.value.status == 404

    for blocked in ("pending", "reviewing", "rejected"):
        with patch.object(drafts, "q1", return_value={"status": blocked}):
            with pytest.raises(ApiError) as e_rej:
                drafts.reject(object(), admin, 12, "trùng")
            assert e_rej.value.status == 409


def test_bulk_approve_classifies_missing_already_approved_and_no_sql_skips():
    admin = {"user_id": 1, "role": "admin"}
    side_effects = [
        None,                                                        # 901 -> not_found
        {"draft_id": 902, "status": "approved", "reference_sql": "SELECT 1"},  # 902 -> already_approved
        {"draft_id": 903, "status": "pending", "reference_sql": None},         # 903 -> invalid_state:pending
        {"draft_id": 904, "status": "needs_human", "reference_sql": None},     # 904 -> check self_solve_runs
        None,                                                        # 904 best run -> None -> no_valid_sql
    ]
    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", side_effect=side_effects):
        out = drafts.bulk_approve(admin, [901, 902, 903, 904], note="batch")

    reasons = {item["draft_id"]: item["reason"] for item in out["skipped"]}
    assert out["approved_count"] == 0
    assert reasons == {
        901: "not_found",
        902: "already_approved",
        903: "invalid_state:pending",
        904: "no_valid_sql",
    }
