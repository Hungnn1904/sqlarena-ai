"""Unit tests cho `backend/app/services/comments.py` (khóa thảo luận trước nộp bài, giới hạn trả lời 1 cấp & chống BOLA khi xóa)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import comments


def test_can_user_comment_allows_admin_and_checks_learner_submission():
    assert comments.can_user_comment(object(), {"user_id": 1, "role": "admin"}, question_id=10) is True

    with patch.object(comments, "q1", return_value=None):
        assert comments.can_user_comment(object(), {"user_id": 2, "role": "learner"}, question_id=10) is False
    with patch.object(comments, "q1", return_value={"ok": 1}):
        assert comments.can_user_comment(object(), {"user_id": 2, "role": "learner"}, question_id=10) is True


def test_format_comment_assigns_role_badges_and_delete_permissions():
    base_row = {
        "comment_id": 1, "question_id": 10, "user_id": 2, "parent_comment_id": None,
        "username": "sv1", "display_name": "Sinh Viên 1", "avatar_url": None,
        "author_role": "learner", "author_solved": True, "content": "Hay!", "created_at": "now", "updated_at": None,
    }
    as_owner = comments._format_comment(base_row, {"user_id": 2, "role": "learner"})
    assert as_owner["author_badge"] == "solved" and as_owner["can_delete"] is True

    as_stranger = comments._format_comment({**base_row, "author_solved": False}, {"user_id": 99, "role": "learner"})
    assert as_stranger["author_badge"] == "attempted" and as_stranger["can_delete"] is False

    as_admin = comments._format_comment(base_row, {"user_id": 1, "role": "admin"})
    assert as_admin["can_delete"] is True


def test_create_comment_blocks_unsubmitted_short_text_and_nested_second_level_replies():
    learner = {"user_id": 2, "role": "learner"}
    visible_q = {"question_id": 10, "status": "ready", "is_voided": False}

    # Chưa nộp bài -> 409 SUBMISSION_REQUIRED
    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=False),
    ):
        with pytest.raises(ApiError) as e_gate:
            comments.create_comment(object(), learner, 10, "Xin gợi ý")
        assert e_gate.value.status == 409 and e_gate.value.code == "SUBMISSION_REQUIRED"

    # Nội dung < 2 ký tự -> 400
    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "can_user_comment", return_value=True),
    ):
        with pytest.raises(ApiError) as e_short:
            comments.create_comment(object(), learner, 10, "a")
        assert e_short.value.status == 400

    # Trả lời vào bình luận con (cấp 2) -> 400 (chỉ cho phép 1 cấp)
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


def test_delete_comment_prevents_bola_deletion_by_other_learners():
    visible_q = {"question_id": 10, "status": "ready", "is_voided": False}
    comment_owned_by_user_2 = {"comment_id": 77, "question_id": 10, "user_id": 2}

    with (
        patch.object(comments, "_ensure_table"),
        patch.object(comments, "_assert_published_question_visible", return_value=visible_q),
        patch.object(comments, "q1", return_value=comment_owned_by_user_2),
    ):
        with pytest.raises(ApiError) as e_bola:
            comments.delete_comment(object(), {"user_id": 99, "role": "learner"}, question_id=10, comment_id=77)
        assert e_bola.value.status == 403 and e_bola.value.code == "FORBIDDEN"
