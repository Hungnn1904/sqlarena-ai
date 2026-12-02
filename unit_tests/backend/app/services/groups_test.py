"""Unit tests cho `backend/app/services/groups.py` (ràng buộc câu hỏi ready, chống trùng ID, xóa & phát hành nhóm câu hỏi)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import groups


def test_validate_ready_questions_distinguishes_missing_and_retired_items():
    db_rows = [{"question_id": 1, "status": "ready"}, {"question_id": 2, "status": "retired"}]
    with patch.object(groups, "q", return_value=db_rows):
        with pytest.raises(ApiError) as exc_info:
            groups._validate_ready_questions(object(), [1, 2, 999])
        assert exc_info.value.status == 409 and exc_info.value.code == "QUESTION_NOT_ELIGIBLE"
        assert exc_info.value.details == {"not_found": [999], "not_ready": [2]}


def test_replace_items_and_delete_reject_published_groups_and_duplicate_ids():
    admin = {"user_id": 1, "role": "admin"}

    with patch.object(groups, "_lock_group", return_value={"group_id": 5, "status": "published"}):
        with pytest.raises(ApiError) as e_pub:
            groups.replace_items(object(), admin, 5, [1, 2])
        assert e_pub.value.status == 409 and e_pub.value.code == "INVALID_STATE"

        with pytest.raises(ApiError) as e_del:
            groups.delete(object(), admin, 5)
        assert e_del.value.status == 409 and e_del.value.code == "INVALID_STATE"

    with patch.object(groups, "_lock_group", return_value={"group_id": 5, "status": "draft"}):
        with pytest.raises(ApiError) as e_dup:
            groups.replace_items(object(), admin, 5, [10, 10])
        assert e_dup.value.status == 400


def test_publish_blocks_empty_group_closed_set_reuse_and_invalid_mode():
    admin = {"user_id": 1, "role": "admin"}
    draft_grp = {"group_id": 8, "name": "Nhóm A", "status": "draft"}

    # 1) Nhóm rỗng -> 409 EMPTY_GROUP
    with patch.object(groups, "_lock_group", return_value=draft_grp), patch.object(groups, "q", return_value=[]):
        with pytest.raises(ApiError) as e_empty:
            groups.publish(object(), admin, 8, "append_active", None)
        assert e_empty.value.status == 409 and e_empty.value.code == "EMPTY_GROUP"

    # 2) Câu hỏi từng thuộc tuần đã closed -> 409 QUESTION_ALREADY_USED
    items = [{"position": 1, "question_id": 11, "status": "ready", "is_flagged": False}]
    closed_ws = [{"question_id": 11, "set_id": 2, "set_status": "closed"}]
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, closed_ws]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_used:
            groups.publish(object(), admin, 8, "append_active", None)
        assert e_used.value.status == 409 and e_used.value.code == "QUESTION_ALREADY_USED"

    # 3) Chế độ mode sai -> 400 VALIDATION_ERROR
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, []]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_mode:
            groups.publish(object(), admin, 8, "unsupported_mode", None)
        assert e_mode.value.status == 400
