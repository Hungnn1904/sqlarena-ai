"""Unit tests cho `backend/app/services/questions.py` (schema world, truy vấn ngân hàng đề, retire/restore, set_source & tạo thủ công)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import text  # noqa: F401 — giữ `text` trong __globals__ cho hàm giả q1

from app.errors import ApiError
from app.services import questions


def test_dataset_schema_and_admin_list_detail_cover_all_filters():
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            questions.dataset_schema(object())
        assert e_nf.value.status == 404

    world_row = {
        "name": "enterprise",
        "dataset_version": 2,
        "fk_relations": [
            {"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]}
        ],
        "schema_description": {
            "tables": [
                {
                    "table": "employees",
                    "primary_key": ["employee_id"],
                    "columns": [
                        {"name": "employee_id", "postgres_type": "integer", "nullable": False},
                        {"name": "department_id", "postgres_type": "integer", "nullable": True},
                    ],
                }
            ]
        },
    }
    with patch.object(questions, "q1", return_value=world_row):
        ds = questions.dataset_schema(object())
    assert ds["name"] == "enterprise"
    assert ds["tables"][0]["columns"][0]["pk"] is True
    assert ds["tables"][0]["columns"][1]["references"] == "departments.department_id"

    # admin_list với đủ filter unassigned_only, has_reports=True/False, status, difficulty, skill_id, search
    conn = MagicMock()
    conn.execute.return_value.scalar.side_effect = [True, False]
    sample_q_row = {
        "question_id": 10, "title": "Đếm nhân sự", "difficulty": 1, "skill_ids": [1],
        "tables_used": ["employees"], "status": "ready", "is_source": False, "is_flagged": False,
        "pass_rate": 0.8, "source_draft_id": 5, "created_at": "t", "retired_at": None,
        "job_id": 2, "job_topic": "Nhân sự", "blueprint_domain": "HR",
        "weekly_set_id": 3, "weekly_position": 1, "group_ids": [7],
    }
    def _q1_count_one(*_a, **_kw):
        return {"n": 1}

    def _q1_count_zero(*_a, **_kw):
        return {"n": 0}

    with (
        patch("app.services.feedback._ensure_tables"),
        patch("app.services.feedback.attach_admin_feedback_counts", side_effect=lambda _c, items: items),
        patch.object(questions, "q1", _q1_count_one),
        patch.object(questions, "q", side_effect=[[sample_q_row], [{"skill_id": 1, "code": "S1", "name": "SELECT"}]]),
    ):
        listed = questions.admin_list(
            conn, status="ready", difficulty=1, skill_id=1, search=r"SQL1 100% \ok",
            page=1, size=20, unassigned_only=True, has_reports=True,
        )
    assert listed["total"] == 1
    assert listed["items"][0]["in_published_set"] is True
    assert listed["items"][0]["skill_codes"] == ["S1"]

    with (
        patch("app.services.feedback._ensure_tables"),
        patch("app.services.feedback.attach_admin_feedback_counts", side_effect=lambda _c, items: items),
        patch.object(questions, "q1", _q1_count_zero),
        patch.object(questions, "q", side_effect=[[], []]),
    ):
        listed2 = questions.admin_list(conn, None, None, None, None, 1, 20, unassigned_only=False, has_reports=False)
    assert listed2["items"] == []

    # admin_detail: 404 & thành công
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_det_nf:
            questions.admin_detail(object(), 404)
        assert e_det_nf.value.status == 404

    with (
        patch.object(questions, "q1", side_effect=[dict(sample_q_row), {"set_id": 3, "position": 1, "is_voided": False, "set_status": "published"}]),
        patch.object(questions, "q", side_effect=[[{"test_id": 1, "dataset_ref": "enterprise/base"}], [{"skill_id": 1, "code": "S1", "name": "SELECT"}]]),
        patch("app.services.feedback.question_feedback_detail", return_value={"open_reports": 0}),
    ):
        det = questions.admin_detail(object(), 10)
    assert det["source_type"] == "ai_generated" and det["feedback"] == {"open_reports": 0}


def test_retire_restore_set_source_and_create_manual():
    admin = {"user_id": 1, "role": "admin"}

    # retire: 404, 409 already retired, nhánh có sẵn source_draft_id, và nhánh seed tự sinh draft rejected
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_ret_nf:
            questions.retire(object(), admin, 10, "lỗi")
        assert e_ret_nf.value.status == 404

    with patch.object(questions, "q1", return_value={"status": "retired"}):
        with pytest.raises(ApiError) as e_ret_st:
            questions.retire(object(), admin, 10, "lỗi")
        assert e_ret_st.value.status == 409

    with (
        patch.object(questions, "q1", return_value={"question_id": 10, "status": "ready", "source_draft_id": 44}),
        patch.object(questions, "ex", return_value=1),
        patch.object(questions.weekly, "on_question_retired", return_value="removed_from_published_set"),
        patch.object(questions.audit, "log"),
        patch.object(questions, "admin_detail", return_value={"question_id": 10, "status": "retired"}),
    ):
        ret1 = questions.retire(object(), admin, 10, "sai đáp án")
    assert ret1["weekly_effect"] == "removed_from_published_set"

    seed_qrow = {
        "question_id": 11, "world_id": 1, "title": "Seed Q", "question": "Liệt kê nhân viên",
        "reference_sql": "SELECT employee_id FROM employees", "compare_mode": "unordered",
        "difficulty": 1, "skill_ids": [1], "tables_used": [], "schema_text": "",
        "status": "ready", "source_draft_id": None,
    }
    world_meta = {
        "schema_description": {"tables": [{"table": "employees"}]},
        "fk_relations": [],
        "business_rules": {"rules": ["R1"]},
    }
    with (
        patch.object(questions, "q1", side_effect=[seed_qrow, world_meta, {"draft_id": 88}]),
        patch.object(questions, "ex", return_value=1),
        patch.object(questions.weekly, "on_question_retired", return_value=None),
        patch.object(questions.audit, "log"),
        patch.object(questions, "admin_detail", return_value={"question_id": 11, "status": "retired"}),
    ):
        ret2 = questions.retire(object(), admin, 11, "thu hồi seed")
    assert ret2["status"] == "retired"

    # restore: 404, 409 non-retired, 409 đã dùng, 409 draft đang needs_human, và thành công
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError):
            questions.restore(object(), admin, 99, None)
    with patch.object(questions, "q1", return_value={"status": "ready", "source_draft_id": 1}):
        with pytest.raises(ApiError):
            questions.restore(object(), admin, 99, None)
    with patch.object(questions, "q1", side_effect=[{"status": "retired", "source_draft_id": 1}, {"x": 1}]):
        with pytest.raises(ApiError) as e_used:
            questions.restore(object(), admin, 99, None)
        assert e_used.value.code == "QUESTION_ALREADY_USED"
    with patch.object(questions, "q1", side_effect=[{"status": "retired", "source_draft_id": 12}, None, {"status": "needs_human"}]):
        with pytest.raises(ApiError):
            questions.restore(object(), admin, 99, None)

    with (
        patch.object(questions, "q1", side_effect=[{"status": "retired", "source_draft_id": 12}, None, {"status": "rejected"}]),
        patch.object(questions, "ex", return_value=1),
        patch.object(questions.audit, "log"),
        patch.object(questions, "admin_detail", return_value={"question_id": 99, "status": "ready"}),
    ):
        restored = questions.restore(object(), admin, 99, "Khôi phục")
    assert restored["status"] == "ready"

    # set_source: 404 vs thành công
    with patch.object(questions, "ex", return_value=0):
        with pytest.raises(ApiError) as e_src_nf:
            questions.set_source(object(), admin, 99, True)
        assert e_src_nf.value.status == 404

    with (
        patch.object(questions, "ex", return_value=1),
        patch.object(questions.audit, "log"),
        patch.object(questions, "admin_detail", return_value={"question_id": 99, "is_source": True}),
    ):
        assert questions.set_source(object(), admin, 99, True)["is_source"] is True

    # create_manual: thiếu world, skill_ids sai, lỗi SQL, 0 dòng, và tạo thành công
    payload = {
        "title": " Câu thủ công ",
        "question": " Liệt kê nhân viên ",
        "reference_sql": "SELECT employee_id FROM employees ORDER BY employee_id",
        "difficulty": 1,
        "skill_ids": [1],
    }
    with patch.object(questions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_no_w:
            questions.create_manual(object(), admin, payload)
        assert e_no_w.value.status == 404

    w_manual = {"world_id": 1, "dataset_version": 2, "schema_description": {"tables": [{"table": "employees"}]}}
    with patch.object(questions, "q1", return_value=w_manual), patch.object(questions, "q", return_value=[{"skill_id": 1, "code": "S1", "name": "SELECT"}]):
        with pytest.raises(ApiError) as e_bad_sk:
            questions.create_manual(object(), admin, {**payload, "skill_ids": [999]})
        assert e_bad_sk.value.status == 400

    with (
        patch.object(questions, "q1", return_value=w_manual),
        patch.object(questions, "q", return_value=[{"skill_id": 1, "code": "S1", "name": "SELECT"}]),
        patch.object(questions.submissions, "guard_select", side_effect=ValueError("DDL blocked")),
    ):
        with pytest.raises(ApiError) as e_bad_sql:
            questions.create_manual(object(), admin, payload)
        assert e_bad_sql.value.status == 400

    with (
        patch.object(questions, "q1", return_value=w_manual),
        patch.object(questions, "q", return_value=[{"skill_id": 1, "code": "S1", "name": "SELECT"}]),
        patch.object(questions.submissions, "guard_select", return_value=payload["reference_sql"]),
        patch.object(questions.submissions, "execute_sandbox_sql", return_value={"columns": ["employee_id"], "rows": [], "row_count": 0}),
    ):
        with pytest.raises(ApiError) as e_empty_sql:
            questions.create_manual(object(), admin, payload)
        assert e_empty_sql.value.status == 400

    with (
        patch.object(questions, "q1", side_effect=[w_manual, {"question_id": 301}]),
        patch.object(questions, "q", return_value=[{"skill_id": 1, "code": "S1", "name": "SELECT"}]),
        patch.object(questions.submissions, "guard_select", return_value=payload["reference_sql"]),
        patch.object(
            questions.submissions,
            "execute_sandbox_sql",
            return_value={"columns": ["employee_id"], "rows": [{"employee_id": 1}], "row_count": 1},
        ),
        patch.object(questions, "ex", return_value=1),
        patch.object(questions.audit, "log"),
    ):
        manual = questions.create_manual(object(), admin, payload)
    assert manual == {
        "question_id": 301,
        "title": "Câu thủ công",
        "difficulty": 1,
        "status": "ready",
        "output_columns": ["employee_id"],
        "row_count": 1,
    }
