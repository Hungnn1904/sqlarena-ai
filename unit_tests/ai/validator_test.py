"""Unit tests cho `ai/validator.py` (kiểm tra cây cú pháp AST PostgreSQL, chặn hàm không an toàn & trích xuất bảng/cột)."""
from __future__ import annotations

import pytest

import validator as vd


_SCHEMA = {
    "employees": {"employee_id": "int4", "full_name": "text", "department_id": "int4", "salary": "numeric", "status": "text"},
    "departments": {"department_id": "int4", "department_name": "text"},
}


@pytest.mark.parametrize(
    "unsafe_sql,err_match",
    [
        ("DELETE FROM employees", "Chi chap nhan mot SELECT"),
        ("SELECT 1; SELECT 2", "Chi chap nhan mot SELECT"),
        ("SELECT employee_id INTO backup_emp FROM employees", "(?i)intoclause"),
        ("SELECT employee_id FROM employees FOR UPDATE", "LockingClause"),
        ("SELECT CURRENT_DATE", "SQLValueFunction"),
        ("SELECT now()", "Ham khong nam trong allowlist: now"),
        ("SELECT pg_sleep(5)", "Ham khong nam trong allowlist: pg_sleep"),
        ("SELECT employee_id::regclass FROM employees", "kieu built-in an toan"),
    ],
)
def test_parse_select_blocks_ddl_dml_locking_time_functions_and_unsafe_casts(unsafe_sql: str, err_match: str):
    with pytest.raises(ValueError, match=err_match):
        vd.parse_select(unsafe_sql)


def test_derive_sql_metadata_resolves_cte_and_join_columns_accurately():
    sql = (
        "WITH active_emp AS ("
        "  SELECT employee_id, department_id, salary FROM employees WHERE status = 'active'"
        ") "
        "SELECT d.department_name, COUNT(a.employee_id) AS emp_cnt "
        "FROM active_emp a JOIN departments d ON a.department_id = d.department_id "
        "GROUP BY d.department_name"
    )
    meta = vd.derive_sql_metadata(sql, _SCHEMA)
    assert meta is not None
    tables, cols = meta
    assert tables == ["departments", "employees"]
    assert cols["employees"] == ["department_id", "employee_id", "salary", "status"]
    assert cols["departments"] == ["department_id", "department_name"]

    # Truy vấn tham chiếu cột không tồn tại -> trả về None an toàn
    assert vd.derive_sql_metadata("SELECT ghost_col FROM employees", _SCHEMA) is None


def test_skill_contract_and_repair_hints_emit_targeted_guidance():
    contract_lines = vd.skill_contract("S1", "easy")
    assert len(contract_lines) == 2 and "FORBIDDEN: JOIN" in contract_lines[0]

    hints = vd.repair_hints(["Loi: Bang ngoai context orders", "S2 thieu JOIN"], {"context_tables": ["employees", "departments"]})
    assert any("FIX: S2 needs a real JOIN" in h for h in hints)
    assert any("Allowed tables are exactly: employees, departments" in h for h in hints)
