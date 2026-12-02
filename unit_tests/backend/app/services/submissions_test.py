"""Unit tests cho `backend/app/services/submissions.py` (chặn SQL độc hại, chuẩn hóa kiểu số/SKU & chẩn đoán sai lệch)."""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.services import submissions


def test_strip_sql_comments_preserves_quoted_tokens_and_rejects_unclosed_block():
    sql = "SELECT '--not-a-comment' AS a, \"/*ident*/\" AS b -- real comment\n/* block */ FROM employees;"
    cleaned = submissions.guard_select(sql)
    assert "'--not-a-comment'" in cleaned
    assert '"/*ident*/"' in cleaned
    assert "real comment" not in cleaned

    with pytest.raises(ValueError, match="chưa được đóng"):
        submissions.guard_select("SELECT 1 /* unclosed comment")


@pytest.mark.parametrize(
    "bad_sql",
    [
        "",
        "   -- only comment\n",
        "SELECT 1; SELECT 2",
        "INSERT INTO employees VALUES (1)",
        "UPDATE employees SET salary = 0",
        "DELETE FROM employees",
        "WITH t AS (SELECT 1) DROP TABLE employees",
        "SELECT 1; COPY employees TO '/tmp/x'",
    ],
)
def test_guard_select_rejects_empty_multistatement_and_non_readonly_keywords(bad_sql: str):
    with pytest.raises(ValueError):
        submissions.guard_select(bad_sql)


def test_canonical_cell_unifies_numbers_while_preserving_leading_zero_codes():
    # SKU / SĐT có số 0 đứng đầu không được ép thành số nguyên làm mất số 0
    assert submissions._canonical_cell("00125") == "00125"
    assert submissions._canonical_cell("0912345678") == "0912345678"
    # Các biểu diễn số tương đương phải chuẩn hóa về cùng 1 chuỗi
    assert submissions._canonical_cell(120) == "120"
    assert submissions._canonical_cell(Decimal("120.00")) == "120"
    assert submissions._canonical_cell(120.0) == "120"
    assert submissions.json_value(timedelta(seconds=45)) == "45"
    assert submissions.json_value(date(2026, 12, 2)) == "2026-12-02"


def test_compare_result_and_diagnose_mismatch_cover_all_four_failure_modes():
    expected = {
        "columns": ["emp_id", "total"],
        "rows": [[1, Decimal("100.00")], [2, Decimal("250.5")]],
        "row_count": 2,
        "compare_mode": "ordered",
    }

    # Khớp hoàn toàn dù kiểu dữ liệu thực tế là int/float
    actual_ok = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 100}, {"emp_id": 2, "total": 250.5}], "row_count": 2}
    assert submissions.compare_result(actual_ok, expected, "ordered") is True

    # 1) Sai tên cột -> COLUMN_MISMATCH
    act_col = {"columns": ["id", "total"], "rows": [{"id": 1, "total": 100}], "row_count": 1}
    assert submissions.diagnose_mismatch(act_col, expected, "ordered")["reason_code"] == "COLUMN_MISMATCH"

    # 2) Lệch số dòng -> ROW_COUNT_DIFF
    act_cnt = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 100}], "row_count": 1}
    assert submissions.diagnose_mismatch(act_cnt, expected, "ordered")["reason_code"] == "ROW_COUNT_DIFF"

    # 3) Đúng tập dữ liệu nhưng ngược thứ tự ở chế độ ordered -> ORDER_MISMATCH (nhưng đúng nếu unordered)
    act_ord = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 2, "total": 250.5}, {"emp_id": 1, "total": 100}], "row_count": 2}
    assert submissions.compare_result(act_ord, expected, "ordered") is False
    assert submissions.compare_result(act_ord, expected, "unordered") is True
    assert submissions.diagnose_mismatch(act_ord, expected, "ordered")["reason_code"] == "ORDER_MISMATCH"

    # 4) Khớp cột và số dòng nhưng sai giá trị -> VALUE_MISMATCH
    act_val = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 999}, {"emp_id": 2, "total": 250.5}], "row_count": 2}
    assert submissions.diagnose_mismatch(act_val, expected, "ordered")["reason_code"] == "VALUE_MISMATCH"


def test_walk_plan_nodes_flags_large_sequential_scans():
    nodes, warnings = [], []
    plan = {
        "Node Type": "Sort",
        "Plans": [
            {"Node Type": "Seq Scan", "Relation Name": "orders", "Actual Rows": 500, "Total Cost": 42.1},
            {"Node Type": "Seq Scan", "Relation Name": "roles", "Actual Rows": 2, "Total Cost": 1.0},
        ],
    }
    submissions._walk_plan_nodes(plan, nodes, warnings)
    assert len(nodes) == 3
    assert len(warnings) == 1 and "orders" in warnings[0]
