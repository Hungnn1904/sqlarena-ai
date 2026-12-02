"""Unit tests cho `backend/app/services/order_spec.py` (tách mệnh đề ORDER BY cấp ngoài cùng & đồng bộ mô tả tiếng Việt)."""
from __future__ import annotations

from app.services import order_spec


def test_mask_non_code_tokens_hides_literals_escaped_quotes_comments_and_dollar_quotes():
    raw_sql = (
        "SELECT 'it''s ORDER BY fake' AS s, \"col\"\"ORDER BY\" AS i, $tag$ORDER BY body$tag$ AS d "
        "-- ORDER BY line_comment\n"
        "/* ORDER BY block_comment */ FROM employees ORDER BY hire_date DESC"
    )
    masked = order_spec._mask_non_code_tokens(raw_sql)
    assert masked.count("ORDER BY") == 1
    assert masked.strip().endswith("ORDER BY hire_date DESC")
    assert order_spec._mask_non_code_tokens("SELECT $unclosed$ORDER BY id").strip() == "SELECT"

    preserved = order_spec._strip_comments_preserve_code(
        "SELECT 'it''s ok', \"a\"\"b\", $$raw$$ FROM t -- cmt\n/* blk */"
    )
    assert "'it''s ok'" in preserved
    assert '"a""b"' in preserved
    assert "$$raw$$" in preserved
    assert "cmt" not in preserved and "blk" not in preserved


def test_extract_top_level_order_by_edge_cases_union_limit_positional_and_aliases():
    assert order_spec.extract_top_level_order_by(None) == []
    assert order_spec.extract_top_level_order_by("   ") == []
    assert order_spec.extract_top_level_order_by("-- chỉ có comment\n ; ") == []
    assert order_spec.extract_top_level_order_by("SELECT 1 ORDER BY /* trống */") == []

    # UNION cấp 0: chỉ lấy ORDER BY sau toán tử tập hợp cuối cùng, dừng trước LIMIT/OFFSET
    sql_union = (
        "(SELECT id, name FROM a ORDER BY name DESC) "
        "UNION ALL "
        "SELECT e.id, e.name FROM b e "
        'ORDER BY 1 DESC NULLS LAST, "full""name", e.name, COALESCE(e.id, 0) ASC LIMIT 5 OFFSET 1'
    )
    specs = order_spec.extract_top_level_order_by(sql_union, output_columns=["emp_id", "emp_name"])
    assert specs == [
        ("emp_id", "DESC"),
        ('full"name', "ASC"),
        ("name", "ASC"),
        ("COALESCE(e.id, 0)", "ASC"),
    ]

    # Chỉ số cột vượt ngoài output_columns giữ nguyên chuỗi số
    assert order_spec.extract_top_level_order_by("SELECT id FROM a ORDER BY 9", output_columns=["id"]) == [("9", "ASC")]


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
    assert mode == "unordered"
    assert q_txt


def test_sync_question_order_contract_appends_vietnamese_sorting_and_handles_blank_inputs():
    assert order_spec.sync_question_order_contract("  Đề gốc  ", None, None) == ("Đề gốc", "unordered")
    assert order_spec.sync_question_order_contract("Đề gốc", "   ", "ordered") == ("Đề gốc", "ordered")

    sql_ordered = (
        "SELECT department_id, COUNT(*) AS head_count FROM employees "
        "GROUP BY department_id ORDER BY head_count DESC, department_id ASC"
    )
    q_synced, mode = order_spec.sync_question_order_contract(
        "Thống kê số lượng nhân sự của từng phòng ban.",
        sql_ordered,
        "unordered",
    )
    assert mode == "ordered"
    assert "head_count giảm dần (DESC)" in q_synced
    assert "department_id tăng dần (ASC)" in q_synced

    # Đề rỗng vẫn sinh câu yêu cầu sắp xếp sạch, và đề đã có chữ "sắp xếp" không bị nhân đôi
    q_from_empty, mode2 = order_spec.sync_question_order_contract("", "SELECT id FROM t ORDER BY id DESC")
    assert mode2 == "ordered"
    assert q_from_empty.startswith("Yêu cầu sắp xếp:")
    q_idempotent, _ = order_spec.sync_question_order_contract(q_synced, sql_ordered, "ordered")
    assert q_idempotent == q_synced
