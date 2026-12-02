"""Unit tests cho `backend/app/services/order_spec.py` (tách mệnh đề ORDER BY cấp ngoài cùng & đồng bộ mô tả tiếng Việt)."""
from __future__ import annotations

from app.services import order_spec


def test_mask_non_code_tokens_hides_literals_comments_and_dollar_quotes():
    raw_sql = (
        "SELECT 'ORDER BY fake' AS s, \"ORDER BY ident\" AS i, $tag$ORDER BY body$tag$ AS d "
        "-- ORDER BY line_comment\n"
        "/* ORDER BY block_comment */ FROM employees ORDER BY hire_date DESC"
    )
    masked = order_spec._mask_non_code_tokens(raw_sql)
    # Chỉ còn đúng 1 mệnh đề ORDER BY thật ở cuối câu
    assert masked.count("ORDER BY") == 1
    assert masked.strip().endswith("ORDER BY hire_date DESC")


def test_extract_top_level_order_by_ignores_window_and_subquery_order_by():
    sql_window_only = (
        "SELECT employee_id, ROW_NUMBER() OVER (PARTITION BY department_id ORDER BY salary DESC) AS rn "
        "FROM (SELECT * FROM employees ORDER BY hire_date DESC) sub"
    )
    q_txt, mode = order_spec.sync_question_order_contract(
        "Liệt kê nhân viên theo phòng ban. Sắp xếp kết quả theo hire_date giảm dần.",
        sql_window_only,
        "ordered",
    )
    # Không có ORDER BY cấp ngoài cùng -> hạ compare_mode về 'unordered'
    assert mode == "unordered"
    assert q_txt


def test_sync_question_order_contract_appends_vietnamese_sorting_for_top_level_order_by():
    sql_ordered = "SELECT department_id, COUNT(*) AS head_count FROM employees GROUP BY department_id ORDER BY head_count DESC, department_id ASC"
    q_synced, mode = order_spec.sync_question_order_contract(
        "Thống kê số lượng nhân sự của từng phòng ban.",
        sql_ordered,
        "unordered",
    )
    assert mode == "ordered"
    assert "head_count" in q_synced and "giảm dần" in q_synced.lower()
    assert "department_id" in q_synced and "tăng dần" in q_synced.lower()
