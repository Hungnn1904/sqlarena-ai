"""Unit tests cho `backend/app/services/nearest_match.py` (100% branches: cosine n-gram, tra cứu câu gần nhất & thang 5 chặng)."""
from __future__ import annotations

from unittest.mock import patch

from app.services import nearest_match as nm


def test_char_ngram_cosine_and_explicit_ref_lookup_branches():
    assert nm.char_ngram_cosine("", "SELECT") == 0.0
    assert nm.char_ngram_cosine("a", "b") == 0.0
    assert nm.char_ngram_cosine("abcdef", "uvwxyz") == 0.0
    sim_same = nm.char_ngram_cosine(
        "Liệt kê nhân viên theo phòng ban",
        "Liệt kê nhân viên theo phòng ban",
    )
    assert sim_same == 1.0

    # Blank ref string or missing DB row returns None
    assert nm._lookup_explicit_ref(object(), 1, "   ", "core", 50.0) is None
    with patch.object(nm, "q1", return_value=None):
        assert nm._lookup_explicit_ref(object(), 1, "MISSING_CODE", "core", 50.0) is None

    # 1) Explicit core source question match
    core_row = {
        "code": "S2_01",
        "title": "Danh sách đơn hàng theo khách hàng",
        "question_text": "Liệt kê mã đơn hàng và tên khách hàng.",
        "reference_sql": "SELECT o.order_id, c.full_name FROM orders o JOIN customers c ON c.customer_id = o.customer_id",
    }
    with patch.object(nm, "q1", return_value=core_row):
        res_core = nm.resolve_nearest_question(
            object(),
            {"draft_id": 10, "question": "Liệt kê đơn hàng theo khách hàng"},
            {"similarity": 0.62, "closest_question": "S2_01", "closest_origin": "core"},
        )
    assert res_core["nearest_id"] == "S2_01"
    assert res_core["similarity_pct"] == 62.0
    assert res_core["originality_pct"] == 38.0
    assert res_core["nearest_question"]["origin"] == "core"

    # 2) Explicit draft match & live fallback when draft lookup returns None
    draft_row = {
        "draft_id": 25,
        "title": "Thống kê lương phòng ban",
        "question": "Tính tổng lương theo phòng ban.",
        "reference_sql": "SELECT dept_id, SUM(salary) FROM employees GROUP BY dept_id",
        "status": "approved",
    }
    with patch.object(nm, "q1", return_value=draft_row):
        res_draft = nm.resolve_nearest_question(
            object(),
            {"draft_id": 10, "question": "Tính lương trung bình theo phòng ban."},
            {"similarity": 0.55, "duplicate_of": 25, "duplicate_origin": "draft"},
        )
    assert res_draft["nearest_id"] == "#25"
    assert res_draft["nearest_question"]["origin"] == "draft"

    live_row = {
        "question_id": 42,
        "title": "Sản phẩm tồn kho thấp",
        "question": "Liệt kê sản phẩm tồn kho dưới 10.",
        "reference_sql": "SELECT product_id FROM inventory WHERE qty < 10",
    }
    with patch.object(nm, "q1", side_effect=[None, live_row]):
        res_live = nm.resolve_nearest_question(
            object(),
            {"draft_id": 10, "question": "Tìm sản phẩm tồn kho dưới 5."},
            {"similarity": 0.48, "closest_question": "42", "closest_origin": ""},
        )
    assert res_live["nearest_id"] == "SQL-42"
    assert res_live["nearest_question"]["origin"] == "live"


def test_fallback_corpus_scan_and_attribute_error_safety():
    core_cands = [{"code": "Q01", "title": "Đơn hàng hoàn tiền", "question_text": "Liệt kê các đơn hàng có khoản hoàn tiền lớn hơn 100.", "reference_sql": "SELECT 1"}]
    live_cands = [{"question_id": 7, "title": "Nhân sự mới", "question": "Danh sách nhân viên mới tuyển.", "reference_sql": "SELECT 2"}]
    draft_cands = [{"draft_id": 9, "title": "Kho miền Bắc", "question": "Tồn kho theo từng kho miền Bắc.", "reference_sql": "SELECT 3"}]

    # sim_raw == 0 -> cập nhật sim_pct từ điểm cosine thực tế
    with patch.object(nm, "q", side_effect=[core_cands, live_cands, draft_cands]):
        fb0 = nm.resolve_nearest_question(
            object(),
            {"draft_id": 99, "question": "Liệt kê các đơn hàng có khoản hoàn tiền lớn hơn 500."},
            {"similarity": 0.0},
        )
    assert fb0["nearest_id"] == "Q01"
    assert fb0["similarity_pct"] > 40.0
    assert fb0["nearest_question"]["title"] == "Đơn hàng hoàn tiền"

    # sim_raw > 0 nhưng thiếu closest_question (như ảnh chụp 50% trước đó) -> giữ 50% và gắn đúng câu gần nhất
    with patch.object(nm, "q", side_effect=[core_cands, live_cands, draft_cands]):
        fb50 = nm.resolve_nearest_question(
            object(),
            {"draft_id": 99, "question": "Liệt kê các đơn hàng có khoản hoàn tiền lớn hơn 500."},
            {"similarity": 0.50},
        )
    assert fb50["similarity_pct"] == 50.0
    assert fb50["nearest_question"]["id"] == "Q01"

    # Khi conn giả lập không phải Connection thật (ném AttributeError trong q) -> không crash
    res_safe = nm.resolve_nearest_question(
        object(),
        {"draft_id": 99, "question": "Truy vấn bất kỳ"},
        {"similarity": 0.25, "nearest_id": "SRC-9"},
    )
    assert res_safe["nearest_id"] == "SRC-9" and res_safe["nearest_question"] is None


def test_build_stage_ladder_all_steps_and_terminal_statuses():
    assert nm.build_stage_ladder(5, "approved", {"is_running": False, "samples_total": 3}) == {
        "progress_pct": 100,
        "detail_message": nm.build_stage_ladder(5, "approved", {"is_running": False, "samples_total": 3})["detail_message"],
    }
    assert nm.build_stage_ladder(5, "needs_human", {"is_running": False})["progress_pct"] == 100
    assert nm.build_stage_ladder(5, "rejected", {"is_running": False})["progress_pct"] == 100

    s1 = nm.build_stage_ladder(1, "pending", {"is_running": True})
    assert s1["progress_pct"] == 16 and "Model sinh đề" in s1["detail_message"] and "Model A" not in s1["detail_message"]

    s2 = nm.build_stage_ladder(2, "pending", {"is_running": True})
    assert s2["progress_pct"] == 32 and "Validator" in s2["detail_message"]

    s3 = nm.build_stage_ladder(3, "reviewing", {"is_running": True, "samples_done": 1, "samples_total": 3, "active_sample": 2, "repair_round": 1})
    assert 45 < s3["progress_pct"] < 70 and "Model duyệt đề" in s3["detail_message"] and "Mẫu 2/3" in s3["detail_message"] and "vòng 1/2" in s3["detail_message"] and "Model B" not in s3["detail_message"]

    s4 = nm.build_stage_ladder(4, "reviewing", {"is_running": True, "samples_done": 3, "samples_total": 3})
    assert s4["progress_pct"] == 78 and "3/3" in s4["detail_message"]

    s5 = nm.build_stage_ladder(5, "reviewing", {"is_running": True})
    assert s5["progress_pct"] == 92 and "Kiểm toán" in s5["detail_message"]

    for msg in (s1["detail_message"], s2["detail_message"], s3["detail_message"], s4["detail_message"]):
        for jargon in ("Blueprint JSON", "TF-IDF", "cây cú pháp AST", "mã băm"):
            assert jargon not in msg
