"""Unit tests cho `backend/sql_run_api.py` (chuẩn hóa dữ liệu JSON & bộ gác cổng SELECT-only)."""
from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

import pytest

import sql_run_api


def test_json_value_normalizes_supported_types_and_rejects_unknown():
    assert sql_run_api.json_value(None) is None
    assert sql_run_api.json_value(True) is True
    assert sql_run_api.json_value(42) == 42
    assert sql_run_api.json_value(Decimal("120.500")) == "120.5"
    assert sql_run_api.json_value(Decimal("0.00")) == "0"
    assert sql_run_api.json_value(date(2026, 12, 2)) == "2026-12-02"
    assert sql_run_api.json_value(time(8, 30, 0)) == "08:30:00"
    assert sql_run_api.json_value(datetime(2026, 12, 2, 9, 15, 0)) == "2026-12-02T09:15:00"
    assert sql_run_api.json_value([Decimal("1.0"), {"amount": Decimal("2.50")}]) == ["1", {"amount": "2.5"}]

    with pytest.raises(TypeError, match="Unsupported PostgreSQL value"):
        sql_run_api.json_value(object())


@pytest.mark.parametrize(
    "valid_sql,expected",
    [
        ("  SELECT employee_id FROM employees;  ", "SELECT employee_id FROM employees"),
        ("with cte as (select 1 as x) select x from cte", "with cte as (select 1 as x) select x from cte"),
    ],
)
def test_guard_select_accepts_single_select_or_with(valid_sql: str, expected: str):
    assert sql_run_api.guard_select(valid_sql) == expected


@pytest.mark.parametrize(
    "unsafe_sql,err_match",
    [
        ("   ", "empty"),
        ("SELECT 1 -- inline comment", "comments"),
        ("/* block */ SELECT 1", "comments"),
        ("SELECT 1; SELECT 2", "Only one SQL statement"),
        ("SHOW server_version", "Only SELECT or WITH"),
        ("DELETE FROM employees", "Only SELECT or WITH"),
        ("WITH x AS (SELECT 1) DROP TABLE employees", "read-only SELECT"),
        ("SELECT * FROM employees; UPDATE employees SET status='x'", "Only one SQL statement"),
    ],
)
def test_guard_select_blocks_comments_multistatement_and_mutations(unsafe_sql: str, err_match: str):
    with pytest.raises(ValueError, match=err_match):
        sql_run_api.guard_select(unsafe_sql)
