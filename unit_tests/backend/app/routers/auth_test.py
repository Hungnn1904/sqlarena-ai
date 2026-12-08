"""Unit tests cho `backend/app/routers/auth.py` (đăng ký, đăng nhập, hồ sơ & quản lý tài khoản)."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.errors import install_handlers
from app.routers import auth as auth_router
from app.security import current_user, require_admin


@contextmanager
def _fake_begin():
    yield "CONN"


def _make_client() -> TestClient:
    app = FastAPI()
    install_handlers(app)
    app.include_router(auth_router.router)
    app.dependency_overrides[current_user] = lambda: {"user_id": 7, "role": "learner", "status": "active"}
    app.dependency_overrides[require_admin] = lambda: {"user_id": 1, "role": "admin", "status": "active"}
    return TestClient(app)


def test_public_and_self_profile_routes():
    client = _make_client()

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "register", return_value={"user_id": 7}) as m_reg:
        r = client.post("/auth/register", json={"email": "sv@ptit.edu.vn", "username": "sv07", "password": "secret123", "display_name": "SV 07"})
        assert r.status_code == 201 and r.json() == {"user_id": 7}
        m_reg.assert_called_once_with("CONN", "sv@ptit.edu.vn", "sv07", "secret123", "SV 07")

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "login", return_value={"access_token": "tok"}) as m_log:
        r = client.post("/auth/login", json={"identifier": "sv07", "password": "secret123"})
        assert r.status_code == 200 and r.json()["access_token"] == "tok"
        m_log.assert_called_once_with("CONN", "sv07", "secret123")

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "get_profile", return_value={"user_id": 7}) as m_me:
        r = client.get("/auth/me")
        assert r.status_code == 200 and r.json() == {"user_id": 7}
        m_me.assert_called_once_with("CONN", 7)

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "refresh_session", return_value={"access_token": "fresh-tok", "token_type": "bearer", "user": {"user_id": 7}}) as m_ref:
        r = client.post("/auth/refresh")
        assert r.status_code == 200 and r.json()["access_token"] == "fresh-tok"
        m_ref.assert_called_once_with("CONN", 7)

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "update_profile", return_value={"display_name": "New"}) as m_up:
        r = client.put("/auth/me", json={"display_name": "New", "bio": "SQL", "avatar_url": "https://img"})
        assert r.status_code == 200 and r.json()["display_name"] == "New"
        m_up.assert_called_once_with("CONN", 7, "New", "SQL", "https://img")

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "change_password", return_value={"ok": True}) as m_pw:
        r = client.post("/auth/change-password", json={"current_password": "old", "new_password": "newpassword"})
        assert r.status_code == 200 and r.json() == {"ok": True}
        m_pw.assert_called_once_with("CONN", 7, "old", "newpassword")


def test_admin_user_management_routes():
    client = _make_client()

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "admin_list_users", return_value={"items": []}) as m_ls:
        r = client.get("/admin/users?role=learner&status=active&q=sv&page=2&page_size=25")
        assert r.status_code == 200 and r.json() == {"items": []}
        m_ls.assert_called_once_with("CONN", "learner", "active", "sv", 2, 25)

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "admin_get_user_detail", return_value={"user_id": 9}) as m_dt:
        r = client.get("/admin/users/9")
        assert r.status_code == 200 and r.json() == {"user_id": 9}
        m_dt.assert_called_once_with("CONN", 9)

    with patch.object(auth_router, "begin", _fake_begin), patch.object(auth_router.auth_svc, "admin_update_user", return_value={"status": "locked"}) as m_pt:
        r = client.patch("/admin/users/9", json={"role": "learner", "status": "locked"})
        assert r.status_code == 200 and r.json() == {"status": "locked"}
        m_pt.assert_called_once_with("CONN", {"user_id": 1, "role": "admin", "status": "active"}, 9, "learner", "locked")
