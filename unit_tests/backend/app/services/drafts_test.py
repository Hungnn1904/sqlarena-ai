"""Unit tests cho `backend/app/services/drafts.py` (truy vấn, máy trạng thái kiểm duyệt, thu hồi kệ tuần & phê duyệt)."""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import drafts


@contextmanager
def _fake_begin():
    yield MagicMock()


class _FakeHeartbeat:
    def __init__(self, *_a, **_kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def check(self):
        return None


def _sample_draft(**overrides) -> dict:
    base = {
        "draft_id": 10,
        "world_id": 1,
        "job_id": 5,
        "title": "Thống kê nhân viên",
        "question": "Đếm nhân viên theo phòng ban.",
        "reference_sql": "SELECT department_id, COUNT(*) AS n FROM employees GROUP BY department_id",
        "compare_mode": "unordered",
        "difficulty": 1,
        "skill_ids": [1],
        "tables_used": ["employees"],
        "schema_text": "employees(employee_id, department_id)",
        "status": "needs_human",
        "status_reason": "semantic_audit_flagged",
        "gen_model": "ollama:qwen",
        "gen_prompt_version": "v1",
        "retry_count": 0,
        "review_attempts": 1,
        "review_lease_version": 2,
        "locked_by": "admin:1",
        "blueprint": {"candidate": {"business_domain": "HR"}, "source_question_ids": [1]},
        "validation_report": {},
        "created_at": "2026-05-01",
        "updated_at": "2026-05-01",
    }
    return {**base, **overrides}


def test_list_drafts_and_detail_scrub_models_and_attach_dossier():
    with (
        patch.object(
            drafts,
            "q1",
            return_value={
                "n": 31,
                "total_all": 276,
                "needs_human": 31,
                "approved": 240,
                "rejected": 5,
                "in_progress": 0,
            },
        ),
        patch.object(drafts, "q", return_value=[{"draft_id": 10, "gen_model": "ollama:llama3", "status": "needs_human", "job_id": 5}]),
        patch.object(drafts.sr, "get", return_value=3),
        patch.object(drafts.draft_dossier, "attach_live_progress", side_effect=lambda _c, items, **_kw: items),
    ):
        listed = drafts.list_drafts(object(), status="needs_human", job_id=5, difficulty=1, page=1, size=2000)
    assert listed["total"] == 31
    assert listed["items"][0]["gen_model"] == "Model A"
    assert listed["status_counts"] == {
        "all": 276,
        "needs_human": 31,
        "approved": 240,
        "rejected": 5,
        "in_progress": 0,
    }

    with patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            drafts.detail(object(), 999)
        assert e_nf.value.status == 404

    d_row = _sample_draft()
    runs = [{"run_id": 1, "sample_index": 0, "review_model": "qwen2.5", "review_round": 1}]
    logs = [
        {"log_id": 1, "stage": "audit", "passed": True, "review_model": "llama3", "raw_output": "{}"},
        {"log_id": 2, "stage": "decision", "passed": False, "review_model": "gpt-5.6-sol", "raw_output": None},
    ]
    fake_dossier = {"repair_and_traps": {"traps": ["Bẫy NULL"]}}
    with (
        patch.object(drafts, "q1", side_effect=[d_row, {"question_id": 77, "status": "ready", "weekly_position": 2}, {"job_id": 5, "topic": "Lương"}]),
        patch.object(drafts, "q", side_effect=[runs, logs, [{"skill_id": 1, "code": "S1", "name": "SELECT"}]]),
        patch.object(drafts.draft_dossier, "build_acceptance_dossier", return_value=fake_dossier),
    ):
        det = drafts.detail(object(), 10)
    assert det["gen_model"] == "Model A"
    assert det["job_topic"] == "Lương"
    assert det["traps"] == ["Bẫy NULL"]
    assert det["review_logs"][0]["review_model"] == "Auditor"
    assert "raw_output" not in det["review_logs"][0]


def test_unpublish_requeue_edit_return_needs_human_and_reject_flows():
    admin = {"user_id": 1, "role": "admin"}

    # _unpublish_live_question_for_draft: không có live question -> None; có published set -> gỡ + đánh lại position + audit
    with patch.object(drafts, "q1", return_value=None):
        assert drafts._unpublish_live_question_for_draft(object(), 10, "retire") is None

    ex_calls: list[str] = []
    with (
        patch.object(drafts, "q1", return_value={"question_id": 500}),
        patch.object(drafts, "q", return_value=[{"set_id": 3, "set_status": "published"}]),
        patch.object(drafts, "ex", side_effect=lambda _c, sql, **_kw: ex_calls.append(sql) or 1),
        patch.object(drafts.audit, "log") as m_unpub_audit,
    ):
        assert drafts._unpublish_live_question_for_draft(object(), 10, "retire") == 500
    assert len(ex_calls) == 4 and m_unpub_audit.called

    # edit & requeue: chặn input rỗng / 404 / sai trạng thái, cho phép trên needs_human
    with pytest.raises(ApiError) as e_empty:
        drafts.edit(object(), admin, 10, None, None, "note")
    assert e_empty.value.status == 400

    with patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError) as e_rq_nf:
            drafts.requeue(object(), admin, 10, "note")
        assert e_rq_nf.value.status == 404

    with patch.object(drafts, "q1", return_value={"draft_id": 10, "status": "approved"}):
        with pytest.raises(ApiError) as e_state:
            drafts.requeue(object(), admin, 10, "re-run")
        assert e_state.value.status == 409

    with (
        patch.object(drafts, "q1", return_value=_sample_draft(status="needs_human")),
        patch.object(drafts, "ex", return_value=1),
        patch.object(drafts.audit, "log"),
        patch.object(drafts, "detail", return_value={"draft_id": 10, "status": "pending"}),
    ):
        assert drafts.edit(object(), admin, 10, "Tiêu đề mới", None, "sửa lỗi")["status"] == "pending"
        assert drafts.requeue(object(), admin, 10, None)["status"] == "pending"

    # return_needs_human: 404, 409, và thành công từ approved
    with patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError) as e_rnh_nf:
            drafts.return_needs_human(object(), admin, 12, "note")
        assert e_rnh_nf.value.status == 404

    with patch.object(drafts, "q1", return_value={"draft_id": 12, "status": "needs_human"}):
        with pytest.raises(ApiError) as e_ret:
            drafts.return_needs_human(object(), admin, 12, "note")
        assert e_ret.value.status == 409

    with (
        patch.object(drafts, "q1", return_value=_sample_draft(draft_id=12, status="approved")),
        patch.object(drafts, "ex", return_value=1),
        patch.object(drafts, "_unpublish_live_question_for_draft", return_value=501) as m_unpub,
        patch.object(drafts.audit, "log"),
        patch.object(drafts, "detail", return_value={"draft_id": 12, "status": "needs_human"}),
    ):
        res_rnh = drafts.return_needs_human(object(), admin, 12, " Rà lại ")
    assert res_rnh["status"] == "needs_human" and m_unpub.called

    # reject: 404, chặn trạng thái không hợp lệ, và thành công trên approved (gỡ câu hỏi live)
    with patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError):
            drafts.reject(object(), admin, 12, "trùng")
    for blocked in ("pending", "reviewing", "rejected"):
        with patch.object(drafts, "q1", return_value={"status": blocked}):
            with pytest.raises(ApiError):
                drafts.reject(object(), admin, 12, "trùng")

    with (
        patch.object(drafts, "q1", return_value={"status": "approved"}),
        patch.object(drafts, "ex", return_value=1),
        patch.object(drafts, "_unpublish_live_question_for_draft", return_value=502) as m_rej_unpub,
        patch.object(drafts.audit, "log"),
        patch.object(drafts, "detail", return_value={"draft_id": 12, "status": "rejected"}),
    ):
        assert drafts.reject(object(), admin, 12, "sai đề")["status"] == "rejected"
    assert m_rej_unpub.called


def test_approve_handles_validation_errors_infra_failure_gate_block_lease_lost_and_success():
    admin = {"user_id": 1, "role": "admin"}
    d_locked = _sample_draft(reference_sql=None)

    # 1) 404 & 409 INVALID_STATE
    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            drafts.approve(admin, 10)
        assert e_nf.value.status == 404

    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", return_value={"status": "approved"}):
        with pytest.raises(ApiError) as e_st:
            drafts.approve(admin, 10)
        assert e_st.value.status == 409

    # 2) selected_run_id không hợp lệ & thiếu hoàn toàn SQL -> gọi _back_to_human + 400
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", return_value=120),
        patch.object(drafts, "q1", side_effect=[{"status": "needs_human"}, d_locked, {"model_sql": "", "exec_status": "error"}]),
        patch.object(drafts, "ex", return_value=1) as m_back,
    ):
        with pytest.raises(ApiError) as e_bad_run:
            drafts.approve(admin, 10, selected_run_id=99)
        assert e_bad_run.value.status == 400 and m_back.called

    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", return_value=120),
        patch.object(drafts, "q1", side_effect=[{"status": "needs_human"}, d_locked]),
        patch.object(drafts, "ex", return_value=1),
    ):
        with pytest.raises(ApiError) as e_no_sql:
            drafts.approve(admin, 10)
        assert e_no_sql.value.status == 400

    # Helper chạy giai đoạn chuẩn bị approve chung
    prep_q1 = [
        {"status": "needs_human"},
        _sample_draft(),
        {"name": "enterprise", "dataset_version": 2},
        {"r": 2},
    ]

    # 3) Lỗi hạ tầng ValueError -> 503 REVIEW_INFRA_ERROR
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", side_effect=[120, 20]),
        patch.object(drafts, "q1", side_effect=list(prep_q1)),
        patch.object(drafts, "load_engine_data", return_value={}),
        patch.object(drafts.eng, "load_engine_config", return_value={}),
        patch.object(drafts, "verify_catalog", side_effect=ValueError("catalog mismatch")),
        patch.object(drafts, "ex", return_value=1),
    ):
        with pytest.raises(ApiError) as e_infra:
            drafts.approve(admin, 10)
        assert e_infra.value.status == 503 and e_infra.value.code == "REVIEW_INFRA_ERROR"

    # 4) Không qua cổng bắt buộc -> 409 MANDATORY_GATE_FAILED
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", side_effect=[120, 20]),
        patch.object(drafts, "q1", side_effect=list(prep_q1)),
        patch.object(drafts, "load_engine_data", return_value={}),
        patch.object(drafts.eng, "load_engine_config", return_value={}),
        patch.object(drafts, "verify_catalog"),
        patch.object(drafts.rv, "build_datasets", return_value=[]),
        patch.object(drafts.pr, "build_context", return_value={}),
        patch.object(drafts, "Heartbeat", _FakeHeartbeat),
        patch.object(drafts.rv, "review_draft", return_value={"status": "needs_human", "reasons": ["empty_result"]}),
        patch.object(drafts, "_admin_resolve", return_value={"status": "needs_human", "reasons": ["empty_result"]}),
        patch.object(drafts, "ex", return_value=1),
    ):
        with pytest.raises(ApiError) as e_gate:
            drafts.approve(admin, 10)
        assert e_gate.value.status == 409 and e_gate.value.code == "MANDATORY_GATE_FAILED"

    # 5) Mất lease lúc ghi DB (n == 0) -> 409 LEASE_LOST; và thành công (n == 1) -> promote + detail
    approved_res = {
        "status": "approved", "mode": "unordered", "reference_sql": "SELECT 1",
        "testcases": [{"dataset_ref": "enterprise/base"}], "overridden": ["semantic_audit_flagged"],
    }
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", side_effect=[120, 20]),
        patch.object(drafts, "q1", side_effect=list(prep_q1)),
        patch.object(drafts, "load_engine_data", return_value={}),
        patch.object(drafts.eng, "load_engine_config", return_value={}),
        patch.object(drafts, "verify_catalog"),
        patch.object(drafts.rv, "build_datasets", return_value=[]),
        patch.object(drafts.pr, "build_context", return_value={}),
        patch.object(drafts, "Heartbeat", _FakeHeartbeat),
        patch.object(drafts.rv, "review_draft", return_value=approved_res),
        patch.object(drafts, "_admin_resolve", return_value=approved_res),
        patch.object(drafts, "ex", return_value=0),
    ):
        with pytest.raises(ApiError) as e_lease:
            drafts.approve(admin, 10, custom_sql="SELECT 1")
        assert e_lease.value.status == 409 and e_lease.value.code == "LEASE_LOST"

    q1_with_run = [
        {"status": "needs_human"},
        _sample_draft(reference_sql=None),
        {"model_sql": "SELECT 1", "exec_status": "ok"},
        {"name": "enterprise", "dataset_version": 2},
        {"r": 2},
    ]
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts.sr, "get", side_effect=[120, 20]),
        patch.object(drafts, "q1", side_effect=q1_with_run),
        patch.object(drafts, "load_engine_data", return_value={}),
        patch.object(drafts.eng, "load_engine_config", return_value={}),
        patch.object(drafts, "verify_catalog"),
        patch.object(drafts.rv, "build_datasets", return_value=[]),
        patch.object(drafts.pr, "build_context", return_value={}),
        patch.object(drafts, "Heartbeat", _FakeHeartbeat),
        patch.object(drafts.rv, "review_draft", return_value=approved_res),
        patch.object(drafts, "_admin_resolve", return_value=approved_res),
        patch.object(drafts, "ex", return_value=1),
        patch.object(drafts.pr, "write_review_records"),
        patch.object(drafts.promotion, "promote", return_value=701),
        patch.object(drafts.audit, "log"),
        patch.object(drafts, "detail", return_value={"draft_id": 10, "status": "approved", "promoted_question": {"question_id": 701}}),
    ):
        ok_det = drafts.approve(admin, 10, selected_run_id=3, note="Duyệt tay")
    assert ok_det["promoted_question"]["question_id"] == 701


def test_bulk_approve_ensure_promoted_ready_question_and_admin_resolve():
    admin = {"user_id": 1, "role": "admin"}
    side_effects = [
        None,
        {"draft_id": 902, "status": "approved", "reference_sql": "SELECT 1"},
        {"draft_id": 903, "status": "pending", "reference_sql": None},
        {"draft_id": 904, "status": "needs_human", "reference_sql": None},
        None,
        {"draft_id": 905, "status": "needs_human", "reference_sql": None},
        {"run_id": 44},
        {"draft_id": 906, "status": "rejected", "reference_sql": "SELECT 1"},
    ]
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts, "q1", side_effect=side_effects),
        patch.object(
            drafts,
            "approve",
            side_effect=[
                {"draft_id": 905, "promoted_question": {"question_id": 801}},
                ApiError(409, "MANDATORY_GATE_FAILED", "chặn"),
            ],
        ),
    ):
        bulk = drafts.bulk_approve(admin, [901, 902, 903, 904, 905, 906], note="batch")
    assert bulk["approved_draft_ids"] == [905]
    assert bulk["question_ids"] == [801]
    assert len(bulk["skipped"]) == 5

    # ensure_promoted_ready_question: đã ready + có test_cases, không phải approved, thiếu SQL, lỗi sandbox, 0 dòng, và thành công
    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", side_effect=[{"question_id": 55, "status": "ready"}, {"ok": 1}]):
        assert drafts.ensure_promoted_ready_question(10) == 55

    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", side_effect=[None, {"draft_id": 10, "status": "pending"}]):
        assert drafts.ensure_promoted_ready_question(10) is None

    with patch.object(drafts, "begin", _fake_begin), patch.object(drafts, "q1", side_effect=[None, {"draft_id": 10, "status": "approved", "reference_sql": None}, None]):
        assert drafts.ensure_promoted_ready_question(10) is None

    approved_no_ref = _sample_draft(status="approved", reference_sql=None)
    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts, "q1", side_effect=[None, approved_no_ref, {"model_sql": "SELECT 1"}, {"dataset_version": 2}]),
        patch("app.services.submissions.guard_select", return_value="SELECT 1"),
        patch("app.services.submissions.execute_sandbox_sql", side_effect=RuntimeError("db timeout")),
    ):
        with pytest.raises(ApiError) as e_sbx:
            drafts.ensure_promoted_ready_question(10)
        assert e_sbx.value.status == 400

    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts, "q1", side_effect=[None, _sample_draft(status="approved"), {"dataset_version": 2}]),
        patch("app.services.submissions.guard_select", return_value="SELECT 1"),
        patch("app.services.submissions.execute_sandbox_sql", return_value={"columns": ["id"], "rows": [], "row_count": 0}),
    ):
        with pytest.raises(ApiError) as e_zero:
            drafts.ensure_promoted_ready_question(10)
        assert e_zero.value.status == 400

    with (
        patch.object(drafts, "begin", _fake_begin),
        patch.object(drafts, "q1", side_effect=[None, _sample_draft(status="approved"), {"dataset_version": 2}]),
        patch("app.services.submissions.guard_select", return_value="SELECT id FROM employees"),
        patch("app.services.submissions.execute_sandbox_sql", return_value={"columns": ["id"], "rows": [{"id": 1}], "row_count": 1}),
        patch.object(drafts.promotion, "promote", return_value=999),
    ):
        assert drafts.ensure_promoted_ready_question(10) == 999

    # _admin_resolve: đã approved, ADMIN_OVERRIDABLE (truncated vs ok), và nhánh sandbox trực tiếp
    assert drafts._admin_resolve({"status": "approved"}, []) == {"status": "approved"}

    overridable_reason = next(iter(drafts.pr.ADMIN_OVERRIDABLE))
    ds = SimpleNamespace(ref="enterprise/base", version=1)
    trunc_res = {
        "status": "needs_human", "reasons": [overridable_reason], "mode": "unordered", "reference_sql": "SELECT 1",
        "samples": [{"is_selected": True, "sql": "SELECT 1", "results": {"enterprise/base": {"status": "ok", "truncated": True}}}],
    }
    assert drafts._admin_resolve(trunc_res, [ds])["status"] == "needs_human"

    ok_sample_res = {
        "status": "needs_human", "reasons": [overridable_reason], "mode": "unordered", "reference_sql": "SELECT 1",
        "samples": [{"is_selected": True, "sql": "SELECT 1", "results": {
            "enterprise/base": {"status": "ok", "truncated": False, "columns": ["id"], "rows": [[1]], "row_count": 1}
        }}],
    }
    resolved = drafts._admin_resolve(ok_sample_res, [ds])
    assert resolved["status"] == "approved" and resolved["overridden"] == [overridable_reason]

    fallback_res = {"status": "needs_human", "reasons": ["no_valid_solution"], "samples": []}
    with (
        patch("app.services.submissions.guard_select", return_value="SELECT 1"),
        patch("app.services.submissions.execute_sandbox_sql", side_effect=RuntimeError("syntax")),
    ):
        with pytest.raises(ApiError):
            drafts._admin_resolve(fallback_res, [], draft={"compare_mode": "ordered"}, sql="SELECT 1", custom_sql_used=True)

    with (
        patch("app.services.submissions.guard_select", return_value="SELECT id FROM t"),
        patch("app.services.submissions.execute_sandbox_sql", return_value={"columns": ["id"], "rows": [{"id": 7}], "row_count": 1}),
    ):
        direct_ok = drafts._admin_resolve(fallback_res, [], draft={"compare_mode": "ordered"}, sql="SELECT id FROM t", custom_sql_used=True)
    assert direct_ok["status"] == "approved" and direct_ok["testcases"][0]["row_count"] == 1

    with (
        patch("app.services.submissions.guard_select", return_value="SELECT id FROM t"),
        patch("app.services.submissions.execute_sandbox_sql", return_value={"columns": ["id"], "rows": [], "row_count": 0}),
    ):
        assert drafts._admin_resolve(fallback_res, [], draft={"compare_mode": "ordered"}, sql="SELECT id FROM t", custom_sql_used=True)["status"] == "needs_human"
