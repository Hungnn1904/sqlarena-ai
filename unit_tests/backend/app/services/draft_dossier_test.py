"""Unit tests cho `backend/app/services/draft_dossier.py` (thanh tiến trình 5 bước, ẩn tên model nội bộ & hồ sơ 5 khối)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import patch

from app.services import draft_dossier


def test_model_name_scrubbing_tag_parsing_and_error_alerts():
    assert draft_dossier.clean_model_name("ollama:llama3:8b", "Model A") == "Model A"
    assert draft_dossier.clean_model_name("qwen2.5-coder:7b", "Model B") == "Model B"
    assert draft_dossier.clean_model_name("gpt-5.6-sol", "Model B") == "gpt-5.6-sol"

    assert draft_dossier.parse_solve_prompt_tag("solve_b:s2_k3_r1") == (2, 3, 1)
    assert draft_dossier.parse_solve_prompt_tag("invalid_tag") == (None, None, 0)
    assert draft_dossier.parse_solve_prompt_tag(None) == (None, None, 0)

    assert "401" in draft_dossier.format_error_alert("401 unauthorized")
    assert "403" in draft_dossier.format_error_alert("HTTP 403 quota")
    assert "429" in draft_dossier.format_error_alert("429 rate limit")
    assert "Timeout" in draft_dossier.format_error_alert("Request timed_out")
    assert draft_dossier.format_error_alert("reload_restart") is None


def test_derive_pedagogical_traps_generates_context_specific_warnings():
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


def test_attach_live_progress_and_build_acceptance_dossier_compute_exact_metrics():
    now_naive = (datetime.now(timezone.utc) - timedelta(seconds=4)).replace(tzinfo=None)
    ledger_rows = [
        {"call_id": 1, "draft_id": 10, "stage": "solve_b", "attempt_no": 1, "model": "gpt-5.6-sol",
         "prompt_name": "solve_b:s2_k3_r1", "status": "running", "started_at": now_naive, "finished_at": None,
         "latency_ms": None, "error_code": None, "created_at": now_naive}
    ]
    with patch.object(draft_dossier, "q", side_effect=[ledger_rows, []]):
        prog = draft_dossier.attach_live_progress(object(), [{"draft_id": 10, "status": "reviewing", "job_id": None}])
    lp = prog[0]["live_progress"]
    assert (lp["step"], lp["active_sample"], lp["samples_total"], lp["repair_round"]) == (3, 2, 3, 1)

    runs = [
        {"run_id": 1, "review_round": 1, "sample_index": 0, "model_sql": "SELECT 1", "exec_status": "ok", "row_count": 2, "result_hash": "h_same", "is_selected": True},
        {"run_id": 2, "review_round": 1, "sample_index": 1, "model_sql": "SELECT 1", "exec_status": "ok", "row_count": 2, "result_hash": "h_same", "is_selected": False},
        {"run_id": 3, "review_round": 1, "sample_index": 2, "model_sql": "SELECT 2", "exec_status": "ok", "row_count": 1, "result_hash": "h_diff", "is_selected": False},
    ]
    logs = [
        {"stage": "decision", "passed": False, "reasons": ["consensus_disagreement"]},
        {"stage": "repair", "passed": False, "raw_output": json.dumps({"phase": "repair", "attempted": 1, "history": [{"round": 1, "prior_reasons": ["empty_result"], "outcome": "needs_human"}]})},
    ]
    with patch.object(draft_dossier, "q", return_value=[]):
        dossier = draft_dossier.build_acceptance_dossier(
            object(),
            {"draft_id": 10, "status": "needs_human", "question": "Sắp xếp giảm dần", "status_reason": "consensus_disagreement", "tables_used": ["employees"]},
            {},
            {"duplicate": {"similarity": 0.80, "suspected_duplicate": True}},
            runs,
            logs,
        )
    assert dossier["consensus"]["matching_count"] == 2
    assert dossier["consensus"]["consensus_pct"] == 66.7
    assert dossier["originality"]["suspected_duplicate"] is True
    assert dossier["repair_and_traps"]["repair_history"]["attempted"] == 1
