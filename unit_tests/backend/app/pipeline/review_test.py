"""Unit tests cho `backend/app/pipeline/review.py` (chuyển đổi dòng engine, log kiểm định, commit & ReviewRunner)."""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline import engine as eng
from app.pipeline import review as pr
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


def _sample_draft() -> dict:
    return {
        "draft_id": 12,
        "job_id": 4,
        "world_id": 1,
        "question": "Liệt kê nhân viên",
        "difficulty": 2,
        "skill_ids": [1, 3, 999],
        "blueprint": {"source_question_ids": [5]},
        "schema_context": {"tables": []},
        "validation_report": {},
        "schema_text": "employees(...)",
        "locked_by": "w-1",
        "review_lease_version": 4,
    }


def test_engine_row_build_context_and_log_rows_all_stages():
    draft = _sample_draft()
    data = {
        "skill_code": {1: "S1", 3: "S3"},
        "sources": [{"question_id": "SQ1", "reference_sql": "SELECT 1", "question_text": "Q1"}],
    }
    row = pr.engine_row(draft, data)
    assert row["difficulty"] == "medium" and row["skills"] == ["S1", "S3"] and row["parent_ids"] == [5]

    with (
        patch.object(pr.rv, "draft_context", return_value={"parent_ids": [5]}),
        patch.object(pr.rv, "pick_examples", return_value=[{"q": "ex"}]) as m_pick,
    ):
        ctx_fs = pr.build_context(draft, data, fewshot=2)
        assert ctx_fs["examples"] == [{"q": "ex"}]
        m_pick.assert_called_once()
        ctx_zero = pr.build_context(draft, data, fewshot=0)
        assert ctx_zero["examples"] == []

    result = {
        "status": "approved",
        "mode": "ordered",
        "reasons": [],
        "notes": ["ok"],
        "testcases": [{"dataset_ref": "enterprise/base", "row_count": 3, "result_hash": "abc"}],
        "stages": {
            "pre": {"passed": True, "reasons": []},
            "solve": {"passed": False, "k": 3, "valid": 2},
            "post": {"passed": True, "reasons": [], "features": ["JOIN"]},
            "semantic_audit": {"passed": True, "verdict": "pass", "issues": [], "checks": []},
            "repair": {"attempted": 1, "approved_after_repair": True},
        },
    }
    ds = [SimpleNamespace(ref="enterprise/base", version="1")]
    sample_rows = [{"sample_index": 0, "sql": "SELECT 1", "exec_status": "ok"}]
    logs = pr.log_rows({"REVIEW_MODELS": ["gpt-5.6-sol"]}, result, ds, sample_rows)
    assert [lg[0] for lg in logs] == ["code_check", "solve", "code_check", "semantic_audit", "code_check", "test_case", "decision"]
    assert logs[1][2] == 66.67


def test_write_review_records_and_commit_result_fencing():
    draft = _sample_draft()
    cfg = {"REVIEW_MODELS": ["gpt-5.6-sol"]}
    ds = [SimpleNamespace(ref="enterprise/base", version="1")]
    fake_samples = [
        {
            "sample_index": 0,
            "sql": "SELECT 1",
            "is_selected": True,
            "matched": ["enterprise/base"],
            "mismatch": None,
            "exec_status": "ok",
            "row_count": 1,
            "hash": "h1",
            "error": None,
            "model": "gpt-5.6-sol",
        },
        {
            "sample_index": 1,
            "sql": "SELECT 2",
            "is_selected": False,
            "matched": [],
            "mismatch": {"diff": "row_mismatch"},
            "exec_status": "ok",
            "row_count": 1,
            "hash": "h2",
            "error": None,
            "model": "gpt-5.6-sol",
        },
    ]
    res_nh = {
        "status": "needs_human",
        "reasons": ["low_consensus"],
        "mode": "unordered",
        "notes": [],
        "testcases": [],
        "stages": {"pre": {"passed": True, "reasons": []}, "repair": {"attempted": 1, "approved_after_repair": False}},
    }
    ex_calls: list[str] = []
    with (
        patch.object(pr.rv, "sample_rows", return_value=fake_samples),
        patch.object(pr, "ex", side_effect=lambda _c, query_sql, /, **_k: ex_calls.append(query_sql) or 1),
    ):
        pr.write_review_records("CONN", draft, cfg, res_nh, ds, round_no=2)
    assert sum("INSERT INTO draft.self_solve_runs" in s for s in ex_calls) == 2
    assert sum("INSERT INTO draft.review_logs" in s for s in ex_calls) == 3

    with patch.object(pr, "begin", _fake_begin), patch.object(pr, "ex", return_value=0):
        with pytest.raises(LeaseLost, match="draft 12"):
            pr.commit_result(draft, cfg, res_nh, [], 1, "w-1")

    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "ex", return_value=1),
        patch.object(pr, "q1", return_value={"r": 1}),
        patch.object(pr, "write_review_records"),
        patch.object(pr.promotion, "promote") as m_prom,
    ):
        assert pr.commit_result(draft, cfg, res_nh, [], 1, "w-1") == {"status": "needs_human", "question_id": None}
        m_prom.assert_not_called()

    res_app = {
        "status": "approved",
        "reasons": [],
        "mode": "ordered",
        "reference_sql": "SELECT 1",
        "testcases": [{"dataset_ref": "enterprise/base"}],
    }
    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "ex", return_value=1),
        patch.object(pr, "q1", return_value={"r": 1}),
        patch.object(pr, "write_review_records"),
        patch.object(pr.promotion, "promote", return_value=305) as m_prom,
    ):
        assert pr.commit_result(draft, cfg, res_app, [], 1, "w-1") == {"status": "approved", "question_id": 305}
        m_prom.assert_called_once()


def test_review_runner_executes_solver_auditor_and_handles_release_conditions():
    cfg = {
        "REVIEW_FEWSHOT": 0,
        "REVIEW_SAMPLE_RETRIES": 1,
        "REVIEW_ZERO_VALID_ACTION": "needs_human",
        "REVIEW_MODELS": ["gpt-5.6-sol"],
        "REVIEW_REPAIR_ROUNDS": 1,
    }
    runner = pr.ReviewRunner(cfg, "w-1")
    draft = _sample_draft()
    ds = [SimpleNamespace(ref="enterprise/base", version="v1", kwargs={"dbname": "enterprise_db"})]

    def sr_get(_c, key):
        return {"solve.samples_k": 3, "generation.lease_seconds": 60, "generation.heartbeat_seconds": 10, "review.approval_mode": "calibrated"}[key]

    # 1) Lỗi catalog -> release draft
    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "q1", return_value={"name": "enterprise_v1", "dataset_version": 1}),
        patch.object(pr, "load_engine_data", return_value={"skill_code": {}, "sources": []}),
        patch.object(pr.sr, "get", side_effect=sr_get),
        patch.object(pr, "verify_catalog", side_effect=ValueError("drift")),
        patch.object(pr.queue, "release_draft") as m_rel,
    ):
        r1 = runner.review(draft)
        assert r1["status"] == "released" and "drift" in r1["reason"]
        m_rel.assert_called_once()

    # 2) Chạy đầy đủ solver (seed >= 0 và seed=None) + auditor + commit_result
    def fake_review_draft(ctx, _ds, solver, *_a, **kw):
        assert solver("p1", 10100, 0.2, "gpt-5.6-sol") == "SQL1"
        assert solver("p2", None, 0.2, None) == "SQL1"
        assert kw["auditor"](ctx, "SELECT 1") == {"verdict": "pass"}
        return {"status": "approved"}

    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "q1", return_value={"name": "enterprise_v1", "dataset_version": 1}),
        patch.object(pr, "load_engine_data", return_value={"skill_code": {}, "sources": []}),
        patch.object(pr.sr, "get", side_effect=sr_get),
        patch.object(pr, "verify_catalog"),
        patch.object(pr.rv, "build_datasets", return_value=ds),
        patch.object(pr, "build_context", return_value={}),
        patch.object(pr.rv, "make_solver", return_value=MagicMock(return_value="SQL1")),
        patch.object(pr.rv, "make_auditor", return_value=MagicMock(return_value={"verdict": "pass"})),
        patch.object(pr, "Heartbeat", _DummyHeartbeat),
        patch.object(pr.rv, "review_draft", side_effect=fake_review_draft),
        patch.object(pr.rv, "catalog_version", return_value=("v1", {})),
        patch.object(pr, "commit_result", return_value={"status": "approved", "question_id": 99}),
    ):
        assert runner.review(draft) == {"status": "approved", "question_id": 99}

    # 3) Dữ liệu thay đổi giữa chừng, BudgetExceeded & InfraError -> đều release an toàn
    for side_eff, after_ver in (
        ({"status": "approved"}, "v2-changed"),
        (eng.BudgetExceeded("cap"), "v1"),
        (pr.rv.InfraError("pg down"), "v1"),
    ):
        with (
            patch.object(pr, "begin", _fake_begin),
            patch.object(pr, "q1", return_value={"name": "enterprise_v1", "dataset_version": 1}),
            patch.object(pr, "load_engine_data", return_value={"skill_code": {}, "sources": []}),
            patch.object(pr.sr, "get", side_effect=sr_get),
            patch.object(pr, "verify_catalog"),
            patch.object(pr.rv, "build_datasets", return_value=ds),
            patch.object(pr, "build_context", return_value={}),
            patch.object(pr.rv, "make_solver", return_value=MagicMock()),
            patch.object(pr.rv, "make_auditor", return_value=MagicMock()),
            patch.object(pr, "Heartbeat", _DummyHeartbeat),
            patch.object(pr.rv, "review_draft", side_effect=[side_eff] if isinstance(side_eff, Exception) else None, return_value=None if isinstance(side_eff, Exception) else side_eff),
            patch.object(pr.rv, "catalog_version", return_value=(after_ver, {})),
            patch.object(pr.queue, "release_draft"),
        ):
            out = runner.review(draft)
            assert out["status"] == "released"
