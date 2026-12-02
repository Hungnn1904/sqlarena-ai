"""Unit tests cho `backend/app/pipeline/leases.py` (gia hạn Heartbeat & phát hiện mất quyền sở hữu fencing token)."""
from __future__ import annotations

from contextlib import contextmanager
import time
from unittest.mock import patch

import pytest

from app.pipeline import leases
from app.pipeline.leases import Heartbeat, LeaseLost


@contextmanager
def _fake_begin():
    yield object()


def test_heartbeat_keeps_lease_alive_when_fencing_version_matches():
    calls = []

    def _fake_ex(_conn, _sql, **params):
        calls.append(params)
        return 1

    with patch.object(leases, "begin", _fake_begin), patch.object(leases, "ex", side_effect=_fake_ex):
        with Heartbeat("job", entity_id=15, worker_id="w-1", version=3, lease_seconds=60, interval=0.02) as hb:
            time.sleep(0.05)
            hb.check()  # Không ném LeaseLost khi DB vẫn cập nhật được 1 dòng
    assert len(calls) >= 1 and calls[0]["id"] == 15 and calls[0]["v"] == 3


def test_heartbeat_marks_lost_and_raises_when_row_stolen_or_expired():
    with patch.object(leases, "begin", _fake_begin), patch.object(leases, "ex", return_value=0):
        with Heartbeat("draft", entity_id=88, worker_id="w-stale", version=1, lease_seconds=60, interval=0.02) as hb:
            time.sleep(0.06)
            with pytest.raises(LeaseLost, match="draft 88"):
                hb.check()


def test_heartbeat_tolerates_transient_db_exception_and_recovers():
    attempts = {"n": 0}

    def _flaky_ex(_conn, _sql, **_params):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("transient connection hiccup")
        return 1

    with patch.object(leases, "begin", _fake_begin), patch.object(leases, "ex", side_effect=_flaky_ex):
        with Heartbeat("job", entity_id=9, worker_id="w-1", version=1, lease_seconds=30, interval=0.02) as hb:
            time.sleep(0.07)
            hb.check()
    assert attempts["n"] >= 2
