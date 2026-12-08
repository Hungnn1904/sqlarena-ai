"""Unit tests cho `backend/app/services/draft_dossier.py` (thanh tiến trình 5 bước, ẩn tên model nội bộ & hồ sơ 5 khối)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import patch

from app.services import draft_dossier


def test_model_name_scrubbing_tag_parsing_error_alerts_and_safe_json():
    assert draft_dossier.clean_model_name("ollama:llama3:8b", "Model A") == "Model A"
    assert draft_dossier.clean_model_name("qwen2.5-coder:7b", "Model B") == "Model B"
    assert draft_dossier.clean_model_name("gpt-5.6-sol", "Model B") == "gpt-5.6-sol"

    assert draft_dossier.parse_solve_prompt_tag("solve_b:s2_k3_r1") == (2, 3, 1)
    assert draft_dossier.parse_solve_prompt_tag("invalid_tag") == (None, None, 0)
    assert draft_dossier.parse_solve_prompt_tag(None) == (None, None, 0)

    assert draft_dossier.scrub_legacy_tokens(None) is None
    assert draft_dossier.format_error_alert(None) is None
    assert draft_dossier.format_error_alert("   ") is None
    assert "401" in draft_dossier.format_error_alert("401 unauthorized")
    assert "403" in draft_dossier.format_error_alert("HTTP 403 quota")
    assert "429" in draft_dossier.format_error_alert("429 rate limit")
    assert "Timeout" in draft_dossier.format_error_alert("Request timed_out")
    assert "ngân sách" in draft_dossier.format_error_alert("daily budget exceeded")
    assert draft_dossier.format_error_alert("reload_restart") is None
    assert draft_dossier.format_error_alert("unexpected gateway glitch").startswith("Cảnh báo thực thi:")

    assert draft_dossier._safe_json({"phase": "repair"}) == {"phase": "repair"}
    assert draft_dossier._safe_json("{bad json") == {}
    assert draft_dossier._safe_json("[1, 2]") == {}
    assert draft_dossier._safe_json(None) == {}


def test_derive_pedagogical_traps_covers_existing_contextual_and_fallback_traps():
    assert draft_dossier.derive_pedagogical_traps({"traps": [" Bẫy có sẵn ", ""]}) == ["Bẫy có sẵn"]

    cand = {
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["manager_id"]},
        "logic_signature": {"filter_pattern": "status='active'", "aggregation_pattern": "COUNT(*)"},
        "skills": ["S2", "S3"],
        "question": "Thống kê nhân viên theo phòng ban, sắp xếp giảm dần.",
    }
    schema = {"tables": [{"table": "employees", "columns": [{"name": "manager_id", "nullable": True}]}]}
    traps = draft_dossier.derive_pedagogical_traps(cand, schema)
    assert len(traps) == 4
    assert any("NULL" in t for t in traps)
    assert any("1-N" in t for t in traps)

    # Không khớp quy tắc chuyên biệt nhưng có tables_used -> sinh câu đối chiếu cột mặc định
    fallback = draft_dossier.derive_pedagogical_traps({"tables_used": ["projects"], "question": "Liệt kê dự án."})
    assert len(fallback) == 1 and "projects" in fallback[0]


def test_attach_live_progress_covers_all_step_branches_and_job_errors():
    assert draft_dossier.attach_live_progress(object(), []) == []

    now_naive = (datetime.now(timezone.utc) - timedelta(seconds=4)).replace(tzinfo=None)
    items = [
        {"draft_id": 1, "status": "approved", "job_id": 100},
        {"draft_id": 2, "status": "reviewing", "job_id": 100},
        {"draft_id": 3, "status": "reviewing", "job_id": 100},
        {"draft_id": 4, "status": "reviewing", "job_id": 100},
        {"draft_id": 5, "status": "reviewing", "job_id": 100},
        {"draft_id": 6, "status": "reviewing", "job_id": 100},
        {"draft_id": 7, "status": "pending", "job_id": 101},
    ]
    ledger_rows = [
        # draft 2: running audit -> step 5 + elapsed từ started_at
        {"call_id": 10, "draft_id": 2, "stage": "audit", "attempt_no": 1, "model": "gpt-5.6-sol",
         "prompt_name": "audit", "status": "running", "started_at": now_naive, "finished_at": None,
         "latency_ms": None, "error_code": None, "created_at": now_naive},
        # draft 3: completed audit -> step 5 + elapsed từ latency_ms
        {"call_id": 11, "draft_id": 3, "stage": "checklist_b", "attempt_no": 1, "model": "ollama:qwen",
         "prompt_name": "chk", "status": "succeeded", "started_at": now_naive, "finished_at": now_naive,
         "latency_ms": 1500, "error_code": None, "created_at": now_naive},
        # draft 4: running solve_b -> step 3
        {"call_id": 12, "draft_id": 4, "stage": "solve_b", "attempt_no": 1, "model": "gpt-5.6-sol",
         "prompt_name": "solve_b:s2_k3_r1", "status": "running", "started_at": now_naive, "finished_at": None,
         "latency_ms": None, "error_code": None, "created_at": now_naive},
        # draft 5: finished solve_b (no audit) -> step 4
        {"call_id": 13, "draft_id": 5, "stage": "solve_b", "attempt_no": 1, "model": "gpt-5.6-sol",
         "prompt_name": "solve_b:s1_k3_r0", "status": "succeeded", "started_at": now_naive, "finished_at": now_naive,
         "latency_ms": 800, "error_code": None, "created_at": now_naive},
        # draft 6: reviewing chưa có call -> step 3
        # draft 7: pending chưa có call + job 101 failed -> step 2 + error_alert từ job
    ]
    job_rows = [
        {"job_id": 100, "status": "running", "error_message": None, "requested_count": 6, "created_count": 6, "failed_count": 0},
        {"job_id": 101, "status": "failed", "error_message": "429 rate limit", "requested_count": 1, "created_count": 0, "failed_count": 1},
    ]
    with patch.object(draft_dossier, "q", side_effect=[ledger_rows, job_rows]):
        out = draft_dossier.attach_live_progress(object(), items)

    steps = {it["draft_id"]: it["live_progress"]["step"] for it in out}
    assert steps == {1: 5, 2: 5, 3: 5, 4: 3, 5: 4, 6: 3, 7: 2}
    assert out[2]["live_progress"]["elapsed_seconds"] == 1.5
    assert out[2]["live_progress"]["active_model"] == "Auditor"
    assert out[5]["live_progress"]["active_model"] == "Model duyệt đề"
    assert out[6]["live_progress"]["active_model"] == "Model sinh đề"
    assert draft_dossier.STEP_LABELS[1].startswith("Model sinh đề")
    assert draft_dossier.STEP_LABELS[3].startswith("Model duyệt đề")
    assert "429" in out[6]["live_progress"]["error_alert"]


def test_build_acceptance_dossier_covers_consensus_latencies_reasons_and_status_variants():
    runs = [
        {"run_id": 1, "review_round": 1, "sample_index": 0, "model_sql": "SELECT 1", "exec_status": "ok", "row_count": 2, "result_hash": "h_same", "is_selected": True},
        {"run_id": 2, "review_round": 1, "sample_index": 1, "model_sql": "SELECT 1", "exec_status": "ok", "row_count": 2, "result_hash": "h_same", "is_selected": False},
        {"run_id": 3, "review_round": 1, "sample_index": 2, "model_sql": "SELECT 2", "exec_status": "ok", "row_count": 1, "result_hash": "h_diff", "is_selected": False},
    ]
    logs = [
        {"stage": "decision", "passed": False, "reasons": ["old_round_reason"]},
        {"stage": "decision", "passed": False, "reasons": ["consensus_disagreement"]},
        {"stage": "repair", "passed": False, "raw_output": json.dumps({
            "phase": "repair", "attempted": 1,
            "history": [{"round": 1, "prior_reasons": ["empty_result"], "outcome": "needs_human"}],
        })},
    ]
    solve_lats = [
        {"attempt_no": 1, "prompt_name": "solve_b:s1_k3_r0", "latency_ms": 420},
        {"attempt_no": 1, "prompt_name": "legacy_prompt", "latency_ms": 510},
    ]
    with patch.object(draft_dossier, "q", return_value=solve_lats):
        dossier = draft_dossier.build_acceptance_dossier(
            object(),
            {
                "draft_id": 10, "status": "needs_human", "question": "Sắp xếp giảm dần",
                "status_reason": "consensus_disagreement, custom_flag", "tables_used": ["employees"],
            },
            {},
            {"duplicate": {"similarity": 0.80, "suspected_duplicate": True}},
            runs,
            logs,
        )
    assert dossier["consensus"]["matching_count"] == 2
    assert dossier["consensus"]["consensus_pct"] == 66.7
    assert dossier["consensus"]["samples"][0]["latency_ms"] == 420
    assert dossier["consensus"]["samples"][1]["latency_ms"] == 510
    assert any(r["code"] == "custom_flag" for r in dossier["verdict"]["reasons"])
    assert dossier["originality"]["suspected_duplicate"] is True
    assert dossier["repair_and_traps"]["repair_history"]["attempted"] == 1

    # Kiểm tra các biến thể status_reason / approved không có runs / pending / needs_human mặc định
    with patch.object(draft_dossier, "q", return_value=[]):
        d_approved = draft_dossier.build_acceptance_dossier(
            object(),
            {"draft_id": 11, "status": "approved", "reference_sql": "SELECT 1", "traps": ["Bẫy A"]},
            {}, None, [], [],
        )
        d_custom_txt = draft_dossier.build_acceptance_dossier(
            object(),
            {"draft_id": 12, "status": "needs_human", "status_reason": "Admin yêu cầu rà lại đề"},
            {}, None, [], [],
        )
        d_pending = draft_dossier.build_acceptance_dossier(
            object(), {"draft_id": 13, "status": "pending"}, {}, None, [], []
        )
        d_human_blank = draft_dossier.build_acceptance_dossier(
            object(), {"draft_id": 14, "status": "needs_human"}, {}, None, [], []
        )

    assert d_approved["verdict"]["decision_passed"] is True
    assert d_approved["consensus"]["consensus_pct"] == 100.0
    assert d_custom_txt["verdict"]["reason_summary"] == "Admin yêu cầu rà lại đề"
    assert "hàng đợi" in d_pending["verdict"]["reason_summary"]
    assert "Quản trị viên" in d_human_blank["verdict"]["reason_summary"]
