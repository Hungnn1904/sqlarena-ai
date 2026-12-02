"""Unit tests cho `backend/app/routers/health.py` (liveness & số liệu hàng đợi)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_handlers
from app.routers import health as health_mod


def test_health_and_healthz_return_queue_counts_and_stale_metrics():
    app = FastAPI()
    install_handlers(app)
    app.include_router(health_mod.router)
    client = TestClient(app)

    fake_conn = MagicMock()

    @contextmanager
    def fake_begin():
        yield fake_conn

    q_side = [
        [{"status": "queued", "n": 2}, {"status": "done", "n": 5}],
        [{"status": "approved", "n": 4}, {"status": "needs_human", "n": 1}],
    ]
    stale_row = {"stale_jobs": 0, "stale_drafts": 1}

    for path in ("/health", "/healthz"):
        with (
            patch.object(health_mod, "begin", fake_begin),
            patch.object(health_mod, "q", side_effect=list(q_side)),
            patch.object(health_mod, "q1", return_value=stale_row),
        ):
            r = client.get(path)
        assert r.status_code == 200
        assert r.json() == {
            "status": "ok",
            "jobs": {"queued": 2, "done": 5},
            "drafts": {"approved": 4, "needs_human": 1},
            "stale_jobs": 0,
            "stale_drafts": 1,
        }
    assert fake_conn.exec_driver_sql.call_count == 2
