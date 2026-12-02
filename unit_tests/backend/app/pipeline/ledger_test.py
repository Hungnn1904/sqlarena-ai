"""Unit tests cho `backend/app/pipeline/ledger.py` (BudgetGuard theo ngày, ghi nhận & thu hồi orphan)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline import engine as eng
from app.pipeline import ledger


def test_used_today_and_reserve_enforce_daily_budget():
    fake_conn = MagicMock()
    fake_conn.execute.return_value.scalar_one.return_value = 12
    assert ledger.used_today(fake_conn) == 12

    @contextmanager
    def fake_begin():
        yield fake_conn

    ctx = eng.LlmContext(job_id=1, draft_id=2, stage="model_a", prompt_name="gen", prompt_version="v1", attempt_no=1)
    meta = {"model": "llama3", "prompt_hash": "ph", "request_hash": "rh"}

    with (
        patch.object(ledger, "begin", fake_begin),
        patch.object(ledger.sr, "get", return_value=10),
        patch.object(ledger, "used_today", return_value=10),
    ):
        with pytest.raises(eng.BudgetExceeded, match="10 lần gọi LLM"):
            ledger.reserve(ctx, meta)

    with (
        patch.object(ledger, "begin", fake_begin),
        patch.object(ledger.sr, "get", return_value=10),
        patch.object(ledger, "used_today", return_value=9),
        patch.object(ledger, "q1", return_value={"call_id": 77}) as m_q1,
    ):
        assert ledger.reserve(ctx, meta) == 77
        m_q1.assert_called_once()


def test_finish_recover_orphans_and_install():
    fake_conn = MagicMock()

    @contextmanager
    def fake_begin():
        yield fake_conn

    calls: list[tuple[str, dict]] = []

    def fake_ex(_c, sql: str, /, **kw) -> int:
        calls.append((sql, kw))
        return 3

    with patch.object(ledger, "begin", fake_begin), patch.object(ledger, "ex", side_effect=fake_ex):
        ledger.finish(77, "running", None)
        ledger.finish(77, "succeeded", {"latency_ms": 120, "input_tokens": 50, "output_tokens": 30})
        assert ledger.recover_orphans(600) == 3

    assert "SET status='running'" in calls[0][0]
    assert calls[1][1]["s"] == "succeeded" and calls[1][1]["l"] == 120
    assert calls[2][1]["s"] == 600

    with patch.object(eng, "install_ledger") as m_inst:
        ledger.install()
        m_inst.assert_called_once_with(ledger.reserve, ledger.finish)
