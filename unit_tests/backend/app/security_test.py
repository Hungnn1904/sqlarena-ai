"""Unit tests cho `backend/app/security.py` (cấp/xác minh JWT, khóa tài khoản & phân quyền RBAC)."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from fastapi.security import HTTPAuthorizationCredentials

from app import security
from app.config import get_settings
from app.errors import ApiError


@contextmanager
def _fake_begin():
    yield object()


def _creds(token: str) -> HTTPAuthorizationCredentials:
    return HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)


def test_make_token_uses_long_lived_default_and_respects_custom_minutes():
    s = get_settings()
    assert s.jwt_expire_minutes >= 60 * 24 * 7
    default_tok = security.make_token(user_id=42)
    default_claims = jwt.decode(default_tok, s.jwt_secret, algorithms=[s.jwt_algorithm])
    assert default_claims["sub"] == "42"
    assert (default_claims["exp"] - default_claims["iat"]) >= s.jwt_expire_minutes * 60 - 10

    custom_tok = security.make_token(user_id=42, minutes=180)
    claims = jwt.decode(custom_tok, s.jwt_secret, algorithms=[s.jwt_algorithm])
    ttl_seconds = claims["exp"] - claims["iat"]
    assert 180 * 60 - 10 <= ttl_seconds <= 180 * 60 + 5


def test_current_user_rejects_missing_expired_tampered_or_non_integer_tokens():
    with pytest.raises(ApiError) as e_missing:
        security.current_user(None)
    assert e_missing.value.status == 401

    s = get_settings()
    now = datetime.now(timezone.utc)
    expired_tok = jwt.encode({"sub": "7", "iat": now - timedelta(hours=2), "exp": now - timedelta(hours=1)}, s.jwt_secret, algorithm=s.jwt_algorithm)
    with pytest.raises(ApiError) as e_exp:
        security.current_user(_creds(expired_tok))
    assert e_exp.value.status == 401

    bad_sub_tok = jwt.encode({"sub": "not-an-int", "iat": now, "exp": now + timedelta(minutes=10)}, s.jwt_secret, algorithm=s.jwt_algorithm)
    with pytest.raises(ApiError) as e_sub:
        security.current_user(_creds(bad_sub_tok))
    assert e_sub.value.status == 401

    wrong_secret_tok = jwt.encode({"sub": "7", "iat": now, "exp": now + timedelta(minutes=10)}, "different-secret-key-at-least-32-bytes!!", algorithm=s.jwt_algorithm)
    with pytest.raises(ApiError) as e_sig:
        security.current_user(_creds(wrong_secret_tok))
    assert e_sig.value.status == 401


def test_current_user_rechecks_db_existence_and_locked_status():
    tok = security.make_token(user_id=9, minutes=10)

    with patch.object(security, "begin", _fake_begin), patch.object(security, "q1", return_value=None):
        with pytest.raises(ApiError) as e_deleted:
            security.current_user(_creds(tok))
        assert e_deleted.value.status == 401

    locked_row = {"user_id": 9, "status": "locked", "role": "learner"}
    with patch.object(security, "begin", _fake_begin), patch.object(security, "q1", return_value=locked_row):
        with pytest.raises(ApiError) as e_locked:
            security.current_user(_creds(tok))
        assert e_locked.value.status == 403

    active_row = {"user_id": 9, "status": "active", "role": "learner"}
    with patch.object(security, "begin", _fake_begin), patch.object(security, "q1", return_value=active_row):
        assert security.current_user(_creds(tok)) == active_row


def test_require_admin_blocks_learner_and_allows_admin():
    with pytest.raises(ApiError) as e_forbidden:
        security.require_admin({"user_id": 2, "status": "active", "role": "learner"})
    assert e_forbidden.value.status == 403 and e_forbidden.value.code == "FORBIDDEN"

    admin_user = {"user_id": 1, "status": "active", "role": "admin"}
    assert security.require_admin(admin_user) == admin_user
