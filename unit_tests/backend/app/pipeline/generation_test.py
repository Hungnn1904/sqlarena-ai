"""Unit tests cho `backend/app/pipeline/generation.py` (Union-Find tự bù khóa ngoại, vai trò bảng & cột bắt buộc)."""
from __future__ import annotations

from app.pipeline import generation


_WORLD_SCHEMA = {
    "tables": [
        {"table": "employees", "columns": [{"name": "employee_id"}, {"name": "department_id"}, {"name": "full_name"}]},
        {"table": "departments", "columns": [{"name": "department_id"}, {"name": "department_name"}]},
    ],
    "fk_relations": [
        {
            "table_name": "employees",
            "columns": ["department_id"],
            "referenced_table": "departments",
            "referenced_columns": ["department_id"],
        }
    ],
}


def test_normalize_candidate_leaves_incomplete_or_non_dict_inputs_untouched():
    assert generation.normalize_candidate_for_validation(None, _WORLD_SCHEMA) is None
    missing_title = {"title": "   ", "question": "Liệt kê", "tables_used": ["employees"]}
    assert generation.normalize_candidate_for_validation(missing_title, _WORLD_SCHEMA) == missing_title


def test_normalize_candidate_backfills_roles_union_find_joins_and_fk_columns():
    raw_candidate = {
        "title": "Nhân sự theo phòng ban",
        "question": "Liệt kê full_name và department_name của từng nhân viên.",
        "tables_used": ["employees", "departments"],
        "table_roles": {"employees": "Bảng nhân sự chính"},
        "join_relations": [],
        "required_columns": {"employees": ["full_name"]},
    }
    normalized = generation.normalize_candidate_for_validation(raw_candidate, _WORLD_SCHEMA)

    # 1) Giữ nguyên vai trò đã có và tự điền vai trò mặc định cho bảng thiếu
    assert normalized["table_roles"]["employees"] == "Bảng nhân sự chính"
    assert "departments" in normalized["table_roles"] and normalized["table_roles"]["departments"]

    # 2) Union-Find phát hiện 2 thành phần rời nhau và tự nối bằng FK hợp lệ
    assert len(normalized["join_relations"]) == 1
    assert normalized["join_relations"][0]["table_name"] == "employees"

    # 3) Cột khóa ngoại nối 2 bảng được tự bổ sung vào required_columns của cả 2 phía
    assert "department_id" in normalized["required_columns"]["employees"]
    assert "department_id" in normalized["required_columns"]["departments"]
