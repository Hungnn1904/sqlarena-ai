"""Unit tests cho `backend/app/pipeline/generation.py` (Union-Find chuẩn hóa ứng viên & GenerationRunner)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from app.pipeline import engine as eng
from app.pipeline import generation as gen
from app.pipeline.leases import LeaseLost


@contextmanager
def _fake_begin():
    yield "CONN"


class _DummyHeartbeat:
    def __init__(self, *_a, **_kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def check(self):
        return None


_CHAIN_SCHEMA = {
    "tables": [
        {"table": "customers", "columns": [{"name": "customer_id"}, {"name": "full_name"}]},
        {"table": "orders", "columns": [{"name": "order_id"}, {"name": "customer_id"}, {"name": "employee_id"}]},
        {"table": "employees", "columns": [{"name": "employee_id"}, {"name": "full_name"}]},
    ],
    "fk_relations": [
        {"table_name": "orders", "columns": ["customer_id"], "referenced_table": "customers", "referenced_columns": ["customer_id"]},
        {"table_name": "orders", "columns": ["employee_id"], "referenced_table": "employees", "referenced_columns": ["employee_id"]},
    ],
}


def test_normalize_candidate_handles_invalid_inputs_path_compression_and_unmatched_joins():
    assert gen.normalize_candidate_for_validation(None, _CHAIN_SCHEMA) is None
    missing = {"title": "  ", "question": "Liệt kê", "tables_used": ["orders"]}
    assert gen.normalize_candidate_for_validation(missing, _CHAIN_SCHEMA) == missing
    assert gen._is_infra_error("Ollama timeout") is True
    assert gen._is_infra_error("Schema mismatch") is False

    existing_join = {"table_name": "orders", "columns": ["customer_id"], "referenced_table": "customers", "referenced_columns": ["customer_id"]}
    bogus_join = {"table_name": "orders", "columns": ["unknown"], "referenced_table": "customers", "referenced_columns": ["unknown"]}
    raw = {
        "title": "Đơn hàng nhân sự",
        "question": "Liệt kê đơn hàng cùng khách hàng và nhân viên.",
        "tables_used": ["customers", "orders", "employees"],
        "table_roles": {"orders": "Bảng đơn"},
        "join_relations": [existing_join, existing_join, bogus_join],
        "required_columns": {"orders": ["order_id"], "customers": "bad-non-list"},
    }
    norm = gen.normalize_candidate_for_validation(raw, _CHAIN_SCHEMA)
    assert norm["table_roles"]["orders"] == "Bảng đơn"
    assert "customers" in norm["table_roles"] and "employees" in norm["table_roles"]
    assert "customer_id" in norm["required_columns"]["customers"]
    assert "employee_id" in norm["required_columns"]["employees"]


def _base_data() -> dict:
    return {
        "world": {"_pk": 1, "world_id": "enterprise_v1"},
        "skills": [{"skill_id": "S2", "_pk": 2}],
        "skill_code": {2: "S2"},
        "skill_pk": {"S2": 2},
        "sources": [{"primary_business_domain": "Sales"}],
        "schema": {"orders": {"order_id": "integer"}},
    }


def _make_job(requested: int = 2, topic: str | None = "Sales") -> dict:
    return {
        "job_id": 10,
        "world_id": 1,
        "difficulty": 2,
        "skill_ids": [2],
        "topic": topic,
        "requested_count": requested,
        "created_count": 0,
        "failed_count": 0,
        "lease_version": 3,
    }


def test_run_job_handles_config_error_infeasible_skills_budget_and_infra_streak():
    cfg = {"MODEL_NAME": "llama3", "MAX_RETRIES": 1, "DUPLICATE_HIGH": 0.9, "DUPLICATE_REVIEW": 0.75}
    runner = gen.GenerationRunner(cfg, "w-1")

    # 1) verify_catalog ném ValueError -> failed
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen.sr, "get", return_value=30),
        patch.object(gen, "q1", side_effect=[{"name": "enterprise_v1"}, {"n": 0}]),
        patch.object(gen, "load_engine_data", return_value=_base_data()),
        patch.object(gen, "verify_catalog", side_effect=ValueError("schema drift")),
        patch.object(gen, "ex", return_value=1),
    ):
        assert runner.run_job(_make_job()) == "failed"

    # 2) Không có kỹ năng hợp lệ theo Rules -> failed
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen.sr, "get", return_value=30),
        patch.object(gen, "q1", side_effect=[{"name": "enterprise_v1"}, {"n": 0}]),
        patch.object(gen, "load_engine_data", return_value=_base_data()),
        patch.object(gen, "verify_catalog"),
        patch.object(gen.arena, "read_rules", return_value={}),
        patch.object(gen.arena, "feasible_pairs", return_value={"S2": {"hard"}}),
        patch.object(gen, "ex", return_value=1),
    ):
        assert runner.run_job(_make_job()) == "failed"

    # 3) BudgetExceeded trong _generate_slot -> failed
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen.sr, "get", return_value=30),
        patch.object(gen, "q1", side_effect=[{"name": "enterprise_v1"}, {"n": 0}]),
        patch.object(gen, "load_engine_data", return_value=_base_data()),
        patch.object(gen, "verify_catalog"),
        patch.object(gen.arena, "read_rules", return_value={}),
        patch.object(gen.arena, "feasible_pairs", return_value={"S2": {"medium"}}),
        patch.object(gen, "Heartbeat", _DummyHeartbeat),
        patch.object(runner, "_generate_slot", side_effect=eng.BudgetExceeded("cap")),
        patch.object(gen, "ex", return_value=1),
    ):
        assert runner.run_job(_make_job(topic="Custom topic")) == "failed"

    # 4) 2 lỗi infra liên tiếp -> ngắt mạch sớm (failed)
    infra_fail = {"ok": False, "infra": True, "error": "Ollama unreachable"}
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen.sr, "get", return_value=30),
        patch.object(gen, "q1", side_effect=[{"name": "enterprise_v1"}, {"n": 0}]),
        patch.object(gen, "load_engine_data", return_value=_base_data()),
        patch.object(gen, "verify_catalog"),
        patch.object(gen.arena, "read_rules", return_value={}),
        patch.object(gen.arena, "feasible_pairs", return_value={"S2": {"medium"}}),
        patch.object(gen, "Heartbeat", _DummyHeartbeat),
        patch.object(runner, "_generate_slot", side_effect=[infra_fail, infra_fail]),
        patch.object(gen, "ex", return_value=1),
    ):
        assert runner.run_job(_make_job(requested=3)) == "failed"


def test_run_job_happy_path_generate_slot_retries_and_fencing_errors():
    cfg = {"MODEL_NAME": "llama3", "MAX_RETRIES": 1, "DUPLICATE_HIGH": 0.9, "DUPLICATE_REVIEW": 0.75}
    runner = gen.GenerationRunner(cfg, "w-1")

    cand = {
        "title": "Đơn hàng theo khách",
        "question": "Liệt kê đơn hàng.",
        "difficulty": "medium",
        "primary_skill_group": "S2",
        "skills": ["S2"],
        "tables_used": ["orders"],
        "required_columns": {"orders": ["order_id"]},
        "business_goal": "doanh số",
    }
    ctx = {"world_schema": {"tables": [], "context_group": "g1"}, "rules_source": "rules.json", "blueprint": {"skill_contract": {}}}
    ok_outcome = {"ok": True, "candidate": cand, "report": {"passed_basic": True}, "context": ctx, "refs": [1], "retry": 1}
    soft_fail = {"ok": False, "infra": False, "error": "missing column"}

    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen.sr, "get", return_value=30),
        patch.object(gen, "q1", side_effect=[{"name": "enterprise_v1"}, {"n": 2}]),
        patch.object(gen, "load_engine_data", return_value=_base_data()),
        patch.object(gen, "verify_catalog"),
        patch.object(gen.arena, "read_rules", return_value={}),
        patch.object(gen.arena, "feasible_pairs", return_value={"S2": {"medium"}}),
        patch.object(gen, "Heartbeat", _DummyHeartbeat),
        patch.object(runner, "_generate_slot", side_effect=[soft_fail, ok_outcome]),
        patch.object(gen.arena, "render_schema_text", return_value="orders(order_id)"),
        patch.object(gen, "ex", return_value=1),
    ):
        job = _make_job(requested=2)
        assert runner.run_job(job) == "done"
        assert job["created_count"] == 1 and job["failed_count"] == 1

    # Kiểm thử trực tiếp _generate_slot: lần 1 trượt validator -> lần 2 đạt
    req = {"difficulty": "medium", "skill": "S2"}
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen, "q", return_value=[]),
        patch.object(gen.arena, "build_context", return_value=(ctx, ["orders"], [1])),
        patch.object(gen.arena, "corpus_from", return_value=[]),
        patch.object(gen.arena, "build_prompt", return_value="PROMPT"),
        patch.object(gen.arena, "generate", return_value="{}"),
        patch.object(gen.arena, "normalize_candidate", return_value=(cand, [])),
        patch.object(gen.arena, "build_feedback", return_value=["fix"]),
        patch.object(gen.vd, "validate_question", side_effect=[{"passed_basic": False, "errors": ["e1"]}, {"passed_basic": True, "errors": []}]),
    ):
        slot_ok = runner._generate_slot(_make_job(), _base_data(), {}, req, 0)
        assert slot_ok["ok"] is True and slot_ok["retry"] == 1

    # _generate_slot gặp lỗi Ollama ValueError -> dừng ngay không thử lại; BudgetExceeded -> ném tiếp
    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen, "q", return_value=[]),
        patch.object(gen.arena, "build_context", return_value=(ctx, ["orders"], [1])),
        patch.object(gen.arena, "corpus_from", return_value=[]),
        patch.object(gen.arena, "build_prompt", return_value="PROMPT"),
        patch.object(gen.arena, "generate", side_effect=ValueError("Ollama HTTP 502")),
        patch.object(gen.arena, "build_feedback", return_value=["err"]),
    ):
        slot_err = runner._generate_slot(_make_job(), _base_data(), {}, req, 0)
        assert slot_err["ok"] is False and slot_err["infra"] is True

    with (
        patch.object(gen, "begin", _fake_begin),
        patch.object(gen, "q", return_value=[]),
        patch.object(gen.arena, "build_context", return_value=(ctx, ["orders"], [1])),
        patch.object(gen.arena, "corpus_from", return_value=[]),
        patch.object(gen.arena, "build_prompt", return_value="PROMPT"),
        patch.object(gen.arena, "generate", side_effect=eng.BudgetExceeded("cap")),
    ):
        with pytest.raises(eng.BudgetExceeded):
            runner._generate_slot(_make_job(), _base_data(), {}, req, 0)

    # Fencing LeaseLost ở cả 3 thao tác ghi (_bump, _insert_draft, _finish)
    with patch.object(gen, "begin", _fake_begin), patch.object(gen, "ex", return_value=0):
        with pytest.raises(LeaseLost):
            runner._bump(_make_job(), "failed_count")
        with pytest.raises(LeaseLost):
            runner._insert_draft(_make_job(), _base_data(), ok_outcome)
        with pytest.raises(LeaseLost):
            runner._finish(_make_job(), "done", None)
