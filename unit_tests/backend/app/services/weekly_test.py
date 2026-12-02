"""Unit tests cho `backend/app/services/weekly.py` (vòng đời bộ đề tuần draft/published/closed & giao diện người học)."""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import weekly


def _sample_set(**overrides) -> dict:
    base = {
        "set_id": 7,
        "title": "Bộ đề tuần 01",
        "week_start": date(2026, 5, 4),
        "status": "draft",
        "published_at": None,
        "closed_at": None,
    }
    return {**base, **overrides}


def test_test_problems_view_get_and_list_sets():
    with patch.object(
        weekly,
        "q",
        return_value=[
            {"question_id": 1, "missing": True, "stale": False},
            {"question_id": 2, "missing": False, "stale": True},
        ],
    ):
        assert weekly._test_problems(object(), [1, 2]) == {
            "missing_test_cases": [1],
            "stale_dataset_version": [2],
        }

    with patch.object(weekly, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            weekly.get(object(), 404)
        assert e_nf.value.status == 404
        with pytest.raises(ApiError) as e_lk:
            weekly._lock_set(object(), 404)
        assert e_lk.value.status == 404
    with patch.object(weekly, "q1", return_value={"set_id": 7}):
        assert weekly._lock_set(object(), 7) == {"set_id": 7}

    items = [
        {"position": 1, "is_voided": False, "question_id": 10, "title": "Q10", "difficulty": 1, "skill_ids": [1], "status": "ready", "is_flagged": True}
    ]
    with (
        patch.object(weekly, "q1", return_value=_sample_set()),
        patch.object(weekly, "q", side_effect=[items, [{"skill_id": 1, "name": "SELECT"}]]),
        patch.object(weekly.sr, "get", return_value={"1": 2, "2": 1, "3": 0}),
    ):
        v = weekly.get(object(), 7)
    assert v["deficits_by_difficulty"] == {"1": 1, "2": 1}
    assert len(v["warnings"]) == 2

    with (
        patch.object(weekly, "q1", return_value={"n": 1}),
        patch.object(weekly, "q", return_value=[{"set_id": 7, "question_count": 5}]),
    ):
        assert weekly.list_sets(object(), status="published", page=1, size=10)["total"] == 1


def test_pick_enqueue_supplemental_and_create_weekly_set():
    admin = {"user_id": 1, "role": "admin"}

    # _pick xoay vòng theo kỹ năng chính
    cand_rows = [
        {"question_id": 1, "skill_ids": [10]},
        {"question_id": 2, "skill_ids": [10]},
        {"question_id": 3, "skill_ids": [20]},
    ]
    with patch.object(weekly, "q", return_value=cand_rows):
        assert weekly._pick(object(), 1, 2) == [1, 3]

    # _enqueue_supplemental: 1 thành công, 1 lỗi 429, 1 lỗi 400 khác
    with (
        patch.object(weekly, "q", return_value=[{"skill_id": 1}]),
        patch.object(
            weekly.jobs,
            "create",
            side_effect=[
                ({"job_id": 55}, True),
                ApiError(429, "LLM_BUDGET_EXCEEDED", "hết trần"),
                ApiError(400, "BAD", "lỗi rules"),
            ],
        ),
    ):
        jids, warns = weekly._enqueue_supplemental(object(), admin, {1: 2, 2: 3, 3: 1})
    assert jids == [55]
    assert len(warns) == 2 and "vượt trần ngân sách" in warns[0]

    # create: trùng week_start -> 409, và tạo bộ mới khi có thiếu hụt
    with patch.object(weekly, "q1", return_value={"x": 1}):
        with pytest.raises(ApiError) as e_dup_w:
            weekly.create(object(), admin, date(2026, 5, 4), None)
        assert e_dup_w.value.code == "WEEK_ALREADY_HAS_SET"

    with (
        patch.object(weekly, "q1", side_effect=[None, _sample_set()]),
        patch.object(weekly, "_target", return_value={1: 2, 2: 0, 3: 0}),
        patch.object(weekly, "_pick", side_effect=[[10], [], []]),
        patch.object(weekly, "ex", return_value=1),
        patch.object(weekly, "_enqueue_supplemental", return_value=([91], [])),
        patch.object(weekly.audit, "log"),
        patch.object(weekly, "_view", side_effect=lambda _c, s, warnings=None, job_ids=None: {"set_id": s["set_id"], "warnings": warnings, "jobs": job_ids}),
    ):
        created = weekly.create(object(), admin, date(2026, 5, 4), None)
    assert created["jobs"] == [91] and "Thiếu đề READY" in created["warnings"][0]


def test_replace_items_remove_item_publish_close_and_retire():
    admin = {"user_id": 1, "role": "admin"}

    # replace_items: chặn non-draft, trùng ID, mọi loại lỗi điều kiện câu hỏi, và thành công
    with patch.object(weekly, "_lock_set", return_value=_sample_set(status="published")):
        with pytest.raises(ApiError):
            weekly.replace_items(object(), admin, 7, [1])

    with patch.object(weekly, "_lock_set", return_value=_sample_set()):
        with pytest.raises(ApiError) as e_dup:
            weekly.replace_items(object(), admin, 7, [1, 1])
        assert e_dup.value.status == 400

    q_rows = [
        {"question_id": 2, "status": "retired", "is_flagged": False, "in_set": None},
        {"question_id": 3, "status": "ready", "is_flagged": True, "in_set": None},
        {"question_id": 4, "status": "ready", "is_flagged": False, "in_set": 99},
        {"question_id": 5, "status": "ready", "is_flagged": False, "in_set": None},
    ]
    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set()),
        patch.object(weekly, "q", return_value=q_rows),
        patch.object(weekly, "_test_problems", return_value={"missing_test_cases": [5]}),
    ):
        with pytest.raises(ApiError) as e_prob:
            weekly.replace_items(object(), admin, 7, [1, 2, 3, 4, 5])
        assert set(e_prob.value.details.keys()) == {
            "not_found", "not_ready", "flagged", "already_in_another_set", "invalid_test_cases"
        }

    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set()),
        patch.object(weekly, "q", return_value=[{"question_id": 5, "status": "ready", "is_flagged": False, "in_set": 7}]),
        patch.object(weekly, "_test_problems", return_value={}),
        patch.object(weekly, "ex", return_value=1),
        patch.object(weekly.audit, "log"),
        patch.object(weekly, "_view", return_value={"set_id": 7}),
    ):
        assert weekly.replace_items(object(), admin, 7, [5]) == {"set_id": 7}

    # remove_item: closed -> 409, không thuộc bộ -> 404, hợp lệ -> xóa & đánh lại position
    with patch.object(weekly, "_lock_set", return_value=_sample_set(status="closed")):
        with pytest.raises(ApiError):
            weekly.remove_item(object(), admin, 7, 5)

    with patch.object(weekly, "_lock_set", return_value=_sample_set()), patch.object(weekly, "ex", return_value=0):
        with pytest.raises(ApiError) as e_rm_nf:
            weekly.remove_item(object(), admin, 7, 999)
        assert e_rm_nf.value.status == 404

    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set(status="published")),
        patch.object(weekly, "ex", return_value=1) as m_rm_ex,
        patch.object(weekly.audit, "log"),
        patch.object(weekly, "_view", return_value={"set_id": 7}),
    ):
        assert weekly.remove_item(object(), admin, 7, 5) == {"set_id": 7}
        assert m_rm_ex.call_count == 3

    # publish: non-draft, có bộ khác đang mở, bộ rỗng, câu hỏi lỗi, và thành công
    with patch.object(weekly, "_lock_set", return_value=_sample_set(status="published")):
        with pytest.raises(ApiError):
            weekly.publish(object(), admin, 7)

    with patch.object(weekly, "_lock_set", return_value=_sample_set()), patch.object(weekly, "q1", return_value={"x": 1}):
        with pytest.raises(ApiError) as e_other:
            weekly.publish(object(), admin, 7)
        assert e_other.value.code == "ANOTHER_SET_PUBLISHED"

    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set()),
        patch.object(weekly, "q1", return_value=None),
        patch.object(weekly, "_items", return_value=[]),
    ):
        with pytest.raises(ApiError) as e_emp:
            weekly.publish(object(), admin, 7)
        assert e_emp.value.code == "EMPTY_SET"

    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set()),
        patch.object(weekly, "q1", return_value=None),
        patch.object(weekly, "_items", return_value=[{"question_id": 1, "status": "ready", "is_flagged": True}]),
        patch.object(weekly, "_test_problems", return_value={}),
    ):
        with pytest.raises(ApiError) as e_unpub:
            weekly.publish(object(), admin, 7)
        assert e_unpub.value.code == "SET_NOT_PUBLISHABLE"

    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set()),
        patch.object(weekly, "q1", return_value=None),
        patch.object(weekly, "_items", return_value=[{"question_id": 1, "status": "ready", "is_flagged": False}]),
        patch.object(weekly, "_test_problems", return_value={}),
        patch.object(weekly, "ex", return_value=1),
        patch.object(weekly.audit, "log"),
        patch.object(weekly, "get", return_value={"set_id": 7, "status": "published"}),
    ):
        assert weekly.publish(object(), admin, 7)["status"] == "published"

    # close: non-published, BEFORE_CUTOFF, và đóng thành công (kèm khôi phục CLOSE_HOOKS)
    with patch.object(weekly, "_lock_set", return_value=_sample_set(status="draft")):
        with pytest.raises(ApiError):
            weekly.close(object(), admin, 7)

    future_week = date.today() + timedelta(days=30)
    with (
        patch.object(weekly, "_lock_set", return_value=_sample_set(status="published", week_start=future_week)),
        patch.object(weekly.sr, "get", return_value=True),
    ):
        with pytest.raises(ApiError) as e_cut:
            weekly.close(object(), admin, 7)
        assert e_cut.value.code == "BEFORE_CUTOFF"

    orig_hooks = list(weekly.CLOSE_HOOKS)
    try:
        weekly.CLOSE_HOOKS[:] = []
        with (
            patch.object(weekly, "_lock_set", return_value=_sample_set(status="published")),
            patch.object(weekly.sr, "get", return_value=False),
            patch.object(weekly, "ex", return_value=3),
            patch.object(weekly.audit, "log"),
            patch.object(weekly, "q1", return_value=_sample_set(status="closed")),
            patch.object(weekly, "_view", side_effect=lambda _c, _s, warnings=None: {"warnings": warnings}),
        ):
            closed_res = weekly.close(object(), admin, 7)
        assert len(closed_res["warnings"]) == 1
    finally:
        weekly.CLOSE_HOOKS[:] = orig_hooks

    # on_question_retired
    with patch.object(weekly, "q1", return_value=None):
        assert weekly.on_question_retired(object(), 100) is None
    with (
        patch.object(weekly, "q1", return_value={"set_id": 7, "status": "draft"}),
        patch.object(weekly, "ex", return_value=1),
    ):
        assert weekly.on_question_retired(object(), 100) == "removed_from_draft_set"


def test_infer_domain_and_learner_endpoints():
    assert weekly._infer_domain_and_topic(["payments"])[0] == "Tài chính & Chi phí"
    assert weekly._infer_domain_and_topic(["employees"], "Chủ đề riêng") == ("Nhân sự & Phòng ban", "Chủ đề riêng")
    assert weekly._infer_domain_and_topic(["inventory_transactions"])[0] == "Kho vận & Tồn kho"
    assert weekly._infer_domain_and_topic(["orders"])[0] == "Đơn hàng & Doanh thu"
    assert weekly._infer_domain_and_topic(["customers"])[0] == "Khách hàng (CRM)"
    assert weekly._infer_domain_and_topic(["products"])[0] == "Sản phẩm & Nhà cung cấp"

    # Nhánh rơi xuống blueprint_domain
    assert weekly._infer_domain_and_topic([], None, "Finance")[0] == "Tài chính & Chi phí"
    assert weekly._infer_domain_and_topic([], None, "Human Resources")[0] == "Nhân sự & Phòng ban"
    assert weekly._infer_domain_and_topic([], None, "Customer CRM")[0] == "Khách hàng (CRM)"
    assert weekly._infer_domain_and_topic([], None, "Product Catalog")[0] == "Sản phẩm & Nhà cung cấp"
    assert weekly._infer_domain_and_topic([], None, "Warehouse")[0] == "Kho vận & Tồn kho"
    assert weekly._infer_domain_and_topic([], None, "Sales Order")[0] == "Đơn hàng & Doanh thu"
    assert weekly._infer_domain_and_topic([], None, None) == ("Nghiệp vụ tổng hợp", "Nghiệp vụ tổng hợp")

    # current_set & learner_view
    with patch.object(weekly, "q1", return_value=None):
        with pytest.raises(ApiError) as e_cur:
            weekly.current_set(object())
        assert e_cur.value.status == 404

    pub_set = _sample_set(status="published")
    with patch.object(weekly, "q1", side_effect=[pub_set, {"n": 10}, {"n": 4}]):
        lv = weekly.learner_view(object(), user_id=2)
    assert lv["question_count"] == 10 and lv["solved_count"] == 4

    # learner_questions (solved=True & solved=False)
    lq_row = {
        "position": 1, "is_voided": False, "question_id": 10, "title": "Q10", "difficulty": 1,
        "skill_ids": [1], "tables_used": ["employees"], "source_draft_id": 5, "created_at": "t",
        "job_id": 2, "job_topic": None, "blueprint_domain": "HR", "solved": True, "attempt_count": 2,
    }
    with (
        patch.object(weekly, "current_set", return_value=pub_set),
        patch.object(weekly, "q1", return_value={"n": 1}),
        patch.object(weekly, "q", side_effect=[[lq_row], [{"skill_id": 1, "code": "S1", "name": "SELECT"}]]),
    ):
        lqs = weekly.learner_questions(object(), difficulty=1, skill_id=1, solved=True, search=r"SQL1 100%", page=1, size=20, user_id=2)
    assert lqs["total"] == 1 and lqs["items"][0]["solved"] is True

    with (
        patch.object(weekly, "current_set", return_value=pub_set),
        patch.object(weekly, "q1", return_value={"n": 0}),
        patch.object(weekly, "q", side_effect=[[], []]),
    ):
        assert weekly.learner_questions(object(), None, None, solved=False, search=None, page=1, size=20)["items"] == []

    # learner_question (404 & thành công) và learner_history
    with patch.object(weekly, "current_set", return_value=pub_set), patch.object(weekly, "q1", return_value=None):
        with pytest.raises(ApiError) as e_lq_nf:
            weekly.learner_question(object(), 999, user_id=2)
        assert e_lq_nf.value.status == 404

    detail_row = {**lq_row, "question": "Đề chi tiết", "schema_text": "employees(id)"}
    with (
        patch.object(weekly, "current_set", return_value=pub_set),
        patch.object(weekly, "q1", side_effect=[detail_row, {"cols": ["id"]}]),
        patch.object(weekly, "q", return_value=[{"skill_id": 1, "code": "S1", "name": "SELECT"}]),
        patch("app.services.feedback.learner_feedback_for_question", return_value={"my_rating": 5}),
    ):
        q_det = weekly.learner_question(object(), 10, user_id=2)
    assert q_det["output_columns"] == ["id"] and q_det["feedback"] == {"my_rating": 5}

    with (
        patch.object(weekly, "q1", return_value={"n": 1}),
        patch.object(weekly, "q", return_value=[{"set_id": 1, "question_count": 20, "voided_count": 0}]),
    ):
        hist = weekly.learner_history(object(), page=1, size=10)
    assert hist["total"] == 1 and len(hist["items"]) == 1
