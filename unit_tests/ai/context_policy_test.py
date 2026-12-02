"""Unit tests cho `ai/context_policy.py` (kiểm tra tính liên thông khóa ngoại, chọn nhóm miền & ràng buộc phụ thuộc câu hỏi)."""
from __future__ import annotations

import pytest

import context_policy as cp

_SAMPLE_FKS = [
    {"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]},
    {"table_name": "departments", "columns": ["manager_employee_id"], "referenced_table": "employees", "referenced_columns": ["employee_id"]},
    {"table_name": "orders", "columns": ["customer_id"], "referenced_table": "customers", "referenced_columns": ["customer_id"]},
    {"table_name": "refunds", "columns": ["payment_id"], "referenced_table": "payments", "referenced_columns": ["payment_id"]},
]

_SAMPLE_SCHEMA = {
    "employees": {"employee_id": "int4", "department_id": "int4", "full_name": "text"},
    "departments": {"department_id": "int4", "department_name": "text", "manager_employee_id": "int4"},
    "customers": {"customer_id": "int4", "full_name": "text"},
    "orders": {"order_id": "int4", "customer_id": "int4", "status": "text"},
    "payments": {"payment_id": "int4", "payment_status": "text"},
    "refunds": {"refund_id": "int4", "payment_id": "int4"},
    "operating_expenses": {"expense_id": "int4", "amount": "numeric"},
}


def test_connected_tables_and_bidirectional_fk_matching():
    assert cp.connected_tables([], _SAMPLE_FKS) is False
    assert cp.connected_tables(["employees", "departments"], _SAMPLE_FKS) is True
    assert cp.connected_tables(["employees", "orders"], _SAMPLE_FKS) is False

    rev_link = {"table_name": "departments", "columns": ["department_id"], "referenced_table": "employees", "referenced_columns": ["department_id"]}
    assert cp.matching_fk(rev_link, _SAMPLE_FKS) is not None
    assert cp.matching_fk({"table_name": "employees"}, _SAMPLE_FKS) is None
    assert cp.matching_fk("not-a-dict", _SAMPLE_FKS) is None


def test_choose_context_group_enforces_skill_table_limits_and_preferred_tables():
    data = {"schema": _SAMPLE_SCHEMA, "world": {"fk_relations": _SAMPLE_FKS}}

    grp_s1 = cp.choose_context_group(data, {"skill": "S1", "difficulty": "easy", "domain": "Human Resources"}, index=0)
    assert grp_s1["domain"] == "Human Resources" and grp_s1["max_tables"] == 1

    grp_any = cp.choose_context_group(data, {"skill": "S2", "difficulty": "medium", "allowed_domains": ["Human Resources"]}, index=1)
    assert grp_any["min_tables"] == 2 and grp_any["max_tables"] >= 2

    with pytest.raises(ValueError, match="No FK-connected topic group"):
        cp.choose_context_group(data, {"skill": "S2", "difficulty": "medium", "domain": "Human Resources", "preferred_tables": ["orders"]}, index=0)


def test_check_question_dependencies_guards_manager_links_and_ambiguous_orders():
    assert cp.folded("Trưởng phòng được chỉ định") == "truong phong duoc chi dinh"

    bad_cand = {
        "question": "Liệt kê tên phòng ban của nhân viên.",
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["employee_id"], "departments": ["department_id"]},
    }
    with pytest.raises(ValueError, match="departments.department_name"):
        cp.check_question_dependencies(bad_cand, _SAMPLE_SCHEMA)

    # Bỏ qua guard khi bảng/cột không có trong schema hiện tại (vd products không nằm trong _SAMPLE_SCHEMA)
    # Đồng thời kiểm tra các nhánh orders, refunds, operating_expenses & ghi chú đơn hàng thành công mơ hồ
    rich_cand = {
        "question": (
            "Thống kê tên sản phẩm, khách hàng có đơn hàng thành công (delivered) và đơn đã giao, "
            "hoàn tiền cho mỗi thanh toán và tổng chi phí vận hành."
        ),
        "tables_used": ["orders", "refunds", "operating_expenses"],
        "required_columns": {
            "orders": ["customer_id", "status"],
            "refunds": ["payment_id"],
            "operating_expenses": ["amount"],
        },
    }
    res_no_status = cp.check_question_dependencies(
        {
            "question": "Đếm đơn hàng thành công của người mua.",
            "tables_used": ["orders"],
            "required_columns": {"orders": ["customer_id"]},
        },
        _SAMPLE_SCHEMA,
    )
    assert len(res_no_status["review_notes"]) == 1
    res_rich = cp.check_question_dependencies(rich_cand, _SAMPLE_SCHEMA)
    assert res_rich["matched_guards"] and res_rich["review_notes"] == []

    # Trưởng phòng được chỉ định nhưng join_relations dùng sai khóa ngoại
    bad_mgr_join = {
        "question": "Tìm trưởng phòng được chỉ định của từng phòng.",
        "tables_used": ["departments", "employees"],
        "required_columns": {"departments": ["manager_employee_id", "department_id"], "employees": ["employee_id", "department_id"]},
        "join_relations": [_SAMPLE_FKS[0]],
    }
    with pytest.raises(ValueError, match="departments.manager_employee_id"):
        cp.check_question_dependencies(bad_mgr_join, _SAMPLE_SCHEMA)

    ok_mgr_join = {**bad_mgr_join, "join_relations": [_SAMPLE_FKS[1]]}
    assert cp.check_question_dependencies(ok_mgr_join, _SAMPLE_SCHEMA)["matched_guards"]


@pytest.mark.parametrize(
    "override,err_match",
    [
        ({"tables_used": ["employees"]}, "1..2"),
        ({"business_domain": "Finance"}, "Topic group is Human Resources"),
        ({"tables_used": ["orders", "customers"], "table_roles": {"orders": "a", "customers": "b"}}, "primary topic table"),
        ({"table_roles": {"employees": "  "}}, "table_roles must explain"),
        ({"join_relations": "not-a-list"}, "join_relations must be an array"),
        ({"join_relations": [{"table_name": "employees"}]}, "join_relations entries need"),
        ({"join_relations": [_SAMPLE_FKS[2]]}, "real FKs between declared question tables"),
        ({"required_columns": {"employees": ["employee_id"], "departments": ["department_id"]}}, "omits join key"),
        ({"join_relations": []}, "do not connect all question tables"),
    ],
)
def test_check_group_usage_rejects_invalid_contracts(override: dict, err_match: str):
    group = {
        "id": "organization",
        "domain": "Human Resources",
        "min_tables": 2 if "1..2" not in err_match else 2,
        "max_tables": 2,
        "primary_tables": ["employees"],
    }
    if err_match == "1..2":
        group = {**group, "min_tables": 2, "max_tables": 2}
        err_match = "2..2"
    base = {
        "business_domain": "Human Resources",
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["employee_id", "department_id"], "departments": ["department_id"]},
        "table_roles": {"employees": "Nhân sự", "departments": "Phòng ban"},
        "join_relations": [_SAMPLE_FKS[0]],
    }
    with pytest.raises(ValueError, match=err_match):
        cp.check_group_usage({**base, **override}, {"context_group": group, "fk_relations": _SAMPLE_FKS})


def test_check_group_usage_legacy_and_valid_contract():
    assert "No group contract" in cp.check_group_usage({}, {})
    group = {"id": "organization", "domain": "Human Resources", "min_tables": 2, "max_tables": 2, "primary_tables": ["employees"]}
    valid = {
        "business_domain": "Human Resources",
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["employee_id", "department_id"], "departments": ["department_id"]},
        "table_roles": {"employees": "Nhân sự", "departments": "Phòng ban"},
        "join_relations": [_SAMPLE_FKS[0]],
    }
    out = cp.check_group_usage(valid, {"context_group": group, "fk_relations": _SAMPLE_FKS})
    assert out["group"] == "organization" and out["fk_evidence_count"] == 1
