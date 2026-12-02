"""Unit tests cho `backend/sql_run_api.py` (chuẩn hóa JSON, SELECT-only guard, helper DB & toàn bộ FastAPI routes)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, time
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import sql_run_api


class _FakeExecResult:
    def __init__(self, one=None, many=None):
        self._one = one
        self._many = many if many is not None else []

    def fetchone(self):
        return self._one

    def fetchall(self):
        return list(self._many)


class _FakePgConn:
    def __init__(self, results: list[_FakeExecResult] | None = None, cursor_obj=None):
        self._results = list(results or [])
        self._cursor = cursor_obj
        self.executed: list[tuple] = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        return self._results.pop(0) if self._results else _FakeExecResult()

    @contextmanager
    def transaction(self):
        yield

    @contextmanager
    def cursor(self):
        yield self._cursor


def test_json_value_stable_db_config_and_connection():
    assert sql_run_api.json_value(None) is None
    assert sql_run_api.json_value(True) is True
    assert sql_run_api.json_value(42) == 42
    assert sql_run_api.json_value(Decimal("120.500")) == "120.5"
    assert sql_run_api.json_value(Decimal("0.00")) == "0"
    assert sql_run_api.json_value(date(2026, 12, 2)) == "2026-12-02"
    assert sql_run_api.json_value(time(8, 30, 0)) == "08:30:00"
    assert sql_run_api.json_value(datetime(2026, 12, 2, 9, 15, 0)) == "2026-12-02T09:15:00"
    assert sql_run_api.json_value([Decimal("1.0"), {"amount": Decimal("2.50")}]) == ["1", {"amount": "2.5"}]
    assert sql_run_api.stable({"b": 1, "a": 2}) == '{"a":2,"b":1}'

    with pytest.raises(TypeError, match="Unsupported PostgreSQL value"):
        sql_run_api.json_value(object())

    ent_cfg = sql_run_api.db_config("ENTERPRISE")
    arena_cfg = sql_run_api.db_config("ARENA")
    assert "dbname" in ent_cfg and "dbname" in arena_cfg

    @contextmanager
    def fake_pg_connect(**_kw):
        yield "PG_CONN"

    with patch.object(sql_run_api.psycopg, "connect", side_effect=fake_pg_connect):
        with sql_run_api.connection("ENTERPRISE") as c:
            assert c == "PG_CONN"


@pytest.mark.parametrize(
    "valid_sql,expected",
    [
        ("  SELECT employee_id FROM employees;  ", "SELECT employee_id FROM employees"),
        ("with cte as (select 1 as x) select x from cte", "with cte as (select 1 as x) select x from cte"),
    ],
)
def test_guard_select_accepts_single_select_or_with(valid_sql: str, expected: str):
    assert sql_run_api.guard_select(valid_sql) == expected


@pytest.mark.parametrize(
    "unsafe_sql,err_match",
    [
        ("   ", "empty"),
        ("SELECT 1 -- inline comment", "comments"),
        ("/* block */ SELECT 1", "comments"),
        ("SELECT 1; SELECT 2", "Only one SQL statement"),
        ("SHOW server_version", "Only SELECT or WITH"),
        ("DELETE FROM employees", "Only SELECT or WITH"),
        ("WITH x AS (SELECT 1) DROP TABLE employees", "read-only SELECT"),
    ],
)
def test_guard_select_blocks_comments_multistatement_and_mutations(unsafe_sql: str, err_match: str):
    with pytest.raises(ValueError, match=err_match):
        sql_run_api.guard_select(unsafe_sql)


def test_run_on_enterprise_and_data_access_helpers(monkeypatch):
    fake_cur = MagicMock()
    fake_cur.description = [SimpleNamespace(name="order_id"), SimpleNamespace(name="amount")]
    fake_cur.fetchmany.return_value = [{"order_id": 1, "amount": Decimal("10.50")}]

    @contextmanager
    def conn_with_cur(_prefix: str):
        yield _FakePgConn(cursor_obj=fake_cur)

    with patch.object(sql_run_api, "connection", side_effect=conn_with_cur):
        out = sql_run_api.run_on_enterprise("SELECT order_id, amount FROM orders")
        assert out == {"columns": ["order_id", "amount"], "rows": [{"order_id": 1, "amount": "10.5"}], "row_count": 1}

    monkeypatch.setattr(sql_run_api, "MAX_RESULT_ROWS", 1)
    fake_cur.fetchmany.return_value = [{"order_id": 1, "amount": 1}, {"order_id": 2, "amount": 2}]
    with patch.object(sql_run_api, "connection", side_effect=conn_with_cur):
        with pytest.raises(ValueError, match="exceeds 1 rows"):
            sql_run_api.run_on_enterprise("SELECT order_id, amount FROM orders")

    assert sql_run_api.question_schema({}) == []
    col_rows = [{"table_name": "orders", "column_name": "order_id", "data_type": "integer", "is_nullable": "NO", "ordinal_position": 1}]

    @contextmanager
    def seq_conn(_prefix: str):
        yield seq_conn.conns.pop(0)

    seq_conn.conns = [
        _FakePgConn([_FakeExecResult(one={"question_id": "SQ1"})]),
        _FakePgConn([_FakeExecResult(many=col_rows)]),
        _FakePgConn([_FakeExecResult(one={"user_id": 1, "username": "u1"})]),
        _FakePgConn([_FakeExecResult(many=[{"question_id": "SQ1", "status": "passed"}])]),
        _FakePgConn([_FakeExecResult(many=[{"question_id": "SQ1"}])]),
        _FakePgConn([_FakeExecResult(one=None)]),
        _FakePgConn([
            _FakeExecResult(one={"set_id": 2, "set_name": "W1", "starts_at": "t0", "ends_at": "t1", "status": "published"}),
            _FakeExecResult(many=[{"question_id": "SQ1"}]),
            _FakeExecResult(one={"submission_count": 4, "passed_submission_count": 3, "passed_question_count": 1}),
        ]),
        _FakePgConn([_FakeExecResult(one={"submission_id": 99})]),
    ]
    with patch.object(sql_run_api, "connection", side_effect=seq_conn):
        assert sql_run_api.get_question("SQ1", include_expected=True) == {"question_id": "SQ1"}
        sch = sql_run_api.question_schema({"tables_used": ["orders"]})
        assert sch == [{"table": "orders", "columns": [{"name": "order_id", "type": "integer", "nullable": False}]}]
        assert sql_run_api.find_user(1)["username"] == "u1"
        assert len(sql_run_api.get_progress(1)) == 1
        assert sql_run_api.get_weekly_questions(2) == ["SQ1"]
        assert sql_run_api.get_current_weekly_set(1) is None
        ws = sql_run_api.get_current_weekly_set(1)
        assert ws["accuracy_percent"] == 75 and ws["count"] == 1
        assert sql_run_api.save_submission(1, "SQ1", "SELECT 1", {"rows": []}, True, None, 5) == 99

    actual = {"columns": ["x"], "rows": [{"x": 1}], "row_count": 1}
    expected = {"columns": ["x"], "rows": [[1]], "row_count": 1, "compare_mode": "ordered"}
    assert sql_run_api.compare_result(actual, expected) is True


def test_fastapi_endpoints_health_users_progress_weekly_and_leaderboards():
    client = TestClient(sql_run_api.app)

    with patch.object(sql_run_api, "find_user", return_value=None):
        assert client.get("/health").status_code == 503
        assert client.get("/api/progress?user_id=9").status_code == 404
        assert client.get("/api/weekly-sets/current?user_id=9").status_code == 404
        assert client.get("/api/progress/skills?user_id=9").status_code == 404

    with patch.object(sql_run_api, "find_user", return_value={"user_id": 1, "username": "demo"}):
        assert client.get("/health").json()["ok"] is True

        with patch.object(sql_run_api, "get_progress", return_value=[{"status": "passed"}, {"status": "attempted"}]):
            pr = client.get("/api/progress?user_id=1").json()
            assert pr["passed_count"] == 1 and pr["attempted_count"] == 1

        with patch.object(sql_run_api, "get_current_weekly_set", return_value=None):
            assert client.get("/api/weekly-sets/current?user_id=1").status_code == 404

        with patch.object(sql_run_api, "get_current_weekly_set", return_value={"set_id": 3}):
            assert client.get("/api/weekly-sets/current?user_id=1").json() == {"set_id": 3}

    @contextmanager
    def conn_seq(_prefix: str):
        yield conn_seq.items.pop(0)

    conn_seq.items = [
        _FakePgConn([_FakeExecResult(many=[{"user_id": 1, "username": "u1"}])]),
        _FakePgConn([_FakeExecResult(many=[{"skill_group": "S1", "total_questions": 2, "passed_questions": 1}, {"skill_group": "SX", "total_questions": 0, "passed_questions": 0}])]),
        _FakePgConn([_FakeExecResult(one=None)]),
        _FakePgConn([
            _FakeExecResult(one={"set_id": 5, "starts_at": "t0", "ends_at": "t1"}),
            _FakeExecResult(many=[{"rank": 1, "user_id": 1}]),
        ]),
        _FakePgConn([
            _FakeExecResult(many=[{"rank": 1, "user_id": 1}]),
            _FakeExecResult(one={"total_questions": 10}),
        ]),
        _FakePgConn([_FakeExecResult(many=[{"question_id": "SQ01"}])]),
    ]
    with (
        patch.object(sql_run_api, "connection", side_effect=conn_seq),
        patch.object(sql_run_api, "find_user", return_value={"user_id": 1}),
        patch.object(sql_run_api, "get_weekly_questions", return_value=["SQ01", "SQ02"]),
    ):
        assert client.get("/api/users").json()["count"] == 1
        sp = client.get("/api/progress/skills?user_id=1").json()
        assert sp["items"][0]["percent"] == 50 and sp["items"][1]["percent"] == 0
        assert client.get("/api/leaderboard/weekly").status_code == 404
        wl = client.get("/api/leaderboard/weekly?set_id=5").json()
        assert wl["total_questions"] == 2
        assert client.get("/api/leaderboard/monthly?year=2026&month=13").status_code == 400
        ml = client.get("/api/leaderboard/monthly?year=2026&month=12").json()
        assert ml["total_questions"] == 10
        assert client.get("/api/questions").json()["count"] == 1


def test_fastapi_endpoints_question_detail_run_and_submissions():
    client = TestClient(sql_run_api.app)

    with patch.object(sql_run_api, "get_question", return_value=None):
        assert client.get("/api/questions/MISSING").status_code == 404

    with (
        patch.object(sql_run_api, "get_question", return_value={"question_id": "SQ1", "metadata": {"tables_used": ["orders"]}}),
        patch.object(sql_run_api, "question_schema", return_value=[{"table": "orders", "columns": []}]),
    ):
        assert client.get("/api/questions/SQ1").json()["question_id"] == "SQ1"

    # /api/run
    with patch.object(sql_run_api, "find_user", return_value=None):
        assert client.post("/api/run", json={"question_id": "SQ1", "sql": "SELECT 1", "user_id": 9}).status_code == 404

    with patch.object(sql_run_api, "find_user", return_value={"user_id": 1}), patch.object(sql_run_api, "get_question", return_value=None):
        assert client.post("/api/run", json={"question_id": "SQ1", "sql": "SELECT 1"}).status_code == 404

    with patch.object(sql_run_api, "find_user", return_value={"user_id": 1}), patch.object(sql_run_api, "get_question", return_value={"question_id": "SQ1"}):
        assert client.post("/api/run", json={"question_id": "SQ1", "sql": "DROP TABLE orders"}).status_code == 400
        with patch.object(sql_run_api, "run_on_enterprise", return_value={"columns": ["x"], "rows": [{"x": 1}], "row_count": 1}):
            r_ok = client.post("/api/run", json={"question_id": "SQ1", "sql": "SELECT 1 AS x"})
            assert r_ok.status_code == 200 and r_ok.json()["passed_policy"] is True

    # /api/submissions
    with patch.object(sql_run_api, "find_user", return_value=None):
        assert client.post("/api/submissions", json={"question_id": "SQ1", "sql": "SELECT 1"}).status_code == 404

    with patch.object(sql_run_api, "find_user", return_value={"user_id": 1}), patch.object(sql_run_api, "get_question", return_value=None):
        assert client.post("/api/submissions", json={"question_id": "SQ1", "sql": "SELECT 1"}).status_code == 404

    q_with_exp = {"question_id": "SQ1", "expected_result": {"columns": ["x"], "rows": [[1]], "row_count": 1}}
    with (
        patch.object(sql_run_api, "find_user", return_value={"user_id": 1}),
        patch.object(sql_run_api, "get_question", return_value=q_with_exp),
        patch.object(sql_run_api, "save_submission", return_value=501),
    ):
        assert client.post("/api/submissions", json={"question_id": "SQ1", "sql": "DELETE FROM t"}).status_code == 400

        with (
            patch.object(sql_run_api, "run_on_enterprise", return_value={"columns": ["x"], "rows": [{"x": 1}], "row_count": 1}),
            patch.object(sql_run_api, "compare_result", return_value=True),
        ):
            s_pass = client.post("/api/submissions", json={"question_id": "SQ1", "sql": "SELECT 1 AS x"}).json()
            assert s_pass["passed"] is True and s_pass["error"] is None and s_pass["row_count"] == 1

        with (
            patch.object(sql_run_api, "run_on_enterprise", return_value={"columns": ["x"], "rows": [{"x": 2}], "row_count": 1}),
            patch.object(sql_run_api, "compare_result", return_value=False),
        ):
            s_mismatch = client.post("/api/submissions", json={"question_id": "SQ1", "sql": "SELECT 2 AS x"}).json()
            assert s_mismatch["passed"] is False and "does not match" in s_mismatch["error"]

        with patch.object(sql_run_api, "run_on_enterprise", side_effect=RuntimeError("statement timeout")):
            s_err = client.post("/api/submissions", json={"question_id": "SQ1", "sql": "SELECT 1"}).json()
            assert s_err["passed"] is False and s_err["row_count"] is None and "timeout" in s_err["error"]
