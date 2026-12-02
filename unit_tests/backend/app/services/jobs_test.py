"""Unit tests cho `backend/app/services/jobs.py` (tính toán ngân sách LLM, Idempotency-Key & kiểm tra trần 429)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.errors import ApiError
from app.services import jobs


def test_estimate_calls_computes_model_a_plus_k_solver_samples():
    assert jobs.estimate_calls(quantity=1, k=3) == 4
    assert jobs.estimate_calls(quantity=5, k=3) == 20


def test_create_job_detects_idempotency_conflict_and_daily_budget_exceeded():
    conn = MagicMock()
    admin = {"user_id": 1, "role": "admin"}
    skills_rows = [{"skill_id": 1, "code": "S1", "is_active": True}]
    world_row = {"world_id": 1, "is_active": True}

    # 1) Dùng lại Idempotency-Key với payload khác -> 409 IDEMPOTENCY_KEY_REUSED
    old_job = {"job_id": 9, "request_hash": "different_hash"}
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, old_job]),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"easy"}}),
        patch.object(jobs.sr, "get", return_value=30),
    ):
        with pytest.raises(ApiError) as e_idem:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [1], "quantity": 2}, "idem-1")
        assert e_idem.value.status == 409 and e_idem.value.code == "IDEMPOTENCY_KEY_REUSED"

    # 2) Vượt trần ngân sách LLM trong ngày -> 429 LLM_BUDGET_EXCEEDED kèm Retry-After
    with (
        patch.object(jobs, "q", return_value=skills_rows),
        patch.object(jobs, "q1", side_effect=[world_row, None, {"n": 2}]),
        patch.object(jobs, "_feasible_pairs", return_value={"S1": {"easy"}}),
        patch.object(jobs.sr, "get", side_effect=[30, 3, 20]),   # max_quantity=30, k=3, daily_cap=20
        patch.object(jobs.ledger, "used_today", return_value=15),
    ):
        with pytest.raises(ApiError) as e_cap:
            jobs.create(conn, admin, {"difficulty": 1, "skill_ids": [1], "quantity": 2}, "idem-2")
        assert e_cap.value.status == 429 and e_cap.value.code == "LLM_BUDGET_EXCEEDED"
        assert e_cap.value.headers == {"Retry-After": "3600"}
