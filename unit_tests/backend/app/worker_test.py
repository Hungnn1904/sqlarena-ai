"""Unit tests cho `backend/app/worker.py` (vòng lặp nhận việc, xử lý LeaseLost & tạm nghỉ)."""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app import worker as worker_mod
from app.pipeline.leases import LeaseLost


class _StopWorkerLoop(BaseException):
    pass


@contextmanager
def _fake_begin():
    yield "CONN"


def _build_worker(cfg: dict | None = None, wid: str | None = "w-test") -> worker_mod.Worker:
    with (
        patch.object(worker_mod, "begin", _fake_begin),
        patch.object(worker_mod.ledger, "install"),
        patch.object(worker_mod.sr, "get", return_value=4),
        patch.object(worker_mod.eng, "set_concurrency") as m_conc,
        patch.object(worker_mod.eng, "load_engine_config", return_value={"WORLD_PK": 1}),
    ):
        w = worker_mod.Worker(config=cfg, worker_id=wid)
        m_conc.assert_called_once_with(4)
        return w


def test_worker_init_generates_default_id_and_loads_config():
    w = _build_worker(cfg=None, wid=None)
    assert w.worker_id.startswith("worker-")
    assert w.config == {"WORLD_PK": 1}


def test_run_once_handles_normal_job_and_draft_loop_until_empty():
    w = _build_worker(cfg={"WORLD_PK": 1}, wid="w-1")
    w.gen = MagicMock()
    w.gen.run_job.return_value = "done"
    w.rev = MagicMock()
    w.rev.review.side_effect = [{"status": "approved"}, LeaseLost("draft lease expired")]

    drafts_seq = [{"draft_id": 101}, {"draft_id": 102}, None]
    with (
        patch.object(worker_mod, "begin", _fake_begin),
        patch.object(worker_mod.queue, "recover_stale_jobs") as m_rj,
        patch.object(worker_mod.queue, "recover_stale_drafts") as m_rd,
        patch.object(worker_mod.ledger, "recover_orphans") as m_ro,
        patch.object(worker_mod.queue, "claim_job", return_value={"job_id": 55}),
        patch.object(worker_mod.queue, "claim_draft", side_effect=drafts_seq),
    ):
        stats = w.run_once()

    m_rj.assert_called_once()
    m_rd.assert_called_once()
    m_ro.assert_called_once()
    assert stats == {"job": (55, "done"), "reviewed": [(101, "approved"), (102, "lease_lost")]}


def test_run_once_handles_job_lease_lost_and_breaks_on_released_draft():
    w = _build_worker(cfg={"WORLD_PK": 1}, wid="w-2")
    w.gen = MagicMock()
    w.gen.run_job.side_effect = LeaseLost("job lease expired")
    w.rev = MagicMock()
    w.rev.review.return_value = {"status": "released"}

    with (
        patch.object(worker_mod, "begin", _fake_begin),
        patch.object(worker_mod.queue, "recover_stale_jobs"),
        patch.object(worker_mod.queue, "recover_stale_drafts"),
        patch.object(worker_mod.ledger, "recover_orphans"),
        patch.object(worker_mod.queue, "claim_job", return_value={"job_id": 77}),
        patch.object(worker_mod.queue, "claim_draft", side_effect=[{"draft_id": 201}, {"draft_id": 202}]),
    ):
        stats = w.run_once()

    assert stats == {"job": (77, "lease_lost"), "reviewed": [(201, "released")]}


def test_run_forever_sleeps_only_when_idle_or_after_exception():
    w = _build_worker(cfg={"WORLD_PK": 1}, wid="w-loop")
    sleep_calls: list[float] = []

    def fake_sleep(sec: float) -> None:
        sleep_calls.append(sec)
        if len(sleep_calls) >= 2:
            raise _StopWorkerLoop()

    outcomes = [
        {"job": (1, "done"), "reviewed": []},
        {"job": None, "reviewed": []},
        RuntimeError("transient db blip"),
    ]
    with (
        patch.object(worker_mod, "get_settings", return_value=SimpleNamespace(worker_poll_seconds=2.5)),
        patch.object(w, "run_once", side_effect=outcomes),
        patch.object(worker_mod.time, "sleep", side_effect=fake_sleep),
    ):
        with pytest.raises(_StopWorkerLoop):
            w.run_forever()

    assert sleep_calls == [2.5, 2.5]
