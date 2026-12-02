"""Unit tests cho `backend/app/services/comments.py` (khóa thảo luận trước nộp bài, giới hạn trả lời 1 cấp & chống BOLA khi xóa)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import comments


def test_ensure_table_and_assert_published_question_visible():
    conn = MagicMock()
    with patch.object(comments, "table_exists", return_value=False):
        comments._ensure_table(conn)
    conn.exec_driver_sql.assert_called_once()

    conn2 = MagicMock()
    with patch.object(comments, "table_exists", return_value=True):
        comments._ensure_table(conn2)
    conn2.exec_driver_sql.assert_not_called()

    with patch.object(comments, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            comments._assert_published_question_visible(object(), 10, write=False)
        assert e_nf.value.status == 404

    voided_row = {"question_id": 10, "status": "ready", "is_voided": True}
    with patch.object(comments, "q1", return_value=voided_row):
        assert comments._assert_published_question_visible(object(), 10, write=False) == voided_row
        with pytest.raises(ApiError) as e_void:
            comments._assert_published_question_visible(object(), 10, write=True)
        assert e_void.value.status == 409 and e_void.value.code == "QUESTION_VOIDED"


def test_can_user_comment_and_format_comment_badges():
    assert comments.can_user_comment(object(), {"user_id": 1, "role": "admin"}, question_id=10) is True
    with patch.object(comments, "q1", return_value=None):
        assert comments.can_user_comment(object(), {"user_id": 2, "role": "learner"}, question_id=10) is False
    with patch.object(comments, "q1", return_value={"ok": 1}):
        assert comments.can_user_comment(object(), {"user_id": 2, "role": "learner"}, question_id=10) is True

    base_row = {
        "comment_id": 1, "question_id": 10, "user_id": 2, "parent_comment_id": None,
        "username": None, "display_name": None, "avatar_url": None,
        "author_role": "learner", "author_solved": True, "content": "Hay!", "created_at": "now", "updated_at": None,
    }
    as_owner = comments._format_comment(base_row, {"user_id": 2, "role": "learner"})
    assert as_owner["author_badge"] == "solved" and as_owner["can_delete"] is True
    assert as_owner["username"] == "user_2" and as_owner["display_name"] == "Học viên #2"

    as_stranger = comments._format_comment({**base_row, "author_solved": False}, {"user_id": 99, "role": "learner"})
    assert as_stranger["author_badge"] == "attempted" and as_stranger["can_delete"] is False

    as_admin_author = comments._format_comment({**base_row, "author_role": "admin"}, {"user_id": 99, "role": "admin"})
    assert as_admin_author["author_badge"] == "admin" and as_admin_author["can_delete"] is True


def test_fetch_enriched_and_list_comments_builds_one_level_tree():
    raw_rows = [
        {
            "comment_id": 1, "question_id": 10, "user_id": 2, "parent_comment_id": None,
            "username": "sv1", "display_name": "SV 1", "avatar_url": None,
            "author_role": "learner", "author_solved": True, "content": "Root", "created_at": "t1", "updated_at": None,
        },
        {
            "comment_id": 2, "question_id": 10, "user_id": 1, "parent_comment_id": 1,
            "username": "ad", "display_name": "Admin", "avatar_url": None,
            "author_role": "admin", "author_solved": False, "content": "Reply", "created_at": "t2", "updated_at": None,
        },
    ]
    with patch.object(comments, "q", return_value=[raw_rows[1]]) as m_q:
        only_one = comments._fetch_enriched_comments(object(), 10, only_comment_id=2)
    assert len(only_one) == 1
    assert m_q.call_args.kwargs == {"q": 10, "cid": 2}

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible"),
        patch.object(comments, "q", return_value=raw_rows),
        patch.object(comments, "can_user_comment", return_value=True),
    ):
        tree = comments.list_comments(object(), {"user_id": 2, "role": "learner"}, 10)

    assert tree["total_count"] == 2
    assert tree["can_comment"] is True
    assert len(tree["items"]) == 1
    assert len(tree["items"][0]["replies"]) == 1
    assert tree["items"][0]["replies"][0]["comment_id"] == 2


def test_create_comment_validates_gates_depth_and_creates_reply():
    learner = {"user_id": 2, "role": "learner"}
    visible_q = {"question_id": 10, "status": "ready", "is_voided": False}

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=False),
    ):
        with pytest.raises(ApiError) as e_gate:
            comments.create_comment(object(), learner, 10, "Xin gợi ý")
        assert e_gate.value.status == 409 and e_gate.value.code == "SUBMISSION_REQUIRED"

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=True),
    ):
        with pytest.raises(ApiError) as e_short:
            comments.create_comment(object(), learner, 10, "a")
        assert e_short.value.status == 400

    # Bình luận cha không thuộc cùng question_id -> 400
    wrong_parent = {"comment_id": 55, "question_id": 999, "parent_comment_id": None}
    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=True),
        patch.object(comments, "q1", return_value=wrong_parent),
    ):
        with pytest.raises(ApiError) as e_wrong_q:
            comments.create_comment(object(), learner, 10, "Trả lời nhầm câu", parent_comment_id=55)
        assert e_wrong_q.value.status == 400

    # Bình luận cha đã là cấp con -> 400
    nested_parent = {"comment_id": 55, "question_id": 10, "parent_comment_id": 12}
    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=True),
        patch.object(comments, "q1", return_value=nested_parent),
    ):
        with pytest.raises(ApiError) as e_depth:
            comments.create_comment(object(), learner, 10, "Trả lời cấp 2", parent_comment_id=55)
        assert e_depth.value.status == 400 and "1 cấp" in e_depth.value.message

    # Tạo thành công trả lời cấp 1
    valid_parent = {"comment_id": 55, "question_id": 10, "parent_comment_id": None}
    enriched_row = {
        "comment_id": 88, "question_id": 10, "user_id": 2, "parent_comment_id": 55,
        "username": "sv2", "display_name": "SV 2", "avatar_url": None,
        "author_role": "learner", "author_solved": True, "content": "Cảm ơn bạn!", "created_at": "now", "updated_at": None,
    }
    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=True),
        patch.object(comments, "q1", side_effect=[valid_parent, {"comment_id": 88}]),
        patch.object(comments.audit, "log") as m_audit,
        patch.object(comments, "_fetch_enriched_comments", return_value=[enriched_row]),
    ):
        created = comments.create_comment(object(), learner, 10, "  Cảm ơn bạn!  ", parent_comment_id=55)
    assert created["comment_id"] == 88 and created["parent_comment_id"] == 55
    assert m_audit.called


def test_delete_comment_handles_not_found_bola_and_valid_delete():
    visible_q = {"question_id": 10, "status": "ready", "is_voided": False}
    comment_owned_by_user_2 = {"comment_id": 77, "question_id": 10, "user_id": 2}

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "q1", return_value=None),
    ):
        with pytest.raises(ApiError) as e_nf:
            comments.delete_comment(object(), {"user_id": 2, "role": "learner"}, question_id=10, comment_id=999)
        assert e_nf.value.status == 404

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "q1", return_value=comment_owned_by_user_2),
    ):
        with pytest.raises(ApiError) as e_bola:
            comments.delete_comment(object(), {"user_id": 99, "role": "learner"}, question_id=10, comment_id=77)
        assert e_bola.value.status == 403 and e_bola.value.code == "FORBIDDEN"

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "q1", return_value=comment_owned_by_user_2),
        patch.object(comments, "ex", return_value=1) as m_ex,
        patch.object(comments.audit, "log") as m_audit,
    ):
        res = comments.delete_comment(object(), {"user_id": 1, "role": "admin"}, question_id=10, comment_id=77)
    assert res == {"deleted": True, "comment_id": 77}
    assert m_ex.called and m_audit.called
