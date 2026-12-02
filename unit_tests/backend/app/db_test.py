"""Unit tests cho `backend/app/db.py` (helper truy vấn SQLAlchemy & tự phục hồi schema khởi động)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from app import db
from app.services import settings_registry


class _FakeResult:
    def __init__(self, rows: list[dict] | None = None, scalar_val=None, rowcount: int = 1):
        self._rows = rows or []
        self._scalar = scalar_val
        self.rowcount = rowcount

    def mappings(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar(self):
        return self._scalar


class _FakeEngine:
    def __init__(self, conn):
        self._conn = conn

    @contextmanager
    def begin(self):
        yield self._conn


def test_engine_cache_and_query_helpers():
    fake_conn = MagicMock()
    fake_engine = _FakeEngine(fake_conn)

    db.reset_engine()
    try:
        with patch.object(db, "create_engine", return_value=fake_engine) as m_ce:
            assert db.get_engine() is fake_engine
            assert db.get_engine() is fake_engine
            assert m_ce.call_count == 1
            with db.begin() as c1:
                assert c1 is fake_conn
            conns = list(db.get_conn())
            assert conns == [fake_conn]
    finally:
        db.reset_engine()

    fake_conn.execute.return_value = _FakeResult(rows=[{"id": 1}, {"id": 2}], rowcount=2)
    assert db.q(fake_conn, "SELECT 1", x=5) == [{"id": 1}, {"id": 2}]
    assert db.q1(fake_conn, "SELECT 1") == {"id": 1}
    assert db.ex(fake_conn, "DELETE FROM t") == 2

    fake_conn.execute.return_value = _FakeResult(rows=[], scalar_val=None)
    assert db.q1(fake_conn, "SELECT 0") is None
    assert db.table_exists(fake_conn, "live.missing") is False

    fake_conn.execute.return_value = _FakeResult(scalar_val="live.questions")
    assert db.table_exists(fake_conn, "live.questions") is True


def test_ensure_runtime_schema_returns_early_when_base_tables_missing():
    fake_conn = MagicMock()

    @contextmanager
    def fake_begin():
        yield fake_conn

    with (
        patch.object(db, "begin", fake_begin),
        patch.object(db, "table_exists", return_value=False),
    ):
        db.ensure_runtime_schema()
    fake_conn.exec_driver_sql.assert_not_called()


def test_ensure_runtime_schema_creates_missing_tables_and_heals_stale_records():
    fake_conn = MagicMock()
    fake_conn.execute.return_value = _FakeResult(scalar_val=None)

    @contextmanager
    def fake_begin():
        yield fake_conn

    exists_map = {
        "live.weekly_sets": True,
        "live.questions": True,
        "live.question_groups": False,
        "live.question_group_items": False,
        "draft.question_drafts": True,
        "core.system_settings": True,
        "live.admin_overrides": True,
    }
    q_responses = [
        [{"set_id": 9}],
        [
            {
                "question_id": 10,
                "question": "Liệt kê nhân viên.",
                "reference_sql": "SELECT employee_id FROM employees ORDER BY employee_id ASC",
                "compare_mode": "unordered",
                "cols": ["employee_id"],
            },
            {
                "question_id": 11,
                "question": "Đếm đơn hàng.",
                "reference_sql": "SELECT count(*) FROM orders",
                "compare_mode": "unordered",
                "cols": None,
            },
        ],
        [
            {
                "draft_id": 20,
                "question": "Liệt kê khách hàng.",
                "reference_sql": "SELECT customer_id FROM customers ORDER BY customer_id DESC",
                "compare_mode": "unordered",
            },
            {
                "draft_id": 21,
                "question": "Đếm khách hàng.",
                "reference_sql": "SELECT count(*) FROM customers",
                "compare_mode": "unordered",
            },
        ],
    ]
    executed_sqls: list[str] = []

    def fake_ex(_c, sql: str, **_kw) -> int:
        executed_sqls.append(sql)
        return 1

    with (
        patch.object(db, "begin", fake_begin),
        patch.object(db, "table_exists", side_effect=lambda _c, t: exists_map[t]),
        patch.object(db, "q", side_effect=q_responses),
        patch.object(db, "ex", side_effect=fake_ex),
        patch.object(settings_registry, "ensure_defaults") as m_defaults,
    ):
        db.ensure_runtime_schema()

    m_defaults.assert_called_once_with(fake_conn)
    assert fake_conn.exec_driver_sql.call_count == 6
    assert any("INSERT INTO live.audit_logs" in s for s in executed_sqls)
    assert any("UPDATE live.questions SET question=:qt" in s for s in executed_sqls)
    assert any("UPDATE draft.question_drafts SET question=:qt" in s for s in executed_sqls)


def test_ensure_runtime_schema_noop_when_all_tables_and_constraints_clean():
    fake_conn = MagicMock()
    fake_conn.execute.return_value = _FakeResult(scalar_val=1)

    @contextmanager
    def fake_begin():
        yield fake_conn

    exists_map = {
        "live.weekly_sets": True,
        "live.questions": True,
        "live.question_groups": True,
        "live.question_group_items": True,
        "draft.question_drafts": False,
        "core.system_settings": False,
        "live.admin_overrides": True,
    }
    with (
        patch.object(db, "begin", fake_begin),
        patch.object(db, "table_exists", side_effect=lambda _c, t: exists_map[t]),
        patch.object(db, "q", side_effect=[[], []]),
        patch.object(db, "ex") as m_ex,
    ):
        db.ensure_runtime_schema()

    assert fake_conn.exec_driver_sql.call_count == 2
    m_ex.assert_not_called()
