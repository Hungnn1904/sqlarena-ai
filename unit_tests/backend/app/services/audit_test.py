"""Unit tests cho `backend/app/services/audit.py` (ghi nhật ký kiểm toán JSONB vào `live.audit_logs`)."""
from __future__ import annotations

import datetime as dt
import json
from unittest.mock import patch

from app.services import audit


def test_audit_log_serializes_detail_with_unicode_and_default_str():
    captured: list[tuple[str, dict]] = []
    fake_conn = object()
    now = dt.datetime(2026, 5, 1, 12, 0, tzinfo=dt.timezone.utc)

    with patch.object(audit, "ex", side_effect=lambda conn, sql, **kw: captured.append((sql, kw)) or 1):
        audit.log(fake_conn, 9, "draft.approve", "question_draft", 42, {"note": "Đã duyệt", "at": now})
        audit.log(fake_conn, None, "auth.logout", "session", "tok-1")

    assert len(captured) == 2
    _, first_kw = captured[0]
    assert first_kw["a"] == 9
    assert first_kw["ac"] == "draft.approve"
    assert first_kw["et"] == "question_draft"
    assert first_kw["ei"] == "42"
    parsed = json.loads(first_kw["d"])
    assert parsed["note"] == "Đã duyệt"
    assert "2026-05-01" in parsed["at"]

    _, second_kw = captured[1]
    assert second_kw["a"] is None
    assert second_kw["ei"] == "tok-1"
    assert json.loads(second_kw["d"]) == {}
