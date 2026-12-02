"""Unit tests cho `backend/app/services/jobs.py` (worker loop, ngân sách LLM, Idempotency-Key & truy vấn job)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import jobs


def _sample_job_row(**overrides) -> dict:
    base = {
        "job_id": 10,
        "world_id": 1,
        "difficulty": 1,
        "skill_ids": [1],
        "topic": "nhân sự",
        "requested_count": 2,
        "created_count": 1,
        "failed_count": 0,
        "status": "queued",
        "error_message": None,
        "created_at": "2026-05-01T00:00:00Z",
        "started_at": None,
        "finished_at": None,
    }
    return {**base, **overrides}


def test_worker_execution_helpers_and_daemon_lifecycle_without_leaking_threads():
    fake_worker = MagicMock()
    fake_worker.run_once.side_effect = [
        {"job": 10, "reviewed": [1]},
        {"job": None, "reviewed": []},
    ]
    with patch("app.worker.Worker", return_value=fake_worker):
        stats = jobs.run_worker_until_idle()
    assert stats == {"job": 10, "reviewed": [1]}

    # _background_worker_daemon: vòng 1 lỗi (log.exception), vòng 2 thoát qua BaseException giả lập
    wait_calls = {"n": 0}

    def fake_wait(timeout: float = 2.0):
        wait_calls["n"] += 1
        if wait_calls["n"] >= 2:
            raise KeyboardInterrupt("stop_loop")

    with (
        patch.object(jobs, "run_worker_until_idle", side_effect=[RuntimeError("boom"), {"job": None, "reviewed": []}]),
        patch.object(jobs._wake_event, "wait", side_effect=fake_wait),
        pytest.raises(KeyboardInterrupt),
    ):
        jobs._background_worker_daemon()

    # _release_dead_reload_leases: cả nhánh thành công và nhánh lỗi kết nối
    @contextmanager
    def ok_begin():
        yield object()

    @contextmanager
    def fail_begin():
        raise RuntimeError("db down")
        yield

    with patch.object(jobs, "begin", ok_begin), patch.object(jobs, "ex", return_value=1) as m_ex:
        jobs._release_dead_reload_leases()
    assert m_ex.call_count == 3

    with patch.object(jobs, "begin", fail_begin):
        jobs._release_dead_reload_leases()

    # start_background_worker_loop & _run_worker_in_background: mock Thread + sleep để KHÔNG rò thread thật
    orig_daemon = jobs._daemon_started
    try:
        jobs._daemon_started = False
        jobs._wake_event.clear()
        with (
            patch.object(jobs, "_release_dead_reload_leases") as m_rel,
            patch.object(jobs.threading, "Thread") as m_thread,
        ):
            jobs.start_background_worker_loop()
            assert jobs._daemon_started is True
            m_rel.assert_called_once()
            m_thread.assert_called_once()
            m_thread.return_value.start.assert_called_once()

            # Gọi lần 2 khi _daemon_started=True chỉ set _wake_event, không tạo thêm thread
            jobs.start_background_worker_loop()
            assert jobs._wake_event.is_set()
            assert m_thread.call_count == 1
    finally:
        jobs._daemon_started = orig_daemon
        jobs._wake_event.clear()

    with patch.object(jobs.time, "sleep"), patch.object(jobs, "run_worker_until_idle") as m_run:
        jobs._run_worker_in_background()
    m_run.assert_called_once()

    with patch.object(jobs.time, "sleep"), patch.object(jobs, "run_worker_until_idle", side_effect=RuntimeError("bg err")):
        jobs._run_worker_in_background()
    jobs._wake_event.clear()


def test_feasible_pairs_and_estimate_calls():
    assert jobs.estimate_calls(quantity=1, k=3) == 4
    assert jobs.estimate_calls(quantity=5, k=3) == 20

    orig_feas = jobs._FEASIBLE
    try:
        jobs._FEASIBLE = None
        with patch("app.pipeline.engine.load_engine_config", side_effect=RuntimeError("missing rules")):
            assert jobs._feasible_pairs() is None

        jobs._FEASIBLE = None
        with (
            patch("app.pipeline.engine.load_engine_config", return_value=object()),
            patch("app.pipeline.engine.arena.read_rules", return_value="rules"),
            patch("app.pipeline.engine.arena.feasible_pairs", return_value={"S1": {"easy"}}),
        ):
            assert jobs._feasible_pairs() == {"S1": {"easy"}}
            assert jobs._feasible_pairs() == {"S1": {"easy"}}
    finally:
        jobs._FEASIBLE = orig_feas


def test_create_job_validates_skills_world_rules_quantity_idempotency_and_budget():
    conn = MagicMock()
    admin = {"user_id": 1, "role": "admin"}
    skills_rows = [
        {"skill_id": 101, "code": "S1", "is_active": True},
        {"skill_id": 102, "code": "S2", "is_active": True},
        {"skill_id": 103, "code": "S3", "is_active": False},
    ]
    world_row = {"world_id": 1, "is_active": True}

    # 1) skill_ids không tồn tại hoặc bị tắt -> 400
    with patch.object(jobs, "q", return_value=skills_rows):
        with pytest.raises(ApiError) as e_bad_sk:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [103, 999]}, None)
        assert e_bad_sk.value.status == 400

    # 2) World không tồn tại / đã tắt -> 400
    with patch.object(jobs, "q", return_value=skills_rows), patch.object(jobs, "q1", return_value=None):
        with pytest.raises(ApiError) as e_world:
            jobs.create(conn, admin, {"difficulty": 1, "world_id": 99}, None)
        assert e_world.value.status == 400

    # 3) Rules không cho phép skill ở độ khó này (auto_run=False -> 400)
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", return_value=world_row),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"hard"}, "S2": {"easy"}}),
    ):
        with pytest.raises(ApiError) as e_infeas:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [101]}, None)
        assert e_infeas.value.status == 400

    # 4) quantity vượt max_quantity -> 400
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", return_value=world_row),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"easy"}, "S2": {"easy"}}),
        patch.object(jobs.sr, "get", return_value=5),
    ):
        with pytest.raises(ApiError) as e_qty:
            jobs.create(conn, admin, {"difficulty": 1, "quantity": 10}, None)
        assert e_qty.value.status == 400

    # 5) Idempotency-Key xung đột vs replay hợp lệ (created=False)
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, {"job_id": 9, "request_hash": "mismatch"}]),
        patch.object(jobs, "_feasible_pairs", return_value=None),
        patch.object(jobs.sr, "get", return_value=30),
    ):
        with pytest.raises(ApiError) as e_idem:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [1, 20], "requested_count": 2}, "idem-1")
        assert e_idem.value.status == 409 and e_idem.value.code == "IDEMPOTENCY_KEY_REUSED"

    # Tạo job đầu để lấy request_hash chuẩn rồi kiểm tra phát lại Idempotency-Key
    created_row = _sample_job_row(job_id=15)
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, None, {"n": 0}, created_row]),
        patch.object(jobs, "_feasible_pairs", return_value=None),
        patch.object(jobs.sr, "get", side_effect=[30, 3, 300]),
        patch.object(jobs.ledger, "used_today", return_value=0),
        patch.object(jobs.audit, "log"),
    ):
        first_job, was_created = jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [1, 20], "quantity": 2}, "idem-ok")
    assert was_created is True and first_job["job_id"] == 15
    saved_hash = patch  # trích hash đã gửi qua q1 INSERT
    # Replay cùng payload với hash khớp
    import hashlib
    import json

    exact_hash = hashlib.sha256(
        json.dumps({"w": 1, "d": 1, "s": [101, 102], "t": None, "q": 2}, sort_keys=True).encode()
    ).hexdigest()
    del saved_hash
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, {"job_id": 15, "request_hash": exact_hash}]),
        patch.object(jobs, "_feasible_pairs", return_value=None),
        patch.object(jobs.sr, "get", return_value=30),
    ):
        replay_job, replay_created = jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [1, 20], "quantity": 2}, "idem-ok")
    assert replay_created is False and replay_job["job_id"] == 15

    # 6) Vượt trần ngân sách LLM -> 429
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, None, {"n": 2}]),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"easy"}, "S2": {"easy"}}),
        patch.object(jobs.sr, "get", side_effect=[30, 3, 20]),
        patch.object(jobs.ledger, "used_today", return_value=15),
    ):
        with pytest.raises(ApiError) as e_cap:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [101], "quantity": 2}, "idem-2")
        assert e_cap.value.status == 429 and e_cap.value.headers == {"Retry-After": "3600"}


def test_create_job_sync_run_auto_run_and_read_endpoints():
    conn = MagicMock()
    admin = {"user_id": 1, "role": "admin"}
    skills_rows = [
        {"skill_id": 101, "code": "S1", "is_active": True},
        {"skill_id": 102, "code": "S2", "is_active": True},
    ]
    world_row = {"world_id": 1, "is_active": True}
    job_row = _sample_job_row(job_id=21)
    finished_row = _sample_job_row(job_id=21, status="done")

    @contextmanager
    def fake_begin():
        yield object()

    # auto_run=True + tự mở rộng skill khả thi khi skill chọn ban đầu không khớp độ khó (mock Thread!)
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, {"n": 0}, job_row]),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"hard"}, "S2": {"easy"}}),
        patch.object(jobs.sr, "get", side_effect=[30, 3, 300]),
        patch.object(jobs.ledger, "used_today", return_value=0),
        patch.object(jobs.audit, "log"),
        patch.object(jobs.threading, "Thread") as m_thread,
    ):
        out_auto, created_auto = jobs.create(
            conn, admin, {"difficulty": 1, "skill_ids": [101], "auto_run": True, "quantity": 1}, None
        )
    assert created_auto is True and out_auto["job_id"] == 21
    m_thread.assert_called_once()
    m_thread.return_value.start.assert_called_once()
    jobs._wake_event.clear()

    # sync_run=True chạy đồng bộ và đọc lại job sau khi commit
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, {"n": 0}, job_row, finished_row]),
        patch.object(jobs, "_feasible_pairs", return_value=None),
        patch.object(jobs.sr, "get", side_effect=[30, 3, 300]),
        patch.object(jobs.ledger, "used_today", return_value=0),
        patch.object(jobs.audit, "log"),
        patch.object(jobs, "run_worker_until_idle") as m_sync_worker,
        patch.object(jobs, "begin", fake_begin),
    ):
        out_sync, _ = jobs.create(conn, admin, {"difficulty": 1, "sync_run": True, "quantity": 1}, None)
    assert out_sync["status"] == "done" and m_sync_worker.called

    # detail() & list_jobs()
    with patch.object(jobs, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            jobs.detail(object(), 404)
        assert e_nf.value.status == 404

    with (
        patch.object(jobs, "q1", return_value=finished_row),
        patch.object(jobs, "q", side_effect=[[{"status": "approved", "n": 2}], [{"stage": "solve", "status": "ok", "n": 3}]]),
    ):
        det = jobs.detail(object(), 21)
    assert det["drafts_by_status"] == {"approved": 2}
    assert det["llm_calls"] == [{"stage": "solve", "status": "ok", "n": 3}]

    with (
        patch.object(jobs, "q1", return_value={"n": 1}),
        patch.object(jobs, "q", side_effect=[[finished_row], [{"draft_id": 5, "title": "Đề 5", "status": "approved", "created_at": "t"}]]),
    ):
        listed = jobs.list_jobs(object(), status="done", page=1, size=20)
    assert listed["total"] == 1 and listed["items"][0]["drafts"][0]["draft_id"] == 5
