"""Unit tests cho `backend/app/services/feedback.py` (vote 👍/👎, báo lỗi 🚩, gắn bộ đếm quản trị & resolve Human-in-the-loop)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import feedback


@contextmanager
def _fake_begin():
    yield MagicMock()


def test_ensure_tables_normalize_reason_visibility_and_learner_feedback():
    conn = MagicMock()
    with patch.object(feedback, "table_exists", side_effect=[True, False]):
        feedback._ensure_tables(conn)
    conn.exec_driver_sql.assert_called_once()

    assert feedback.normalize_reason_type("ambiguous_prompt") == "ambiguous_prompt"
    assert feedback.normalize_reason_type(feedback.REASON_LABELS["wrong_answer_or_testcase"]) == "wrong_answer_or_testcase"
    with pytest.raises(ApiError) as e_bad_rt:
        feedback.normalize_reason_type("unlisted_reason")
    assert e_bad_rt.value.status == 400

    with patch.object(feedback, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            feedback._assert_published_question_visible(object(), 10)
        assert e_nf.value.status == 404

    with patch.object(feedback, "q1", return_value={"question_id": 10, "status": "retired", "is_voided": False}):
        with pytest.raises(ApiError) as e_void:
            feedback._assert_published_question_visible(object(), 10)
        assert e_void.value.code == "QUESTION_VOIDED"

    visible_row = {"question_id": 10, "status": "ready", "is_voided": False}
    with patch.object(feedback, "q1", return_value=visible_row):
        assert feedback._assert_published_question_visible(object(), 10) == visible_row

    rep_row = {"report_id": 3, "question_id": 10, "user_id": 5, "reason_type": "other", "comment": "Lỗi", "status": "open", "created_at": "t"}
    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[{"upvotes": 4, "downvotes": 1}, {"vote": 1}, rep_row]),
    ):
        lf = feedback.learner_feedback_for_question(object(), 10, user_id=5, attempt_count=2)
    assert lf["upvotes"] == 4 and lf["my_vote"] == 1 and lf["can_vote"] is True
    assert lf["my_open_report"]["reason_label"] == "Khác"


def test_cast_vote_submit_report_and_admin_feedback_views():
    with patch.object(feedback, "_ensure_tables"), patch.object(feedback, "_assert_published_question_visible"):
        with pytest.raises(ApiError) as e_bad:
            feedback.cast_vote(object(), user_id=5, question_id=10, vote=2)
        assert e_bad.value.status == 400

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
        patch.object(feedback, "q1", return_value={"n": 0}),
    ):
        with pytest.raises(ApiError) as e_req:
            feedback.cast_vote(object(), user_id=5, question_id=10, vote=1)
        assert e_req.value.code == "SUBMISSION_REQUIRED"

    # vote == 0 (xóa vote) & vote == 1 (upsert vote)
    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
        patch.object(feedback, "q1", return_value={"n": 1}),
        patch.object(feedback, "ex", return_value=1) as m_vote_ex,
        patch.object(feedback, "_vote_counts", return_value={"upvotes": 0, "downvotes": 0, "my_vote": None}),
    ):
        assert feedback.cast_vote(object(), 5, 10, 0)["my_vote"] is None
        assert feedback.cast_vote(object(), 5, 10, 1)["can_vote"] is True
    assert m_vote_ex.call_count == 2

    # submit_report: bình luận ngắn -> 400, đã có report mở -> 409, hợp lệ -> tạo mới
    with patch.object(feedback, "_ensure_tables"), patch.object(feedback, "_assert_published_question_visible"):
        with pytest.raises(ApiError) as e_short:
            feedback.submit_report(object(), 5, 10, "other", "ab")
        assert e_short.value.status == 400

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
        patch.object(feedback, "q1", return_value=None),
    ):
        with pytest.raises(ApiError) as e_open:
            feedback.submit_report(object(), 5, 10, "other", "Đề bị thiếu mô tả")
        assert e_open.value.code == "OPEN_REPORT_EXISTS"

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_assert_published_question_visible"),
        patch.object(feedback, "q1", return_value={"report_id": 12, "reason_type": "other", "comment": "Đề sai"}),
        patch.object(feedback.audit, "log") as m_rep_audit,
    ):
        rep = feedback.submit_report(object(), 5, 10, "other", "  Đề sai  ")
    assert rep["report_id"] == 12 and m_rep_audit.called

    # attach_admin_feedback_counts, question_feedback_detail, list_admin_feedback
    assert feedback.attach_admin_feedback_counts(object(), []) == []
    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(
            feedback,
            "q",
            side_effect=[
                [{"question_id": 10, "up": 3, "down": 1}],
                [{"question_id": 10, "open_n": 1, "total_n": 2}],
            ],
        ),
    ):
        enriched = feedback.attach_admin_feedback_counts(object(), [{"question_id": 10}])
    assert enriched[0]["upvotes"] == 3 and enriched[0]["open_reports_count"] == 1

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "_vote_counts", return_value={"upvotes": 2, "downvotes": 0, "my_vote": None}),
        patch.object(feedback, "q", return_value=[{"report_id": 1, "status": "open", "reason_type": "other"}]),
    ):
        qfd = feedback.question_feedback_detail(object(), 10)
    assert qfd["open_reports_count"] == 1 and qfd["total_reports_count"] == 1

    with (
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", return_value={"n": 1}),
        patch.object(feedback, "q", return_value=[{"report_id": 1, "status": "open", "reason_type": "other"}]),
    ):
        laf = feedback.list_admin_feedback(object(), status="open", question_id=10, page=1, size=20)
    assert laf["total"] == 1 and len(laf["items"]) == 1


def test_resolve_report_covers_precheck_dismiss_retire_rework_and_return_needs_human():
    admin = {"user_id": 1, "role": "admin"}
    open_rep = {"report_id": 9, "question_id": 10, "status": "open", "reason_type": "other"}
    q_ready = {
        "question_id": 10, "world_id": 1, "title": "Q10", "question": "Đếm nhân sự",
        "reference_sql": "SELECT employee_id FROM employees", "compare_mode": "unordered",
        "difficulty": 1, "skill_ids": [1], "tables_used": ["employees"], "schema_text": "",
        "status": "ready", "source_draft_id": 55,
    }

    # 1) Pre-check của nhánh rework kèm SQL: 404 report, 409 closed, 404 question, lỗi SQL, 0 dòng
    for side, code in (
        ([None], 404),
        ([{"question_id": 10, "status": "resolved"}], 409),
        ([{"question_id": 10, "status": "open"}, None], 404),
    ):
        with patch.object(feedback, "begin", _fake_begin), patch.object(feedback, "_ensure_tables"), patch.object(feedback, "q1", side_effect=side):
            with pytest.raises(ApiError) as exc_info:
                feedback.resolve_report(admin, 9, {"action": "rework", "updated_sql": "SELECT 1"})
            assert exc_info.value.status == code

    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[{"question_id": 10, "status": "open"}, {"reference_sql": "SELECT 1"}]),
        patch.object(feedback.submissions, "guard_select", side_effect=ValueError("bad sql")),
    ):
        with pytest.raises(ApiError) as e_sql_err:
            feedback.resolve_report(admin, 9, {"action": "rework", "updated_sql": "DROP TABLE x"})
        assert e_sql_err.value.status == 400

    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[{"question_id": 10, "status": "open"}, {"reference_sql": "SELECT 1"}]),
        patch.object(feedback.submissions, "guard_select", return_value="SELECT 1 WHERE 1=0"),
        patch.object(feedback.submissions, "execute_sandbox_sql", return_value={"columns": ["x"], "rows": [], "row_count": 0}),
    ):
        with pytest.raises(ApiError) as e_zero:
            feedback.resolve_report(admin, 9, {"action": "rework", "updated_sql": "SELECT 1 WHERE 1=0"})
        assert e_zero.value.status == 400

    # 2) Lỗi kiểm tra khóa trong transaction chính (404 report, 409 closed, 404 question, 400 bad action)
    for side, code in (
        ([None], 404),
        ([{**open_rep, "status": "dismissed"}], 409),
        ([open_rep, None], 404),
    ):
        with patch.object(feedback, "begin", _fake_begin), patch.object(feedback, "_ensure_tables"), patch.object(feedback, "q1", side_effect=side):
            with pytest.raises(ApiError) as exc_info2:
                feedback.resolve_report(admin, 9, {"action": "dismiss"})
            assert exc_info2.value.status == code

    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, q_ready]),
    ):
        with pytest.raises(ApiError) as e_act:
            feedback.resolve_report(admin, 9, {"action": "invalid_action"})
        assert e_act.value.status == 400

    # 3) action == "dismiss"
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, q_ready, {**open_rep, "status": "dismissed"}]),
        patch.object(feedback, "ex", return_value=1),
        patch.object(feedback.audit, "log"),
        patch("app.services.questions.admin_detail", return_value={"question_id": 10}),
    ):
        res_dis = feedback.resolve_report(admin, 9, {"action": "dismiss", "admin_note": "Không lỗi"})
    assert res_dis["report"]["status"] == "dismissed"

    # 4) action == "retire" (khi câu hỏi đang ready vs đã retired sẵn)
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, q_ready, {**open_rep, "status": "resolved"}]),
        patch.object(feedback, "ex", return_value=1),
        patch("app.services.questions.retire") as m_ret,
        patch("app.services.questions.admin_detail", return_value={"question_id": 10, "status": "retired"}),
    ):
        feedback.resolve_report(admin, 9, {"action": "retire"})
    m_ret.assert_called_once()

    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, {**q_ready, "status": "retired"}, {**open_rep, "status": "resolved"}]),
        patch.object(feedback, "ex", return_value=1),
        patch("app.services.questions._sync_draft_rejected_on_retire", return_value=55),
        patch("app.services.weekly.on_question_retired", return_value="removed_from_published_set"),
        patch.object(feedback.audit, "log") as m_ret_aud,
        patch("app.services.questions.admin_detail", return_value={"question_id": 10, "status": "retired"}),
    ):
        feedback.resolve_report(admin, 9, {"action": "retire"})
    assert m_ret_aud.called

    # 5) action == "rework" có SQL mới -> cập nhật trực tiếp câu hỏi + test_cases + draft nguồn
    world_meta = {"world_id": 1, "dataset_version": 2, "schema_description": {"tables": [{"table": "employees"}]}}
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(
            feedback,
            "q1",
            side_effect=[
                {"question_id": 10, "status": "open"},
                {"reference_sql": "SELECT employee_id FROM employees"},
                open_rep,
                q_ready,
                world_meta,
                {**open_rep, "status": "resolved"},
            ],
        ),
        patch.object(feedback.submissions, "guard_select", return_value="SELECT employee_id FROM employees"),
        patch.object(
            feedback.submissions,
            "execute_sandbox_sql",
            return_value={"columns": ["employee_id"], "rows": [{"employee_id": 1}], "row_count": 1},
        ),
        patch.object(feedback, "ex", return_value=1),
        patch.object(feedback.audit, "log"),
        patch("app.services.questions.admin_detail", return_value={"question_id": 10, "status": "ready"}),
    ):
        reworked = feedback.resolve_report(admin, 9, {"action": "rework", "updated_sql": "SELECT employee_id FROM employees"})
    assert reworked["report"]["status"] == "resolved"

    # 6) action == "return_needs_human" (draft approved -> return_needs_human; draft khác -> _unpublish; seed không có draft -> tạo draft mới)
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, q_ready, {"status": "approved"}, {**open_rep, "status": "resolved"}]),
        patch.object(feedback, "ex", return_value=1),
        patch("app.services.drafts.return_needs_human") as m_rnh1,
        patch("app.services.questions.admin_detail", return_value={"question_id": 10}),
    ):
        feedback.resolve_report(admin, 9, {"action": "return_needs_human"})
    m_rnh1.assert_called_once()

    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, q_ready, {"status": "needs_human"}, {**open_rep, "status": "resolved"}]),
        patch.object(feedback, "ex", return_value=1),
        patch("app.services.drafts._unpublish_live_question_for_draft") as m_unpub,
        patch("app.services.questions.admin_detail", return_value={"question_id": 10}),
    ):
        feedback.resolve_report(admin, 9, {"action": "return_needs_human"})
    m_unpub.assert_called_once()

    seed_q = {**q_ready, "source_draft_id": None, "tables_used": []}
    seed_world = {"schema_description": {"tables": [{"table": "employees"}]}, "fk_relations": [], "business_rules": ["R1"]}
    with (
        patch.object(feedback, "begin", _fake_begin),
        patch.object(feedback, "_ensure_tables"),
        patch.object(feedback, "q1", side_effect=[open_rep, seed_q, seed_world, {"draft_id": 77}, {**open_rep, "status": "resolved"}]),
        patch.object(feedback, "ex", return_value=1),
        patch("app.services.drafts.return_needs_human") as m_rnh2,
        patch("app.services.questions.admin_detail", return_value={"question_id": 10}),
    ):
        feedback.resolve_report(admin, 9, {"action": "return_needs_human"})
    m_rnh2.assert_called_once()
