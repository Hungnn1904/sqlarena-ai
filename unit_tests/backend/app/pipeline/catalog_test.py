"""Unit tests cho `backend/app/pipeline/catalog.py` (nạp dữ liệu world/skills/sources & đối chiếu schema)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline import catalog


def _world_row(dialect: str = "postgresql") -> dict:
    return {
        "world_id": 1,
        "name": "enterprise_v1",
        "display_name": "Enterprise DB",
        "dialect": dialect,
        "schema_description": {
            "tables": [
                {
                    "table": "orders",
                    "columns": [
                        {"name": "order_id", "postgres_type": "integer"},
                        {"name": "status", "postgres_type": "character varying(20)"},
                    ],
                }
            ]
        },
        "fk_relations": [],
        "business_rules": [],
        "planted_traps": [],
        "allowed_sql_features": {"easy": ["SELECT"]},
        "dataset_ref": "enterprise/base",
        "dataset_version": 1,
    }


def test_load_engine_data_validates_world_and_sources_and_maps_catalog():
    with patch.object(catalog, "q1", return_value=None):
        with pytest.raises(catalog.CatalogError, match="không tồn tại"):
            catalog.load_engine_data(MagicMock(), "missing_world")

    with patch.object(catalog, "q1", return_value=_world_row(dialect="mysql")):
        with pytest.raises(catalog.CatalogError, match="không phải PostgreSQL"):
            catalog.load_engine_data(MagicMock(), "enterprise_v1")

    skills_rows = [{"skill_id": 10, "code": "S1", "name": "Basic", "category": "query", "base_difficulty": 1}]
    with (
        patch.object(catalog, "q1", return_value=_world_row()),
        patch.object(catalog, "q", side_effect=[skills_rows, []]),
    ):
        with pytest.raises(catalog.CatalogError, match="Chưa có đề nguồn"):
            catalog.load_engine_data(MagicMock(), "enterprise_v1")

    sources_rows = [
        {
            "code": "SQ01",
            "title": "Đơn hàng",
            "question_text": "Liệt kê đơn hàng.",
            "reference_sql": "SELECT order_id FROM orders",
            "difficulty": 1,
            "primary_skill_id": 10,
            "primary_business_domain": "sales",
            "skills": ["S1"],
            "depth": 1,
            "metadata": {},
            "validation": {"passed": True},
        }
    ]
    drafts_rows = [{"draft_id": 5, "question": "Đếm đơn", "validation_report": {}}]
    with (
        patch.object(catalog, "q1", return_value=_world_row()),
        patch.object(catalog, "q", side_effect=[skills_rows, sources_rows, drafts_rows]),
    ):
        data = catalog.load_engine_data(MagicMock(), "enterprise_v1")

    assert data["world"]["_pk"] == 1
    assert data["skill_pk"] == {"S1": 10}
    assert data["skill_code"] == {10: "S1"}
    assert data["schema"] == {"orders": {"order_id": "integer", "status": "character varying(20)"}}
    assert data["sources"][0]["primary_skill_group"] == "S1"


def test_verify_catalog_passes_on_exact_match_and_raises_on_drift():
    expected_schema = {"orders": {"order_id": "integer", "status": "character varying(20)"}}

    class _FakePgConn:
        def __init__(self, rows):
            self._rows = rows

        def execute(self, _sql):
            res = MagicMock()
            res.fetchall.return_value = self._rows
            return res

    @contextmanager
    def ok_connect(**_kw):
        yield _FakePgConn([("orders", "order_id", "integer"), ("orders", "status", "character varying(20)")])

    @contextmanager
    def drifted_connect(**_kw):
        yield _FakePgConn([("orders", "order_id", "bigint")])

    with (
        patch.object(catalog.eng.arena, "connection_config", return_value={"dbname": "enterprise_db"}),
        patch.object(catalog.psycopg, "connect", side_effect=ok_connect),
    ):
        catalog.verify_catalog({}, {"schema": expected_schema})

    with (
        patch.object(catalog.eng.arena, "connection_config", return_value={"dbname": "enterprise_db"}),
        patch.object(catalog.psycopg, "connect", side_effect=drifted_connect),
    ):
        with pytest.raises(catalog.CatalogError, match="lệch metadata"):
            catalog.verify_catalog({}, {"schema": expected_schema})
