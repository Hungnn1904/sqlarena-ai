"""Unit tests cho `backend/app/routers/learner.py` (làm bài, thảo luận, AI Coach, tiến độ & BXH)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_handlers
from app.routers import learner as learner_router
from app.security import current_user

LEARNER = {"user_id": 42, "role": "learner", "status": "active"}


@contextmanager
def _fake_begin():
    yield "CONN"


def _make_client() -> TestClient:
    app = FastAPI()
    install_handlers(app)
    app.include_router(learner_router.router)
    app.dependency_overrides[current_user] = lambda: dict(LEARNER)
    return TestClient(app)


def test_weekly_and_question_feedback_comment_routes():
    client = _make_client()

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.weekly, "learner_view", return_value={"set_id": 1}) as m_v:
        assert client.get("/weekly/current").json() == {"set_id": 1}
        m_v.assert_called_once_with("CONN", 42)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.weekly, "learner_open_sets", return_value={"items": [], "total": 0}) as m_open:
        assert client.get("/weekly/open").json() == {"items": [], "total": 0}
        m_open.assert_called_once_with("CONN", 42)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.weekly, "learner_questions", return_value={"items": []}) as m_qs:
        r = client.get("/weekly/current/questions?difficulty=2&skill_id=3&solved=true&q=join&page=1&page_size=50")
        assert r.status_code == 200
        m_qs.assert_called_once_with("CONN", 2, 3, True, "join", 1, 50, 42, set_id=None)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.weekly, "learner_history", return_value={"items": []}) as m_h:
        assert client.get("/weekly/history?page=2&page_size=10").status_code == 200
        m_h.assert_called_once_with("CONN", 2, 10)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.weekly, "learner_question", return_value={"question_id": 15}) as m_q:
        assert client.get("/questions/15").json() == {"question_id": 15}
        m_q.assert_called_once_with("CONN", 15, 42)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.feedback, "cast_vote", return_value={"up": 1}) as m_vt:
        assert client.post("/questions/15/vote", json={"vote": 1}).status_code == 200
        m_vt.assert_called_once_with("CONN", 42, 15, 1)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.feedback, "submit_report", return_value={"report_id": 8}) as m_rp:
        r = client.post("/questions/15/reports", json={"reason_type": "other", "comment": "Thiếu mô tả"})
        assert r.status_code == 201
        m_rp.assert_called_once_with("CONN", 42, 15, "other", "Thiếu mô tả")

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.comments, "list_comments", return_value={"items": []}) as m_lc:
        assert client.get("/questions/15/comments").status_code == 200
        m_lc.assert_called_once_with("CONN", LEARNER, 15)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.comments, "create_comment", return_value={"comment_id": 5}) as m_cc:
        r = client.post("/questions/15/comments", json={"content": "Gợi ý dùng CTE", "parent_comment_id": 2})
        assert r.status_code == 201
        m_cc.assert_called_once_with("CONN", LEARNER, 15, "Gợi ý dùng CTE", 2)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.comments, "delete_comment", return_value={"deleted": True}) as m_dc:
        assert client.delete("/questions/15/comments/5").status_code == 200
        m_dc.assert_called_once_with("CONN", LEARNER, 15, 5)


def test_sandbox_submission_progress_and_leaderboard_routes():
    client = _make_client()

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "question_submissions", return_value={"items": []}) as m_qs:
        assert client.get("/questions/15/submissions").status_code == 200
        m_qs.assert_called_once_with("CONN", 42, 15)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.qsvc, "dataset_schema", return_value={"tables": []}) as m_ds:
        assert client.get("/dataset/schema").json() == {"tables": []}
        m_ds.assert_called_once_with("CONN")

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "run_query", return_value={"ok": True}) as m_run:
        assert client.post("/sql/run", json={"question_id": 15, "sql": "SELECT 1"}).status_code == 200
        m_run.assert_called_once_with("CONN", 42, 15, "SELECT 1")

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "explain_query", return_value={"plan": []}) as m_exp:
        assert client.post("/sql/explain", json={"question_id": 15, "sql": "SELECT 1"}).status_code == 200
        m_exp.assert_called_once_with("CONN", 15, "SELECT 1")

    with patch.object(learner_router.sub_svc, "ai_coach_assist", return_value={"reply": "ok"}) as m_ai:
        r = client.post("/sql/ai-coach", json={"question_id": 15, "sql": "SELECT 1", "mode": "review", "prompt": "check", "error_context": "err"})
        assert r.status_code == 200
        m_ai.assert_called_once_with(None, 15, "SELECT 1", "review", "check", "err")

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "submit_query", return_value={"passed": True}) as m_sub:
        assert client.post("/submissions", json={"question_id": 15, "sql": "SELECT 1"}).status_code == 200
        m_sub.assert_called_once_with("CONN", 42, 15, "SELECT 1")

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "user_progress", return_value={"solved": 3}) as m_pr:
        assert client.get("/progress").json() == {"solved": 3}
        m_pr.assert_called_once_with("CONN", 42)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "weekly_leaderboard", return_value={"items": []}) as m_wl:
        assert client.get("/leaderboard/weekly?set_id=4").status_code == 200
        m_wl.assert_called_once_with("CONN", 4)

    with patch.object(learner_router, "begin", _fake_begin), patch.object(learner_router.sub_svc, "monthly_leaderboard", return_value={"items": []}) as m_ml:
        assert client.get("/leaderboard/monthly?year=2026&month=12").status_code == 200
        m_ml.assert_called_once_with("CONN", 2026, 12)
