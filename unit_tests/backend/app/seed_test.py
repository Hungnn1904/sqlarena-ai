"""Unit tests cho `backend/app/seed.py` (nạp dữ liệu hạt nhân & môi trường demo idempotent)."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app import seed
from app.services import auth, promotion, settings_registry, submissions


class _MappingsList:
    def __init__(self, items: list[dict]):
        self._items = items

    def mappings(self):
        return self

    def all(self):
        return list(self._items)

    def __iter__(self):
        return iter(self._items)


def _write_seed_file(tmp_path):
    payload = {
        "worlds": [
            {
                "world_id": "enterprise_v1",
                "name": "Enterprise",
                "schema_description": {"tables": ["orders"]},
                "fk_relations": [],
                "business_rules": [],
                "planted_traps": [],
                "allowed_sql_features": {"easy": ["SELECT"]},
            }
        ],
        "skills": [{"skill_id": "S1", "name": "Basic SELECT", "category": "query", "base_difficulty": "easy"}],
        "source_questions": [
            {
                "question_id": "SQ01",
                "title": "Đơn hàng giao thành công",
                "question_text": "Liệt kê đơn hàng.",
                "reference_sql": "SELECT order_id FROM orders ORDER BY order_id",
                "difficulty": "easy",
                "primary_skill_group": "S1",
                "primary_business_domain": "sales",
                "skills": ["S1"],
                "depth": 1,
                "metadata": {"tables_used": ["orders"], "ordering_required": True, "business_goal": "liet ke"},
                "validation": {"passed": True},
            }
        ],
    }
    p = tmp_path / "core_seed.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return p


def test_seed_core_inserts_world_skills_and_source_questions(tmp_path):
    seed_file = _write_seed_file(tmp_path)
    fake_conn = MagicMock()
    fake_conn.exec_driver_sql.return_value = _MappingsList([{"code": "S1", "skill_id": 10}])

    with (
        patch.object(seed, "get_settings", return_value=SimpleNamespace(seed_path=seed_file)),
        patch.object(seed, "q1", return_value={"world_id": 3}),
        patch.object(seed, "ex", return_value=1),
        patch.object(settings_registry, "ensure_defaults") as m_def,
    ):
        info = seed.seed_core(fake_conn)

    m_def.assert_called_once_with(fake_conn)
    assert info == {"world_id": 3, "skills": 1, "source_questions_inserted": 1}


def test_seed_demo_live_populates_empty_database():
    fake_conn = MagicMock()
    src_rows = [
        {
            "title": "Đề nguồn 1",
            "question_text": "Liệt kê đơn.",
            "reference_sql": "SELECT order_id FROM orders",
            "difficulty": 1,
            "primary_skill_id": 2,
            "metadata": {"tables_used": ["orders"], "ordering_required": False, "business_goal": "doanh thu"},
        }
    ]

    def fake_driver_sql(sql: str):
        if "FROM core.source_questions" in sql:
            return _MappingsList(src_rows)
        if "FROM live.questions WHERE difficulty=" in sql:
            return _MappingsList([{"question_id": 101}])
        return _MappingsList([{"question_id": 101}, {"question_id": 102}])

    fake_conn.exec_driver_sql.side_effect = fake_driver_sql

    def fake_q1(_conn, query_sql: str, /, **kw):
        if "FROM live.roles WHERE name='admin'" in query_sql:
            return {"role_id": 1}
        if "FROM live.roles WHERE name='learner'" in query_sql:
            return {"role_id": 2}
        if "SELECT user_id, password_hash FROM live.users" in query_sql:
            u = kw.get("u")
            if u == "admin":
                return {"user_id": 1, "password_hash": "legacy-plain"}
            if u == "hocvien":
                return {"user_id": 2, "password_hash": "pbkdf2_sha256$600000$ok"}
            return None
        if "INSERT INTO live.users" in query_sql:
            return {"user_id": 30 + len(str(kw.get("u")))}
        if "SELECT count(*) AS n FROM live.questions" in query_sql:
            fake_q1.q_calls += 1
            return {"n": 0 if fake_q1.q_calls == 1 else 25}
        if "INSERT INTO live.questions" in query_sql:
            return {"question_id": 101}
        if "SELECT set_id FROM live.weekly_sets WHERE status='published'" in query_sql:
            fake_q1.pub_calls += 1
            return None if fake_q1.pub_calls == 1 else {"set_id": 7}
        if "INSERT INTO live.weekly_sets" in query_sql:
            return {"set_id": 7}
        if "SELECT count(*) AS n FROM draft.generation_jobs" in query_sql:
            return {"n": 0}
        if "INSERT INTO draft.generation_jobs" in query_sql:
            return {"job_id": 50}
        if "INSERT INTO draft.question_drafts" in query_sql:
            fake_q1.d_calls += 1
            return {"draft_id": 200 + fake_q1.d_calls, "status": kw.get("st")}
        if "SELECT count(*) AS n FROM live.submissions" in query_sql:
            return {"n": 0}
        if "SELECT group_id FROM live.question_groups" in query_sql:
            return None
        if "INSERT INTO live.question_groups" in query_sql:
            return {"group_id": 9}
        raise AssertionError(f"Unexpected q1: {query_sql}")

    fake_q1.q_calls = 0
    fake_q1.pub_calls = 0
    fake_q1.d_calls = 0

    sandbox_res = {"columns": ["id", "total"], "rows": [{"id": 1, "total": 99}], "row_count": 1, "runtime_ms": 4.2}
    with (
        patch.object(seed, "seed_core", return_value={"world_id": 1}),
        patch.object(seed, "q1", side_effect=fake_q1),
        patch.object(seed, "q", return_value=[{"question_id": 101, "reference_sql": "SELECT 1"}] * 8),
        patch.object(seed, "ex", return_value=1),
        patch.object(auth, "hash_password", return_value="pbkdf2_sha256$hashed"),
        patch.object(submissions, "execute_sandbox_sql", return_value=sandbox_res),
        patch.object(submissions, "json_value", side_effect=lambda x: x),
        patch.object(promotion, "promote") as m_promote,
    ):
        res = seed.seed_demo_live(fake_conn)

    m_promote.assert_called_once()
    assert res == {"users": 5, "questions": 25}


def test_seed_demo_live_is_idempotent_when_records_already_exist():
    fake_conn = MagicMock()

    def fake_q1(_conn, sql: str, **_kw):
        if "FROM live.roles" in sql:
            return {"role_id": 1}
        if "SELECT user_id, password_hash FROM live.users" in sql:
            return {"user_id": 1, "password_hash": "pbkdf2_sha256$600000$ok"}
        if "SELECT count(*) AS n" in sql:
            return {"n": 12}
        if "SELECT set_id FROM live.weekly_sets" in sql:
            return {"set_id": 5}
        if "SELECT group_id FROM live.question_groups" in sql:
            return {"group_id": 8}
        raise AssertionError(f"Unexpected q1: {sql}")

    with (
        patch.object(seed, "seed_core", return_value={"world_id": 1}),
        patch.object(seed, "q1", side_effect=fake_q1),
        patch.object(seed, "ex") as m_ex,
    ):
        res = seed.seed_demo_live(fake_conn)

    m_ex.assert_not_called()
    assert res == {"users": 5, "questions": 12}
