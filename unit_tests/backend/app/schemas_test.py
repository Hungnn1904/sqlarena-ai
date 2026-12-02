"""Unit tests cho `backend/app/schemas.py` (ràng buộc dữ liệu đầu vào Pydantic v2)."""
from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError

from app import schemas


def test_job_and_draft_schemas_validate_constraints_and_extra_forbid():
    sq = schemas.SkillQuantityItem(skill_id=2, quantity=5)
    job = schemas.JobCreate(difficulty=2, skill_quantities=[sq], topic="JOIN", auto_run=True)
    assert job.difficulty == 2 and job.sync_run is False

    with pytest.raises(ValidationError):
        schemas.JobCreate(difficulty=4)
    with pytest.raises(ValidationError):
        schemas.JobCreate(difficulty=1, unexpected_field=123)  # type: ignore[call-arg]

    ap = schemas.ApproveBody(selected_run_id=3, custom_sql="SELECT 1", note="ok")
    assert ap.selected_run_id == 3
    bulk = schemas.BulkApproveBody(draft_ids=[1, 2])
    assert bulk.draft_ids == [1, 2]

    mq = schemas.ManualQuestionBody(
        title="Truy vấn đơn hàng",
        question="Liệt kê toàn bộ đơn hàng đã giao thành công.",
        reference_sql="SELECT 1",
        difficulty=1,
        skill_ids=[1],
        compare_mode="ordered",
    )
    assert mq.compare_mode == "ordered"
    with pytest.raises(ValidationError):
        schemas.ManualQuestionBody(
            title="Truy vấn",
            question="Liệt kê toàn bộ đơn hàng đã giao.",
            reference_sql="SELECT 1",
            difficulty=1,
            skill_ids=[1],
            compare_mode="invalid",
        )


def test_group_weekly_setting_and_gateway_schemas():
    g_create = schemas.QuestionGroupCreateBody(name="Nhóm 1")
    assert g_create.question_ids == [] and g_create.draft_ids == []
    assert schemas.QuestionGroupUpdateBody(name="Nhóm 1B").description is None
    assert schemas.QuestionGroupItemsBody(question_ids=[1, 2]).question_ids == [1, 2]
    assert schemas.QuestionGroupAddItemsBody().question_ids == []
    pub = schemas.QuestionGroupPublishBody(mode="new_weekly_set", set_title="Tuần 1")
    assert pub.mode == "new_weekly_set"

    assert schemas.RejectBody(reason="Sai logic").reason == "Sai logic"
    assert schemas.RetireBody(reason="Đề trùng").reason == "Đề trùng"
    assert schemas.RestoreBody(note="Khôi phục").note == "Khôi phục"
    assert schemas.SourceBody(is_source=True).is_source is True
    assert schemas.DraftEditBody(title="Tiêu đề mới").question is None
    assert schemas.RequeueBody(note="Chạy lại").note == "Chạy lại"

    assert schemas.SettingBody(value={"easy": 1, "hard": 2}).value == {"easy": 1, "hard": 2}
    with pytest.raises(ValidationError):
        schemas.SettingBody(value={"easy": "not-strict-int"})  # type: ignore[arg-type]

    ws = schemas.WeeklySetCreate(week_start=date(2026, 12, 1), title="Tuần 12")
    assert ws.week_start == date(2026, 12, 1)
    assert schemas.WeeklyItemsBody(question_ids=[10]).question_ids == [10]

    gw = schemas.GatewayKeyBody(api_key="sk-test-valid-key-123456")
    assert gw.base_url == "https://apithat.dev/v1" and gw.persist_env is True


def test_auth_learner_and_report_schemas():
    reg = schemas.RegisterBody(email="sv@ptit.edu.vn", username="sv01", password="secret123")
    assert reg.display_name is None
    login = schemas.LoginBody(identifier="sv01", password="secret123")
    assert login.identifier == "sv01"
    assert schemas.ProfileUpdateBody(display_name="Sinh viên").bio is None
    assert schemas.PasswordChangeBody(current_password="old", new_password="newpassword").new_password == "newpassword"
    assert schemas.AdminUserUpdateBody(role="admin", status="active").role == "admin"
    with pytest.raises(ValidationError):
        schemas.AdminUserUpdateBody(role="superadmin")

    run = schemas.SqlRunBody(question_id="q1", sql="SELECT 1")
    assert run.question_id == "q1"
    coach = schemas.AiCoachBody(question_id=5, mode="autofix", error_context="syntax error")
    assert coach.mode == "autofix"
    assert schemas.QuestionVoteBody(vote=-1).vote == -1
    with pytest.raises(ValidationError):
        schemas.QuestionVoteBody(vote=2)

    rep = schemas.QuestionReportBody(reason_type="other", comment="Thiếu mô tả cột")
    assert rep.reason_type == "other"
    cmt = schemas.QuestionCommentBody(content="Câu hỏi rất rõ", parent_comment_id=3)
    assert cmt.parent_comment_id == 3
    res = schemas.ResolveReportBody(action="rework", updated_sql="SELECT 2")
    assert res.action == "rework"
    with pytest.raises(ValidationError):
        schemas.ResolveReportBody(action="unknown")
