"""Unit tests cho `ai/context_policy.py` (kiểm tra tính liên thông khóa ngoại, chọn nhóm miền & ràng buộc phụ thuộc câu hỏi)."""
from __future__ import annotations

import pytest

import context_policy as cp


_SAMPLE_FKS = [
    {"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]},
    {"table_name": "departments", "columns": ["manager_employee_id"], "referenced_table": "employees", "referenced_columns": ["employee_id"]},
    {"table_name": "orders", "columns": ["customer_id"], "referenced_table": "customers", "referenced_columns": ["customer_id"]},
]

_SAMPLE_SCHEMA = {
    "employees": {"employee_id": "int4", "department_id": "int4", "full_name": "text"},
    "departments": {"department_id": "int4", "department_name": "text", "manager_employee_id": "int4"},
    "customers": {"customer_id": "int4", "full_name": "text"},
    "orders": {"order_id": "int4", "customer_id": "int4", "status": "text"},
}


def test_connected_tables_and_bidirectional_fk_matching():
    assert cp.connected_tables([], _SAMPLE_FKS) is False
    assert cp.connected_tables(["employees", "departments"], _SAMPLE_FKS) is True
    assert cp.connected_tables(["employees", "orders"], _SAMPLE_FKS) is False

    rev_link = {"table_name": "departments", "columns": ["department_id"], "referenced_table": "employees", "referenced_columns": ["department_id"]}
    assert cp.matching_fk(rev_link, _SAMPLE_FKS) is not None
    assert cp.matching_fk({"table_name": "employees"}, _SAMPLE_FKS) is None


def test_choose_context_group_enforces_skill_table_limits_and_preferred_tables():
    data = {"schema": _SAMPLE_SCHEMA, "world": {"fk_relations": _SAMPLE_FKS}}

    grp_s1 = cp.choose_context_group(data, {"skill": "S1", "difficulty": "easy", "domain": "Human Resources"}, index=0)
    assert grp_s1["domain"] == "Human Resources" and grp_s1["max_tables"] == 1

    grp_s2 = cp.choose_context_group(data, {"skill": "S2", "difficulty": "medium", "domain": "Human Resources"}, index=0)
    assert grp_s2["min_tables"] == 2 and grp_s2["max_tables"] >= 2

    # Bảng ưu tiên không thuộc miền -> ném ValueError thay vì âm thầm đổi miền
    with pytest.raises(ValueError, match="No FK-connected topic group"):
        cp.choose_context_group(data, {"skill": "S2", "difficulty": "medium", "domain": "Human Resources", "preferred_tables": ["orders"]}, index=0)


def test_check_question_dependencies_and_group_usage_catch_missing_columns_and_fks():
    assert cp.folded("Trưởng phòng được chỉ định") == "truong phong duoc chi dinh"

    # Nhắc tới "tên phòng ban" nhưng thiếu departments.department_name trong required_columns
    bad_cand = {
        "question": "Liệt kê tên phòng ban của nhân viên.",
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["employee_id"], "departments": ["department_id"]},
    }
    with pytest.raises(ValueError, match="departments.department_name"):
        cp.check_question_dependencies(bad_cand, _SAMPLE_SCHEMA)

    # Kiểm tra check_group_usage từ chối miền sai hoặc thiếu khóa ngoại nối bảng
    group = {"id": "organization", "domain": "Human Resources", "min_tables": 2, "max_tables": 2, "primary_tables": ["employees"]}
    disconnected_cand = {
        "business_domain": "Human Resources",
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["employee_id", "department_id"], "departments": ["department_id"]},
        "table_roles": {"employees": "Nhân sự", "departments": "Phòng ban"},
        "join_relations": [],
    }
    with pytest.raises(ValueError, match="do not connect"):
        cp.check_group_usage(disconnected_cand, {"context_group": group, "fk_relations": _SAMPLE_FKS})
