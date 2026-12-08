"""Unit tests cho `backend/app/routers/admin.py` (job, draft, ngân hàng đề, nhóm đề, tuần, cấu hình & LLM usage)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_handlers
from app.routers import admin as admin_router
from app.security import require_admin

ADMIN = {"user_id": 1, "role": "admin", "status": "active"}


@contextmanager
def _fake_begin():
    yield "CONN"


def _make_client() -> TestClient:
    app = FastAPI()
    install_handlers(app)
    app.include_router(admin_router.router)
    app.dependency_overrides[require_admin] = lambda: dict(ADMIN)
    return TestClient(app)


def test_generation_job_routes_cover_skill_quantities_and_idempotency():
    client = _make_client()

    with (
        patch.object(admin_router, "begin", _fake_begin),
        patch.object(admin_router.jobs, "create", side_effect=[({"job_id": 1}, True), ({"job_id": 2}, False)]),
        patch.object(admin_router.jobs, "public", side_effect=lambda j: {"id": j["job_id"]}),
    ):
        r = client.post(
            "/admin/generation-jobs",
            headers={"Idempotency-Key": "idem-batch"},
            json={"difficulty": 2, "skill_quantities": [{"skill_id": 1, "quantity": 2}, {"skill_id": 3, "quantity": 1}]},
        )
        assert r.status_code == 202
        assert len(r.json()["created_jobs"]) == 2

    with (
        patch.object(admin_router, "begin", _fake_begin),
        patch.object(admin_router.jobs, "create", return_value=({"job_id": 9}, False)),
        patch.object(admin_router.jobs, "public", side_effect=lambda j: {"id": j["job_id"]}),
    ):
        r_dup = client.post(
            "/admin/generation-jobs",
            headers={"Idempotency-Key": "idem-single"},
            json={"difficulty": 1, "skill_quantities": [{"skill_id": 2, "quantity": 1}]},
        )
        assert r_dup.status_code == 200

        r_std_dup = client.post("/admin/generation-jobs", json={"difficulty": 1, "quantity": 2})
        assert r_std_dup.status_code == 200

    with (
        patch.object(admin_router, "begin", _fake_begin),
        patch.object(admin_router.jobs, "create", return_value=({"job_id": 10}, True)),
        patch.object(admin_router.jobs, "public", return_value={"id": 10}),
    ):
        assert client.post("/admin/generation-jobs", json={"difficulty": 3, "quantity": 1}).status_code == 202

    with patch.object(admin_router.jobs, "run_worker_until_idle", return_value={"runs": 1}):
        assert client.post("/admin/generation-jobs/run-worker").json() == {"status": "ok", "stats": {"runs": 1}}

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.jobs, "list_jobs", return_value={"items": []}):
        assert client.get("/admin/generation-jobs?status=queued").status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.jobs, "detail", return_value={"job_id": 5}):
        assert client.get("/admin/generation-jobs/5").json() == {"job_id": 5}


def test_draft_review_and_question_bank_routes():
    client = _make_client()

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "list_drafts", return_value={"items": [], "status_counts": {"all": 0}}) as m_ld:
        assert client.get("/admin/drafts?status=needs_human&difficulty=2&page_size=2000").status_code == 200
        m_ld.assert_called_once_with("CONN", "needs_human", None, 2, 1, 2000)

    with patch.object(admin_router.drafts, "bulk_approve", return_value={"approved": [1, 2]}):
        assert client.post("/admin/drafts/bulk-approve", json={"draft_ids": [1, 2], "note": "ok"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "detail", return_value={"draft_id": 3}):
        assert client.get("/admin/drafts/3").json() == {"draft_id": 3}

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "edit", return_value={"status": "pending"}):
        assert client.patch("/admin/drafts/3", json={"title": "Tiêu đề mới", "note": "sửa"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "requeue", return_value={"status": "pending"}):
        assert client.post("/admin/drafts/3/requeue", json={"note": "chạy lại"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "return_needs_human", return_value={"status": "needs_human"}):
        assert client.post("/admin/drafts/3/return-needs-human").status_code == 200

    with patch.object(admin_router.drafts, "approve", return_value={"question_id": 50}):
        assert client.post("/admin/drafts/3/approve", json={"selected_run_id": 1, "note": "duyệt"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.drafts, "reject", return_value={"status": "rejected"}):
        assert client.post("/admin/drafts/3/reject", json={"reason": "Sai kết quả"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "admin_list", return_value={"items": []}):
        assert client.get("/admin/questions?status=ready&unassigned_only=true&has_reports=false").status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.feedback, "list_admin_feedback", return_value={"items": []}):
        assert client.get("/admin/questions/feedback?status=open&question_id=10").status_code == 200

    with patch.object(admin_router.feedback, "resolve_report", return_value={"status": "resolved"}):
        assert client.post("/admin/reports/7/resolve", json={"action": "dismiss", "admin_note": "ok"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "create_manual", return_value={"question_id": 88}):
        r_m = client.post(
            "/admin/questions/manual",
            json={
                "title": "Đề thủ công",
                "question": "Liệt kê toàn bộ khách hàng đang hoạt động.",
                "reference_sql": "SELECT customer_id FROM customers",
                "difficulty": 1,
                "skill_ids": [1],
            },
        )
        assert r_m.status_code == 201

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "admin_detail", return_value={"question_id": 88}):
        assert client.get("/admin/questions/88").status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "retire", return_value={"status": "retired"}):
        assert client.post("/admin/questions/88/retire", json={"reason": "Đề lỗi"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "restore", return_value={"status": "ready"}):
        assert client.post("/admin/questions/88/restore", json={"note": "Khôi phục"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.questions, "set_source", return_value={"is_source": True}):
        assert client.patch("/admin/questions/88/source", json={"is_source": True}).status_code == 200


def test_question_group_and_weekly_set_routes():
    client = _make_client()

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "list_groups", return_value={"items": []}):
        assert client.get("/admin/question-groups").status_code == 200
    with patch.object(admin_router.groups, "create", return_value={"group_id": 4}):
        assert client.post("/admin/question-groups", json={"name": "Nhóm A", "question_ids": [1]}).status_code == 201
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "get", return_value={"group_id": 4}):
        assert client.get("/admin/question-groups/4").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "update", return_value={"group_id": 4}):
        assert client.patch("/admin/question-groups/4", json={"name": "Nhóm B"}).status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "replace_items", return_value={"items": [2]}):
        assert client.put("/admin/question-groups/4/items", json={"question_ids": [2]}).status_code == 200
    with patch.object(admin_router.groups, "add_items", return_value={"added": 1}):
        assert client.post("/admin/question-groups/4/add-items", json={"question_ids": [3], "draft_ids": [9]}).status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "delete", return_value={"deleted": True}):
        assert client.delete("/admin/question-groups/4").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.groups, "publish", return_value={"set_id": 6}):
        assert client.post("/admin/question-groups/4/publish", json={"mode": "append_active"}).status_code == 200

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "list_sets", return_value={"items": []}):
        assert client.get("/admin/weekly-sets?status=published").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "create", return_value={"set_id": 6}):
        assert client.post("/admin/weekly-sets", json={"week_start": "2026-12-01", "title": "Tuần 1"}).status_code == 201
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "get", return_value={"set_id": 6}):
        assert client.get("/admin/weekly-sets/6").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "replace_items", return_value={"ok": True}):
        assert client.put("/admin/weekly-sets/6/items", json={"question_ids": [1, 2]}).status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "remove_item", return_value={"ok": True}):
        assert client.delete("/admin/weekly-sets/6/items/2").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "publish", return_value={"status": "published"}):
        assert client.post("/admin/weekly-sets/6/publish").status_code == 200
    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.weekly, "close", return_value={"status": "closed"}):
        assert client.post("/admin/weekly-sets/6/close").status_code == 200


def test_catalog_settings_gateway_and_llm_usage_routes():
    client = _make_client()

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router, "q", return_value=[{"code": "S1"}]):
        assert client.get("/admin/skills").json() == {"items": [{"code": "S1"}]}

    with patch.object(admin_router, "begin", _fake_begin), patch.object(admin_router.sr, "list_all", return_value=[{"key": "llm.max_concurrent"}]):
        assert client.get("/admin/settings").status_code == 200

    with (
        patch.object(admin_router, "begin", _fake_begin),
        patch.object(admin_router.sr, "get", return_value=2),
        patch.object(admin_router, "ex", return_value=1),
        patch.object(admin_router.audit, "log") as m_audit,
    ):
        r_put = client.put("/admin/settings/llm.max_concurrent", json={"value": 4})
        assert r_put.status_code == 200 and r_put.json()["value"] == 4
        m_audit.assert_called_once()

    with patch.object(admin_router.eng, "get_gateway_status", return_value={"valid": True}):
        assert client.get("/admin/gateway-status").json() == {"valid": True}

    gw_info = {"masked_key": "sk-***", "base_url": "https://apithat.dev/v1", "preferred_model": "gpt-5.6-sol"}
    with (
        patch.object(admin_router, "begin", _fake_begin),
        patch.object(admin_router.eng, "set_runtime_gateway_key", return_value=gw_info),
        patch.object(admin_router.audit, "log"),
    ):
        assert client.post("/admin/gateway-key", json={"api_key": "sk-valid-key-123456"}).status_code == 200

    with patch.object(admin_router.eng, "set_runtime_gateway_key", side_effect=ValueError("Key không hợp lệ")):
        r_bad = client.post("/admin/gateway-key", json={"api_key": "sk-invalid-key-1234"})
        assert r_bad.status_code == 400 and r_bad.json()["code"] == "VALIDATION_ERROR"

    raw_calls = [
        {"call_id": 1, "stage": "model_a", "model": None, "prompt_name": "gen", "error_code": None},
        {"call_id": 2, "stage": "checklist_b", "model": "gpt-5.6-sol", "prompt_name": "solve_s1_of_3_r0", "error_code": "HTTP_429"},
        {"call_id": 3, "stage": "solve_b", "model": None, "prompt_name": "solve_s2_of_3_r1", "error_code": None},
    ]
    for gw_valid in (True, False):
        with (
            patch.object(admin_router, "begin", _fake_begin),
            patch.object(admin_router.eng, "get_gateway_status", return_value={"valid": gw_valid, "preferred_model": "gpt-5.6-sol"}),
            patch.object(admin_router.sr, "get", return_value=200),
            patch.object(admin_router, "q", side_effect=[[{"stage": "model_a", "status": "ok", "n": 1}], raw_calls, [{"draft_id": 9}]]),
            patch.object(admin_router.ledger, "used_today", return_value=3),
        ):
            r_u = client.get("/admin/llm-usage")
            assert r_u.status_code == 200
            assert len(r_u.json()["recent_calls"]) == 3
