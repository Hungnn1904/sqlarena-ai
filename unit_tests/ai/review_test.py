"""Unit tests cho `ai/review.py` (chuẩn hóa giá trị, băm đối chiếu đa tập hợp, phân tích đặc trưng AST & kiểm tra cấu hình)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

import review as rv


def test_norm_value_and_same_result_handle_ordered_vs_unordered_multisets():
    assert rv.norm_value(Decimal("-0.00")) == "0"
    assert rv.norm_value(Decimal("45.500")) == "45.5"
    assert rv.norm_value(12.3400000001) == "12.34"
    assert rv.norm_value(date(2026, 12, 2)) == "2026-12-02"
    assert rv.norm_value(timedelta(seconds=1.5)) == "1.5"
    assert rv.norm_value(b"\x0a\x0b") == "0a0b"

    run_a = {"status": "ok", "columns": ["id", "val"], "rows": [[1, "10"], [2, "20"]], "row_count": 2}
    run_b = {"status": "ok", "columns": ["emp_id", "amount"], "rows": [[2, "20"], [1, "10"]], "row_count": 2}

    # Khác tên alias cột và đảo dòng: khớp ở unordered nhưng lệch ở ordered
    assert rv.same_result(run_a, run_b, "unordered") is True
    assert rv.same_result(run_a, run_b, "ordered") is False
    assert rv.diff_hint(run_a, run_b, "ordered")["same_as_multiset"] is True


def test_guard_sql_extracts_joins_ctes_aggregates_and_window_features():
    schema = {
        "employees": {"employee_id": "int4", "department_id": "int4", "salary": "numeric"},
        "departments": {"department_id": "int4", "department_name": "text"},
    }
    with pytest.raises(ValueError, match="SQL rong"):
        rv.guard_sql("   ", schema)
    with pytest.raises(ValueError, match="qua dai"):
        rv.guard_sql("SELECT " + "1," * 2600 + "1", schema)

    analytical_sql = (
        "WITH dept_stats AS ("
        "  SELECT e.department_id, COUNT(*) AS cnt, RANK() OVER (ORDER BY COUNT(*) DESC) AS rnk "
        "  FROM employees e JOIN departments d ON e.department_id = d.department_id "
        "  GROUP BY e.department_id"
        ") SELECT department_id, cnt, rnk FROM dept_stats"
    )
    _tree, meta = rv.guard_sql(analytical_sql, schema)
    feat = meta["features"]
    assert meta["tables"] == ["departments", "employees"]
    assert feat["joins"] == 1 and feat["ctes"] == 1
    assert feat["aggregate"] is True and feat["window"] is True


def test_load_review_config_rejects_unsafe_bounds():
    base_cfg = {
        "AI_PROVIDER": "ollama", "MODEL_NAME": "llama3", "OLLAMA_HOST": "http://localhost:11434",
        "MAX_RETRIES": 2, "STATEMENT_TIMEOUT_MS": 2000, "MAX_RESULT_ROWS": 1000,
        "OLLAMA_TIMEOUT_SECONDS": 60, "OLLAMA_CONTEXT_SIZE": 4096,
        "DUPLICATE_REVIEW": 0.6, "DUPLICATE_HIGH": 0.8,
    }
    with patch.object(rv.arena, "load_config", return_value=dict(base_cfg)):
        ok = rv.load_review_config({"REVIEW_SAMPLES": 3, "REVIEW_REPAIR_ROUNDS": 2})
        assert ok["REVIEW_SAMPLES"] == 3 and ok["REVIEW_SEMANTIC_AUDIT"] is True

    with patch.object(rv.arena, "load_config", return_value=dict(base_cfg)):
        with pytest.raises(ValueError, match="REVIEW_REPAIR_ROUNDS"):
            rv.load_review_config({"REVIEW_REPAIR_ROUNDS": 5})

    with patch.object(rv.arena, "load_config", return_value=dict(base_cfg)):
        with pytest.raises(ValueError, match="REVIEW_SAMPLES phai >="):
            rv.load_review_config({"REVIEW_MODEL_NAME": "m1,m2,m3", "REVIEW_SAMPLES": 2})
