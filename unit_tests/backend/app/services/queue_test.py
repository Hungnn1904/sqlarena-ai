"""Unit tests cho `backend/app/services/queue.py` (claim/recover job & draft với lease + fencing token)."""
from __future__ import annotations

from unittest.mock import patch

from app.services import queue


def test_recover_stale_jobs_and_claim_job_use_settings_registry():
    fake_conn = object()
    with (
        patch.object(queue.sr, "get", side_effect=lambda _c, key: 3 if key == "generation.max_attempts" else 120),
        patch.object(queue, "ex", return_value=2) as m_ex,
        patch.object(queue, "q1", return_value={"job_id": 11, "status": "running", "locked_by": "w-1"}) as m_q1,
    ):
        recovered = queue.recover_stale_jobs(fake_conn)
        claimed = queue.claim_job(fake_conn, "w-1")

    assert recovered == 2
    assert m_ex.call_args.kwargs["mx"] == 3
    assert claimed == {"job_id": 11, "status": "running", "locked_by": "w-1"}
    assert m_q1.call_args.kwargs == {"w": "w-1", "s": 120}


def test_recover_stale_drafts_and_claim_draft():
    fake_conn = object()
    ex_returns = iter([1, 4])
    with (
        patch.object(queue.sr, "get", side_effect=lambda _c, key: 3 if key == "generation.max_attempts" else 90),
        patch.object(queue, "ex", side_effect=lambda *_a, **_kw: next(ex_returns)),
        patch.object(queue, "q1", return_value={"draft_id": 77, "status": "reviewing"}) as m_q1,
    ):
        res = queue.recover_stale_drafts(fake_conn)
        draft = queue.claim_draft(fake_conn, "worker-2")

    assert res == {"to_needs_human": 1, "to_pending": 4}
    assert draft == {"draft_id": 77, "status": "reviewing"}
    assert m_q1.call_args.kwargs == {"w": "worker-2", "s": 90}


def test_release_draft_handles_refund_and_no_refund_fencing():
    fake_conn = object()
    draft = {"draft_id": 50, "locked_by": "worker-a", "review_lease_version": 4}
    calls: list[dict] = []

    with patch.object(queue, "ex", side_effect=lambda _c, _sql, **kw: calls.append(kw) or 1):
        assert queue.release_draft(fake_conn, draft, refund_attempt=True) == 1
        assert queue.release_draft(fake_conn, draft, refund_attempt=False) == 1

    assert calls[0] == {"r": 1, "id": 50, "w": "worker-a", "v": 4}
    assert calls[1] == {"r": 0, "id": 50, "w": "worker-a", "v": 4}
