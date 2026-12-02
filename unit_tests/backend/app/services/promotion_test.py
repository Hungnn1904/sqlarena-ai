"""Unit tests cho `backend/app/services/promotion.py` (chặn promote thiếu test case, tính lại hash & gắn cờ ẩn test biên)."""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.services import promotion


def test_promote_fails_closed_when_testcases_are_empty():
    with pytest.raises(ValueError, match="fail closed"):
        promotion.promote(object(), {"draft_id": 1}, 1, "unordered", "SELECT 1", [])


def test_promote_recomputes_hash_when_mode_changes_and_marks_edge_datasets_hidden():
    draft = {
        "world_id": 1,
        "draft_id": 44,
        "title": "Danh sách nhân viên",
        "question": "Liệt kê employee_id từ employees.",
        "difficulty": 1,
        "skill_ids": [1],
        "tables_used": ["employees"],
        "schema_text": "employees(employee_id)",
    }
    # SQL không có ORDER BY cấp ngoài cùng -> sync_question_order_contract sẽ hạ 'ordered' xuống 'unordered'
    testcases = [
        {
            "dataset_ref": "enterprise/base",
            "dataset_version": "fp_base",
            "compare_mode": "ordered",
            "expected_columns": ["employee_id"],
            "expected_rows": [[2], [1]],
            "row_count": 2,
            "result_hash": "stale_ordered_hash",
        },
        {
            "dataset_ref": "enterprise/edge_null",
            "dataset_version": "fp_edge",
            "compare_mode": "ordered",
            "expected_columns": ["employee_id"],
            "expected_rows": [[1]],
            "row_count": 1,
            "result_hash": "stale_edge_hash",
        },
    ]
    inserted_tcs: list[dict] = []
    with (
        patch.object(promotion, "q1", return_value={"question_id": 501}),
        patch.object(promotion, "ex", side_effect=lambda _c, _sql, **kw: inserted_tcs.append(kw)),
    ):
        qid = promotion.promote(object(), draft, 3, "ordered", "SELECT employee_id FROM employees", testcases)

    assert qid == 501
    assert len(inserted_tcs) == 2
    # enterprise/base hiển thị công khai (is_hidden=False), dataset biên ẩn (is_hidden=True)
    assert inserted_tcs[0]["h"] is False
    assert inserted_tcs[1]["h"] is True

    # Do compare_mode chuyển từ ordered -> unordered nên result_hash phải được tính lại thay vì giữ stale_ordered_hash
    exp0 = json.loads(inserted_tcs[0]["e"])
    assert exp0["compare_mode"] == "unordered"
    assert exp0["result_hash"] != "stale_ordered_hash"
