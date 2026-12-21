"""Unit tests cho `backend/app/services/groups.py` (nhóm câu hỏi nháp, thêm/sửa/xóa & phát hành lên bộ đề tuần)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import groups


@contextmanager
def _fake_begin():
    yield MagicMock()


def test_ensure_tables_lock_group_validate_and_resolve_drafts():
    with patch.object(groups, "table_exists", return_value=True), patch.object(groups, "ensure_runtime_schema") as m_ens:
        groups._ensure_tables(object())
        assert not m_ens.called

    with patch.object(groups, "table_exists", return_value=False), patch.object(groups, "ensure_runtime_schema") as m_ens2:
        groups._ensure_tables(object())
        m_ens2.assert_called_once()

    with patch.object(groups, "begin", _fake_begin), patch.object(groups, "table_exists", return_value=True), patch.object(groups, "ensure_runtime_schema") as m_ens3:
        groups._ensure_tables(None)
        assert not m_ens3.called

    with patch.object(groups, "begin", _fake_begin), patch.object(groups, "table_exists", return_value=False), patch.object(groups, "ensure_runtime_schema") as m_ens4:
        groups._ensure_tables(None)
        m_ens4.assert_called_once()

    with patch.object(groups, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            groups._lock_group(object(), 404)
        assert e_nf.value.status == 404
    with patch.object(groups, "q1", return_value={"group_id": 1}):
        assert groups._lock_group(object(), 1) == {"group_id": 1}

    groups._validate_ready_questions(object(), [])
    db_rows = [{"question_id": 1, "status": "ready"}, {"question_id": 2, "status": "retired"}]
    with patch.object(groups, "q", return_value=db_rows):
        with pytest.raises(ApiError) as exc_info:
            groups._validate_ready_questions(object(), [1, 2, 999])
        assert exc_info.value.details == {"not_found": [999], "not_ready": [2]}

    ready_rows = [{"question_id": 1, "status": "ready"}]
    with patch.object(groups, "q", side_effect=[ready_rows, [{"question_id": 1}]]):
        with pytest.raises(ApiError) as e_ws_used:
            groups._validate_ready_questions(object(), [1])
        assert e_ws_used.value.code == "QUESTION_ALREADY_USED"

    with patch.object(groups, "q", side_effect=[ready_rows, [], [{"question_id": 1}]]):
        with pytest.raises(ApiError) as e_grp_dup:
            groups._validate_ready_questions(object(), [1], exclude_group_id=5)
        assert e_grp_dup.value.code == "QUESTION_ALREADY_IN_GROUP"

    with patch.object(groups, "q", side_effect=[ready_rows, [], []]):
        groups._validate_ready_questions(object(), [1], exclude_group_id=5)

    assert groups._resolve_draft_question_ids({"user_id": 1}, None, "note") == []
    with (
        patch.object(
            groups.drafts,
            "bulk_approve",
            return_value={"question_ids": [10], "skipped": [{"draft_id": 2, "reason": "already_approved"}]},
        ),
        patch.object(groups.drafts, "ensure_promoted_ready_question", return_value=11),
    ):
        assert groups._resolve_draft_question_ids({"user_id": 1}, [1, 2], "note") == [10, 11]


def test_list_get_create_update_replace_add_and_delete_group_flows():
    admin = {"user_id": 1, "role": "admin"}

    # list_groups: rỗng & có phần tử
    with patch.object(groups, "_ensure_tables"), patch.object(groups, "q", return_value=[]):
        assert groups.list_groups(object()) == {"items": [], "total": 0}

    grp_row = {
        "group_id": 5, "name": "Nhóm HR", "description": "Mô tả", "status": "draft",
        "published_set_id": None, "created_at": "t1", "published_at": None,
    }
    item_row = {
        "group_id": 5, "position": 1, "question_id": 10, "title": "Câu 10",
        "difficulty": 1, "status": "ready", "tables_used": ["employees"],
    }
    with patch.object(groups, "_ensure_tables"), patch.object(groups, "q", side_effect=[[grp_row], [item_row]]):
        listed = groups.list_groups(object())
    assert listed["total"] == 1 and listed["items"][0]["question_count"] == 1

    # get: 404 & chi tiết đầy đủ
    with patch.object(groups, "q1", return_value=None):
        with pytest.raises(ApiError) as e_get_nf:
            groups.get(object(), 999)
        assert e_get_nf.value.status == 404

    detail_item = {
        "position": 1, "question_id": 10, "title": "Câu 10", "question": "SELECT ...",
        "difficulty": 1, "status": "ready", "skill_ids": [1], "tables_used": ["employees"], "in_published_set": True,
    }
    with (
        patch.object(groups, "q1", return_value=grp_row),
        patch.object(groups, "q", side_effect=[[{"skill_id": 1, "name": "SELECT"}], [detail_item]]),
    ):
        got = groups.get(object(), 5)
    assert got["items"][0]["skills"] == ["SELECT"] and got["items"][0]["in_published_set"] is True

    # create
    with (
        patch.object(groups, "_ensure_tables"),
        patch.object(groups, "_resolve_draft_question_ids", return_value=[11]),
        patch.object(groups, "begin", _fake_begin),
        patch.object(groups, "_validate_ready_questions"),
        patch.object(groups, "q1", return_value={"group_id": 5}),
        patch.object(groups, "ex", return_value=1) as m_cr_ex,
        patch.object(groups.audit, "log"),
        patch.object(groups, "get", return_value={"group_id": 5, "question_count": 2}),
    ):
        created = groups.create(admin, " Nhóm mới ", "Desc", [10], [2])
    assert created["question_count"] == 2 and m_cr_ex.call_count == 2

    # update: chặn published + cho phép draft
    with patch.object(groups, "_lock_group", return_value={**grp_row, "status": "published"}):
        with pytest.raises(ApiError) as e_upd_st:
            groups.update(object(), admin, 5, "X", None, {"name"})
        assert e_upd_st.value.status == 409

    with (
        patch.object(groups, "_lock_group", return_value=grp_row),
        patch.object(groups, "ex", return_value=1),
        patch.object(groups.audit, "log"),
        patch.object(groups, "get", return_value={**grp_row, "name": "Tên Mới"}),
    ):
        assert groups.update(object(), admin, 5, " Tên Mới ", "Desc2", {"name", "description"})["name"] == "Tên Mới"

    # replace_items & delete: chặn published, chặn trùng ID, và chạy thành công trên draft
    with patch.object(groups, "_lock_group", return_value={**grp_row, "status": "published"}):
        with pytest.raises(ApiError):
            groups.replace_items(object(), admin, 5, [1, 2])
        with pytest.raises(ApiError):
            groups.delete(object(), admin, 5)

    with patch.object(groups, "_lock_group", return_value=grp_row):
        with pytest.raises(ApiError) as e_dup:
            groups.replace_items(object(), admin, 5, [10, 10])
        assert e_dup.value.status == 400

    with (
        patch.object(groups, "_lock_group", return_value=grp_row),
        patch.object(groups, "_validate_ready_questions"),
        patch.object(groups, "ex", return_value=1),
        patch.object(groups.audit, "log"),
        patch.object(groups, "get", return_value={"group_id": 5, "question_count": 2}),
    ):
        assert groups.replace_items(object(), admin, 5, [10, 11])["question_count"] == 2

    with (
        patch.object(groups, "_lock_group", return_value=grp_row),
        patch.object(groups, "ex", return_value=1),
        patch.object(groups.audit, "log"),
    ):
        assert groups.delete(object(), admin, 5) == {"deleted": True, "group_id": 5}

    # add_items: 404, 409 (trước và sau lock), và thêm mới thành công
    with patch.object(groups, "_ensure_tables"), patch.object(groups, "begin", _fake_begin), patch.object(groups, "q1", return_value=None):
        with pytest.raises(ApiError) as e_add_nf:
            groups.add_items(admin, 5, [10], None)
        assert e_add_nf.value.status == 404

    with patch.object(groups, "_ensure_tables"), patch.object(groups, "begin", _fake_begin), patch.object(groups, "q1", return_value={"status": "published", "name": "G"}):
        with pytest.raises(ApiError):
            groups.add_items(admin, 5, [10], None)

    with (
        patch.object(groups, "_ensure_tables"),
        patch.object(groups, "begin", _fake_begin),
        patch.object(groups, "q1", return_value={"status": "draft", "name": "G"}),
        patch.object(groups, "_resolve_draft_question_ids", return_value=[]),
        patch.object(groups, "_lock_group", return_value={**grp_row, "status": "published"}),
    ):
        with pytest.raises(ApiError):
            groups.add_items(admin, 5, [10], None)

    with (
        patch.object(groups, "_ensure_tables"),
        patch.object(groups, "begin", _fake_begin),
        patch.object(groups, "q1", side_effect=[{"status": "draft", "name": "G"}, {"p": 1}]),
        patch.object(groups, "_resolve_draft_question_ids", return_value=[12]),
        patch.object(groups, "_lock_group", return_value=grp_row),
        patch.object(groups, "q", return_value=[{"question_id": 10}]),
        patch.object(groups, "_validate_ready_questions"),
        patch.object(groups, "ex", return_value=1) as m_add_ex,
        patch.object(groups.audit, "log"),
        patch.object(groups, "get", return_value={"group_id": 5, "question_count": 2}),
    ):
        added = groups.add_items(admin, 5, [10], [99])
    assert added["question_count"] == 2 and m_add_ex.call_count == 1


def test_pick_free_week_start_detach_and_publish_modes():
    today = datetime.now(timezone.utc).date()
    monday = today - timedelta(days=today.weekday())

    with patch.object(groups.weekly, "_tz", return_value=timezone.utc), patch.object(groups, "q", return_value=[]):
        assert groups._pick_free_week_start(object()) == monday

    with patch.object(groups.weekly, "_tz", return_value=timezone.utc), patch.object(groups, "q", return_value=[{"week_start": monday}]):
        assert groups._pick_free_week_start(object()) == monday + timedelta(days=7)

    used_two = [{"week_start": monday}, {"week_start": monday + timedelta(days=7)}]
    with patch.object(groups.weekly, "_tz", return_value=timezone.utc), patch.object(groups, "q", return_value=used_two):
        assert groups._pick_free_week_start(object()) == monday - timedelta(days=7)

    used_three = used_two + [{"week_start": monday - timedelta(days=7)}]
    with patch.object(groups.weekly, "_tz", return_value=timezone.utc), patch.object(groups, "q", return_value=used_three):
        assert groups._pick_free_week_start(object()) == monday + timedelta(days=14)

    groups._detach_from_draft_sets(object(), {})
    with patch.object(groups, "ex", return_value=1) as m_det_ex:
        groups._detach_from_draft_sets(object(), {10: 3, 11: 3})
    assert m_det_ex.call_count == 3

    admin = {"user_id": 1, "role": "admin"}
    draft_grp = {"group_id": 8, "name": "Nhóm A", "status": "draft"}

    with patch.object(groups, "_lock_group", return_value={**draft_grp, "status": "published"}):
        with pytest.raises(ApiError) as e_pub_st:
            groups.publish(object(), admin, 8)
        assert e_pub_st.value.status == 409

    with patch.object(groups, "_lock_group", return_value=draft_grp), patch.object(groups, "q", return_value=[]):
        with pytest.raises(ApiError) as e_empty:
            groups.publish(object(), admin, 8)
        assert e_empty.value.code == "EMPTY_GROUP"

    flagged_items = [{"position": 1, "question_id": 11, "status": "ready", "is_flagged": True}]
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", return_value=flagged_items),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_not_pub:
            groups.publish(object(), admin, 8)
        assert e_not_pub.value.code == "GROUP_NOT_PUBLISHABLE"

    items = [
        {"position": 1, "question_id": 11, "status": "ready", "is_flagged": False},
        {"position": 2, "question_id": 12, "status": "ready", "is_flagged": False},
    ]
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, [{"question_id": 11, "set_id": 2, "set_status": "closed"}]]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_used:
            groups.publish(object(), admin, 8)
        assert e_used.value.code == "QUESTION_ALREADY_USED"

    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, []]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_mode:
            groups.publish(object(), admin, 8, mode="bad_mode")
        assert e_mode.value.status == 400

    # Chặn cả câu đã nằm trong bộ đề đang mở (published) — mỗi câu chỉ xuất hiện 1 lần duy nhất
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, [{"question_id": 11, "set_id": 7, "set_status": "published"}]]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_pub_used:
            groups.publish(object(), admin, 8, mode="new_weekly_set")
        assert e_pub_used.value.code == "QUESTION_ALREADY_USED"

    # append_active khi chưa có bộ published -> tự tạo bộ mới; chỉ gỡ câu từ bộ nháp draft khác
    ws_existing = [{"question_id": 12, "set_id": 9, "set_status": "draft"}]
    with (
        patch.object(groups, "_lock_group", return_value=draft_grp),
        patch.object(groups, "q", side_effect=[items, ws_existing]),
        patch.object(groups.weekly, "_test_problems", return_value={}),
        patch.object(groups, "_pick_free_week_start", return_value=date(2026, 5, 4)),
        patch.object(groups, "q1", side_effect=[None, {"set_id": 20, "title": "Bộ Tuần"}, {"p": 0}, {"n": 2}]),
        patch.object(groups, "ex", return_value=1),
        patch.object(groups.audit, "log"),
        patch.object(groups, "get", return_value={"group_id": 8, "status": "published"}),
    ):
        res_append = groups.publish(object(), admin, 8, mode="append_active", set_title="Bộ Tuần")
    assert res_append["set_id"] == 20 and res_append["published_count"] == 2

    # new_weekly_set đóng bộ cũ (chạy CLOSE_HOOKS) và phát hành bộ mới hoàn toàn không trùng câu cũ
    hook_called: list[int] = []
    orig_hooks = list(groups.weekly.CLOSE_HOOKS)
    try:
        groups.weekly.CLOSE_HOOKS.append(lambda _c, sid: hook_called.append(sid) or {"ok": True})
        with (
            patch.object(groups, "_lock_group", return_value=draft_grp),
            patch.object(groups, "q", side_effect=[items, [], [{"set_id": 7, "title": "Cũ"}]]),
            patch.object(groups.weekly, "_test_problems", return_value={}),
            patch.object(groups, "_pick_free_week_start", return_value=date(2026, 5, 11)),
            patch.object(groups, "q1", side_effect=[{"set_id": 21, "title": "Mới"}, {"n": 2}]),
            patch.object(groups, "ex", return_value=1),
            patch.object(groups.audit, "log"),
            patch.object(groups, "get", return_value={"group_id": 8, "status": "published"}),
        ):
            res_new = groups.publish(object(), admin, 8, mode="new_weekly_set", set_title="Mới")
    finally:
        groups.weekly.CLOSE_HOOKS[:] = orig_hooks

    assert hook_called == [7]
    assert res_new["set_id"] == 21 and res_new["mode"] == "new_weekly_set"
