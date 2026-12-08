"""Unit tests cho `backend/app/services/submissions.py` (sandbox read-only, chuẩn hóa kiểu, chấm điểm, AI Coach & xếp hạng)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psycopg
import pytest

from app.errors import ApiError
from app.services import submissions


class _DummyCustomObj:
    def __str__(self) -> str:
        return "custom-val"


def _make_fake_enterprise_conn(columns: list[str], rows: list[dict], plan_payload=None):
    cur = MagicMock()
    cur.description = [SimpleNamespace(name=c) for c in columns]
    cur.fetchmany.return_value = rows
    cur.fetchone.return_value = plan_payload

    @contextmanager
    def _cur_ctx():
        yield cur

    @contextmanager
    def _tx_ctx():
        yield None

    econn = MagicMock()
    econn.cursor = _cur_ctx
    econn.transaction = _tx_ctx

    @contextmanager
    def _conn_ctx():
        yield econn

    return _conn_ctx, cur


def test_enterprise_connection_candidates_and_failover(monkeypatch):
    for key in ("ENTERPRISE_DB_HOST", "ENTERPRISE_DB_PORT", "ENTERPRISE_DB_NAME", "ENTERPRISE_DB_USER", "ENTERPRISE_DB_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    fake_settings = SimpleNamespace(
        enterprise_db_host="localhost",
        enterprise_db_port=5432,
        enterprise_db_name="enterprise",
        enterprise_db_user="ro_user",
        enterprise_db_password="secret",
        catalog_db_user="cat_user",
        catalog_db_password="cat_pw",
        catalog_db_host="localhost",
        catalog_db_port=5432,
        catalog_db_name="catalog",
        database_url="postgresql+psycopg://app_user:app_pw@localhost:5432/sqlarena",
    )
    with patch.object(submissions, "get_settings", return_value=fake_settings):
        cands = submissions._enterprise_candidates()
    users = {c["user"] for c in cands}
    assert {"ro_user", "sqlarena_ai_ro", "cat_user", "app_user", "postgres"} <= users

    empty_user_settings = SimpleNamespace(**{**fake_settings.__dict__, "enterprise_db_user": "", "database_url": "http://[::1"})
    with patch.object(submissions, "get_settings", return_value=empty_user_settings):
        assert submissions._enterprise_candidates()

    # Thử ứng viên đầu lỗi OperationalError, ứng viên 2 thành công; và trường hợp tất cả cùng lỗi
    ok_conn = MagicMock()
    with (
        patch.object(submissions, "_enterprise_candidates", return_value=[{"u": 1}, {"u": 2}]),
        patch.object(submissions.psycopg, "connect", side_effect=[psycopg.OperationalError("fail 1"), ok_conn]),
    ):
        with submissions.enterprise_connection() as c:
            assert c is ok_conn

    with (
        patch.object(submissions, "_enterprise_candidates", return_value=[{"u": 1}]),
        patch.object(submissions.psycopg, "connect", side_effect=psycopg.OperationalError("all down")),
    ):
        with pytest.raises(psycopg.OperationalError):
            with submissions.enterprise_connection():
                pass


def test_canonical_formatting_json_value_and_sql_guard_edges():
    assert submissions._format_decimal(Decimal("NaN")) == "NaN"
    assert submissions._format_decimal(Decimal("0.00")) == "0"
    assert submissions.json_value(float("nan")) == "NaN"
    assert submissions.json_value(float("inf")) == "Infinity"
    assert submissions.json_value(timedelta(0)) == "0"
    assert submissions.json_value(timedelta(seconds=45)) == "45"
    assert submissions.json_value(date(2026, 12, 2)) == "2026-12-02"
    assert submissions.json_value(b"\xab\xcd") == "abcd"
    assert submissions.json_value([1, Decimal("2.0")]) == [1, "2"]
    assert submissions.json_value({"k": 1}) == {"k": 1}
    assert submissions.json_value(_DummyCustomObj()) == "custom-val"

    assert submissions._canonical_cell(None) is None
    assert submissions._canonical_cell(True) is True
    assert submissions._canonical_cell("00125") == "00125"
    assert submissions._canonical_cell("0912345678") == "0912345678"
    assert submissions._canonical_cell(120) == "120"
    assert submissions._canonical_cell(Decimal("120.00")) == "120"
    assert submissions._canonical_cell(120.0) == "120"
    assert submissions._canonical_cell([1, "2.0"]) == ["1", "2"]
    assert submissions._canonical_cell({"b": 1, "a": 2.0}) == {"a": "2", "b": "1"}
    assert submissions._canonical_cell("abc") == "abc"

    sql = "SELECT 'it''s --ok' AS a, \"col\"\"/*x*/\" AS b -- real comment\n/* block */ FROM employees; -- tail"
    cleaned = submissions.guard_select(sql)
    assert "'it''s --ok'" in cleaned and '"col""/*x*/"' in cleaned
    assert "real comment" not in cleaned and not cleaned.endswith(";")

    with pytest.raises(ValueError, match="chưa được đóng"):
        submissions.guard_select("SELECT 1 /* unclosed comment")

    for bad_sql in (
        "",
        "   -- only comment",
        "SELECT 1; SELECT 2",
        "SHOW ALL",
        "INSERT INTO employees VALUES (1)",
        "WITH t AS (SELECT 1) DROP TABLE employees",
        "SELECT 1; COPY employees TO STDOUT",
    ):
        with pytest.raises(ValueError):
            submissions.guard_select(bad_sql)


def test_execute_sandbox_sql_compare_diagnose_and_plan_walk():
    conn_ctx, _ = _make_fake_enterprise_conn(["id"], [{"id": 1}, {"id": 2}])
    with patch.object(submissions, "enterprise_connection", conn_ctx):
        res = submissions.execute_sandbox_sql("SELECT id FROM employees")
    assert res == {"columns": ["id"], "rows": [{"id": 1}, {"id": 2}], "row_count": 2}

    over_ctx, _ = _make_fake_enterprise_conn(["id"], [{"id": i} for i in range(5)], None)
    with patch.object(submissions, "enterprise_connection", over_ctx), patch.object(submissions, "MAX_RESULT_ROWS", 3):
        with pytest.raises(ValueError, match="vượt quá giới hạn"):
            submissions.execute_sandbox_sql("SELECT id FROM employees")

    assert submissions._normalize_expected_rows({"columns": ["id"], "rows": []}) == []
    assert submissions._normalize_expected_rows({"columns": ["id"], "rows": [{"id": 1}]}) == [{"id": 1}]

    expected = {
        "columns": ["emp_id", "total"],
        "rows": [[1, Decimal("100.00")], [2, Decimal("250.5")]],
        "row_count": 2,
        "compare_mode": "ordered",
    }
    actual_ok = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 100}, {"emp_id": 2, "total": 250.5}], "row_count": 2}
    assert submissions.compare_result(actual_ok, expected, "ordered") is True
    assert submissions.compare_result({"columns": ["wrong"], "rows": []}, expected, "ordered") is False

    assert submissions.diagnose_mismatch({"columns": ["id"], "rows": []}, expected)["reason_code"] == "COLUMN_MISMATCH"
    assert submissions.diagnose_mismatch({"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 100}], "row_count": 1}, expected)["reason_code"] == "ROW_COUNT_DIFF"
    act_ord = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 2, "total": 250.5}, {"emp_id": 1, "total": 100}], "row_count": 2}
    assert submissions.diagnose_mismatch(act_ord, expected, "ordered")["reason_code"] == "ORDER_MISMATCH"
    act_val = {"columns": ["emp_id", "total"], "rows": [{"emp_id": 1, "total": 999}, {"emp_id": 2, "total": 250.5}], "row_count": 2}
    assert submissions.diagnose_mismatch(act_val, expected, "ordered")["reason_code"] == "VALUE_MISMATCH"

    nodes, warnings = [], []
    plan = {"Node Type": "Sort", "Plans": [{"Node Type": "Seq Scan", "Relation Name": "orders", "Actual Rows": 500}]}
    submissions._walk_plan_nodes(plan, nodes, warnings)
    assert len(nodes) == 2 and len(warnings) == 1


def test_resolve_question_id_explain_submissions_and_ai_coach_modes():
    assert submissions._resolve_question_id(object(), 15) == 15
    assert submissions._resolve_question_id(object(), " 25 ") == 25
    with patch.object(submissions, "q1", return_value={"question_id": 6}):
        assert submissions._resolve_question_id(object(), "ENT-006") == 6
    with patch.object(submissions, "q1", side_effect=[None, {"question_id": 9}]):
        assert submissions._resolve_question_id(object(), "SQL01") == 9
    with patch.object(submissions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            submissions._resolve_question_id(object(), "UNKNOWN_CODE")
        assert e_nf.value.status == 404

    with patch.object(submissions, "q1", return_value=None):
        with pytest.raises(ApiError):
            submissions._require_published_question(object(), 10)
    with patch.object(submissions, "q1", return_value={"question_id": 10}):
        assert submissions._require_published_question(object(), 10) == {"question_id": 10}

    q_pub = {
        "question_id": 10, "title": "Thống kê lương", "question": "Tính TỔNG lương nhân viên",
        "difficulty": 2, "skill_ids": [2, 5], "tables_used": ["employees", "departments"],
        "compare_mode": "ORDER_SENSITIVE", "active_set_id": 3,
    }

    # explain_query: SQL vi phạm guard -> 400, lỗi DB -> 400, thành công -> trả plan_nodes
    with patch.object(submissions, "_require_published_question", return_value=q_pub):
        with pytest.raises(ApiError) as e_exp_guard:
            submissions.explain_query(object(), 10, "DELETE FROM employees")
        assert e_exp_guard.value.status == 400

    plan_json = json.dumps([{"Planning Time": 0.4, "Execution Time": 1.2, "Plan": {"Node Type": "Seq Scan", "Relation Name": "employees", "Actual Rows": 200, "Total Cost": 12.5}}])
    exp_ctx, _ = _make_fake_enterprise_conn([], [], {"QUERY PLAN": plan_json})
    with patch.object(submissions, "_require_published_question", return_value=q_pub), patch.object(submissions, "enterprise_connection", exp_ctx):
        explained = submissions.explain_query(object(), 10, "SELECT employee_id FROM employees")
    assert explained["total_cost"] == 12.5 and len(explained["warnings"]) == 1

    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "enterprise_connection", side_effect=RuntimeError("db down")),
    ):
        with pytest.raises(ApiError) as e_exp_db:
            submissions.explain_query(object(), 10, "SELECT 1")
        assert e_exp_db.value.status == 400

    # question_submissions
    with patch.object(submissions, "_require_published_question", return_value=q_pub):
        assert submissions.question_submissions(object(), None, 10) == {"items": []}
    with patch.object(submissions, "_require_published_question", return_value=q_pub), patch.object(submissions, "q", return_value=[{"submission_id": 1}]):
        assert len(submissions.question_submissions(object(), 2, 10)["items"]) == 1

    # ai_coach_assist: autofix, nl2sql, interview (3 nhánh skill/tables), và review (cả lỗi lẫn sạch)
    tc_json = {"expected_result": json.dumps({"columns": ["department_id", "total_salary"]})}
    with patch.object(submissions, "_require_published_question", return_value=q_pub), patch.object(submissions, "q1", return_value=tc_json):
        assert submissions.ai_coach_assist(object(), 10, "SELECT *", mode="autofix")["mode"] == "autofix"
        assert submissions.ai_coach_assist(object(), 10, "SELECT *", mode="nl2sql", prompt="Lấy tổng")["mode"] == "nl2sql"
        assert "50 triệu" in submissions.ai_coach_assist(object(), 10, "SELECT 1", mode="interview")["interview_q"]

        rev_bad = submissions.ai_coach_assist(object(), 10, "SELECT * FROM employees", mode="review")
        assert rev_bad["clean_score"] < 88
        rev_clean = submissions.ai_coach_assist(
            object(), 10, "WITH x AS (SELECT 1) SELECT department_id FROM employees JOIN departments USING (department_id) ORDER BY department_id", mode="review"
        )
        assert rev_clean["clean_score"] == 88

    q_join = {**q_pub, "skill_ids": [3], "tables_used": ["employees", "departments"]}
    q_single = {**q_pub, "skill_ids": [1], "tables_used": ["employees"], "compare_mode": "unordered"}
    with patch.object(submissions, "_require_published_question", return_value=q_join), patch.object(submissions, "q1", return_value=tc_json):
        assert "fan-out" in submissions.ai_coach_assist(object(), 10, "SELECT 1", mode="interview")["interview_q"]
    with patch.object(submissions, "_require_published_question", return_value=q_single), patch.object(submissions, "q1", return_value=tc_json):
        assert "Covering Index" in submissions.ai_coach_assist(object(), 10, "SELECT 1", mode="interview")["interview_answer"]


def test_run_submit_progress_and_leaderboards():
    q_pub = {
        "question_id": 10, "title": "Q10", "question": "Đếm", "difficulty": 1,
        "skill_ids": [1], "tables_used": ["employees"], "compare_mode": "ordered", "active_set_id": 3,
    }

    # run_query: thành công & lỗi
    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "execute_sandbox_sql", return_value={"columns": ["id"], "rows": [{"id": 1}], "row_count": 1}),
    ):
        ran = submissions.run_query(object(), 2, 10, "SELECT id FROM employees")
    assert ran["passed_policy"] is True and ran["saved"] is False

    with patch.object(submissions, "_require_published_question", return_value=q_pub):
        with pytest.raises(ApiError) as e_run_bad:
            submissions.run_query(object(), 2, 10, "DROP TABLE employees")
        assert e_run_bad.value.status == 400

    # submit_query: thiếu test_cases (409), vi phạm guard (400), >=3 test cases, <3 test cases (2 tcs), và lỗi runtime (ERR)
    with patch.object(submissions, "_require_published_question", return_value=q_pub), patch.object(submissions, "q", return_value=[]):
        with pytest.raises(ApiError) as e_no_tc:
            submissions.submit_query(object(), 2, 10, "SELECT 1")
        assert e_no_tc.value.code == "MISSING_TEST_CASES"

    base_exp = {"columns": ["id"], "rows": [[1], [2]], "row_count": 2, "compare_mode": "ordered"}
    two_tcs = [
        {"test_id": 1, "dataset_ref": "enterprise/base", "type": "standard", "expected_result": json.dumps(base_exp), "is_hidden": False},
        {"test_id": 2, "dataset_ref": "enterprise/edge", "type": "edge", "expected_result": base_exp, "is_hidden": True},
    ]
    with patch.object(submissions, "_require_published_question", return_value=q_pub), patch.object(submissions, "q", return_value=two_tcs):
        with pytest.raises(ApiError) as e_sub_guard:
            submissions.submit_query(object(), 2, 10, "DELETE FROM employees")
        assert e_sub_guard.value.status == 400

    # < 3 test cases (2 tcs -> sinh 3 bước kiểm tra + extra_tc thứ 4): AC & WA
    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "q", return_value=two_tcs),
        patch.object(submissions, "execute_sandbox_sql", return_value={"columns": ["id"], "rows": [{"id": 1}, {"id": 2}], "row_count": 2}),
        patch.object(submissions, "q1", return_value={"submission_id": 101, "submitted_at": "t"}),
        patch.object(submissions, "ex", return_value=1),
    ):
        ac_res = submissions.submit_query(object(), 2, 10, "SELECT id FROM employees ORDER BY id")
    assert ac_res["verdict"] == "AC" and ac_res["total_tests"] == 4

    with (
        patch.object(submissions, "_require_published_question", return_value={**q_pub, "compare_mode": "unordered"}),
        patch.object(submissions, "q", return_value=two_tcs),
        patch.object(submissions, "execute_sandbox_sql", return_value={"columns": ["wrong"], "rows": [{"wrong": 9}], "row_count": 1}),
        patch.object(submissions, "q1", return_value={"submission_id": 102, "submitted_at": "t"}),
        patch.object(submissions, "ex", return_value=1),
    ):
        wa_res = submissions.submit_query(object(), 2, 10, "SELECT wrong FROM employees")
    assert wa_res["verdict"] == "WA" and wa_res["passed"] is False

    # >= 3 test cases & lỗi thực thi SQL (ERR)
    three_tcs = two_tcs + [{"test_id": 3, "dataset_ref": "enterprise/nulls", "type": "edge", "expected_result": base_exp, "is_hidden": True}]
    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "q", return_value=three_tcs),
        patch.object(submissions, "execute_sandbox_sql", return_value={"columns": ["id"], "rows": [{"id": 2}, {"id": 1}], "row_count": 2}),
        patch.object(submissions, "q1", return_value={"submission_id": 103, "submitted_at": "t"}),
        patch.object(submissions, "ex", return_value=1),
    ):
        wa3 = submissions.submit_query(object(), 2, 10, "SELECT id FROM employees")
    assert wa3["verdict"] == "WA" and wa3["total_tests"] == 3

    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "q", return_value=two_tcs),
        patch.object(submissions, "execute_sandbox_sql", side_effect=RuntimeError("division by zero")),
        patch.object(submissions, "q1", return_value={"submission_id": 104, "submitted_at": "t"}),
        patch.object(submissions, "ex", return_value=1),
    ):
        err_res = submissions.submit_query(object(), 2, 10, "SELECT 1/0")
    assert err_res["verdict"] == "ERR" and err_res["submission_status"] == "error"

    # user_progress, weekly_leaderboard, monthly_leaderboard
    skills_prog = [{"skill_id": 1, "code": "S1", "name": "SELECT", "category": "Core", "total_questions": 4, "passed_questions": 3}]
    totals_row = {"total_submissions": 8, "passed_submissions": 7, "solved_questions": 6, "attempted_questions": 6}
    xp_row = {"base_xp": 2100, "fastest_ms": 9}
    with (
        patch.object(submissions, "q1", side_effect=[{"set_id": 3, "title": "W1", "week_start": "2026-05-04"}, totals_row, xp_row]),
        patch.object(submissions, "q", side_effect=[skills_prog, [{"submission_id": 1}]]),
    ):
        prog = submissions.user_progress(object(), 2)
    assert prog["career"]["level"] == 5 and all(b["unlocked"] for b in prog["career"]["badges"])

    with patch.object(submissions, "q1", return_value=None):
        with pytest.raises(ApiError) as e_wlb:
            submissions.weekly_leaderboard(object(), None)
        assert e_wlb.value.status == 404

    with (
        patch.object(submissions, "q1", side_effect=[{"set_id": 3, "title": "W1"}, {"n": 10}]),
        patch.object(submissions, "q", return_value=[{"rank": 1, "username": "sv1"}]),
    ):
        wlb = submissions.weekly_leaderboard(object(), set_id=3)
    assert wlb["total_questions"] == 10 and len(wlb["items"]) == 1

    with pytest.raises(ApiError) as e_mlb:
        submissions.monthly_leaderboard(object(), year=2026, month=13)
    assert e_mlb.value.status == 400

    with (
        patch.object(submissions, "q1", return_value={"n": 20}),
        patch.object(submissions, "q", return_value=[{"rank": 1, "username": "sv1"}]),
    ):
        mlb = submissions.monthly_leaderboard(object(), year=2026, month=12)
    assert mlb["period"] == {"year": 2026, "month": 12} and mlb["total_questions"] == 20

    # ai_coach_assist: ưu tiên câu trả lời trực tiếp từ apithat.dev khi có khóa active, và tự fallback xuống local khi lỗi
    with (
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "q1", return_value={"expected_result": {"columns": ["id"]}}),
        patch.object(
            submissions.eng,
            "call_ai_coach_gateway",
            return_value={
                "question_id": 10,
                "mode": "review",
                "headline": "🤖 AI Code Review · Điểm Clean SQL: 96/100",
                "clean_score": 96,
                "insights": ["Tối ưu chuẩn PostgreSQL 17"],
                "suggested_sql": "SELECT id FROM employees ORDER BY id ASC;",
                "interview_q": None,
                "interview_answer": None,
                "model_used": "gpt-6.1-terra",
            },
        ),
    ):
        coach_live = submissions.ai_coach_assist(object(), 10, "SELECT id FROM employees", mode="review")
    assert coach_live["model_used"] == "gpt-6.1-terra" and coach_live["clean_score"] == 96

    # Khi conn=None (gọi từ router): mở transaction ngắn chỉ để đọc metadata rồi đóng ngay trước khi gọi LLM
    from contextlib import nullcontext
    with (
        patch.object(submissions, "begin", lambda: nullcontext(object())),
        patch.object(submissions, "_require_published_question", return_value=q_pub),
        patch.object(submissions, "q1", return_value={"expected_result": {"columns": ["id"]}}),
        patch.object(submissions.eng, "call_ai_coach_gateway", return_value=None),
    ):
        coach_short_tx = submissions.ai_coach_assist(None, 10, "SELECT id FROM employees", mode="review")
    assert coach_short_tx["mode"] == "review" and coach_short_tx["clean_score"] >= 45
