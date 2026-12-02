"""Unit tests cho `backend/app/services/weekly.py` (phân loại 6 miền nghiệp vụ & gỡ câu hỏi khỏi kệ khi Retire)."""
from __future__ import annotations

from unittest.mock import patch

from app.services import weekly


def test_infer_domain_and_topic_maps_all_six_enterprise_domains():
    assert weekly._infer_domain_and_topic(["payments", "orders"])[0] == "Tài chính & Chi phí"
    assert weekly._infer_domain_and_topic(["employees", "departments"])[0] == "Nhân sự & Phòng ban"
    assert weekly._infer_domain_and_topic(["inventory_transactions"])[0] == "Kho vận & Tồn kho"
    assert weekly._infer_domain_and_topic(["orders", "order_items"])[0] == "Đơn hàng & Doanh thu"
    assert weekly._infer_domain_and_topic(["customers"])[0] == "Khách hàng (CRM)"
    assert weekly._infer_domain_and_topic(["products", "categories"])[0] == "Sản phẩm & Nhà cung cấp"

    # Rơi về blueprint_domain hoặc tổng hợp khi không có bảng
    assert weekly._infer_domain_and_topic([], None, "Finance")[0] == "Tài chính & Chi phí"
    assert weekly._infer_domain_and_topic([], None, None) == ("Nghiệp vụ tổng hợp", "Nghiệp vụ tổng hợp")


def test_on_question_retired_deletes_and_reindexes_published_or_draft_sets():
    # Chưa nằm trong kệ hoặc thuộc bộ đã closed -> None
    with patch.object(weekly, "q1", return_value=None):
        assert weekly.on_question_retired(object(), 100) is None
    with patch.object(weekly, "q1", return_value={"set_id": 1, "status": "closed"}):
        assert weekly.on_question_retired(object(), 100) is None

    # Đang nằm trong bộ published -> xóa khỏi weekly_set_items + đánh lại position 1..N
    executed_sqls: list[str] = []
    with (
        patch.object(weekly, "q1", return_value={"set_id": 7, "status": "published"}),
        patch.object(weekly, "ex", side_effect=lambda _c, sql, **_p: executed_sqls.append(sql)),
    ):
        effect = weekly.on_question_retired(object(), 158)
    assert effect == "removed_from_published_set"
    assert any("DELETE FROM live.weekly_set_items" in s for s in executed_sqls)
    assert any("row_number() OVER" in s for s in executed_sqls)
