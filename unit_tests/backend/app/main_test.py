"""Unit tests cho `backend/app/main.py` (lifespan khởi tạo app & định tuyến hợp nhất)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app import main as main_mod


def test_lifespan_runs_schema_sync_and_mounts_all_routers():
    with (
        patch.object(main_mod, "ensure_runtime_schema") as mock_schema,
        patch.object(main_mod.jobs, "start_background_worker_loop") as mock_worker_loop,
    ):
        with TestClient(main_mod.app) as client:
            resp = client.get("/api/openapi.json")
            assert resp.status_code == 200
            openapi_paths = set(resp.json()["paths"].keys())
            assert "/api/v1/health" in openapi_paths
            assert "/api/v1/auth/login" in openapi_paths
            assert "/api/run" in openapi_paths
        mock_schema.assert_called_once()
        mock_worker_loop.assert_called_once()


def test_lifespan_tolerates_ensure_runtime_schema_exception():
    boom = MagicMock(side_effect=RuntimeError("postgres booting"))
    with (
        patch.object(main_mod, "ensure_runtime_schema", boom),
        patch.object(main_mod.jobs, "start_background_worker_loop") as mock_worker_loop,
    ):
        with TestClient(main_mod.app):
            pass
        boom.assert_called_once()
        mock_worker_loop.assert_called_once()
