"""Unit tests cho `backend/app/services/auth.py` (PBKDF2-SHA256, biên đăng ký/đăng nhập & chặn tự khóa tài khoản Admin)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import auth


def test_password_hash_and_verify_handles_valid_wrong_and_malformed_hashes():
    hashed = auth.hash_password("CorrectHorseBatteryStaple!")
    assert hashed.startswith("pbkdf2_sha256$120000$")
    assert auth.verify_password("CorrectHorseBatteryStaple!", hashed) is True
    assert auth.verify_password("WrongPassword", hashed) is False
    assert auth.verify_password("", hashed) is False
    assert auth.verify_password("pw", "") is False
    assert auth.verify_password("pw", "bcrypt$12$abc") is False
    assert auth.verify_password("pw", "pbkdf2_sha256$bad_iter$salt$digest") is False


@pytest.mark.parametrize(
    "email,username,password,expected_status",
    [
        ("sv@ptit.edu.vn", "ab", "Password123", 400),
        ("sv@ptit.edu.vn", "x" * 51, "Password123", 400),
        ("invalid-email-no-at", "sv_ptit", "Password123", 400),
        ("sv@ptit.edu.vn", "sv_ptit", "12345", 400),
    ],
)
def test_register_rejects_invalid_input_boundaries(email: str, username: str, password: str, expected_status: int):
    with pytest.raises(ApiError) as exc_info:
        auth.register(object(), email, username, password)
    assert exc_info.value.status == expected_status


def test_register_detects_duplicate_email_username_and_unseeded_roles():
    # Trùng email -> 409 EMAIL_EXISTS
    with patch.object(auth, "q1", side_effect=[{"1": 1}]):
        with pytest.raises(ApiError) as e_email:
            auth.register(object(), "dup@ptit.edu.vn", "user1", "Password123")
        assert e_email.value.status == 409 and e_email.value.code == "EMAIL_EXISTS"

    # Email trống nhưng trùng username -> 409 USERNAME_EXISTS
    with patch.object(auth, "q1", side_effect=[None, {"1": 1}]):
        with pytest.raises(ApiError) as e_user:
            auth.register(object(), "ok@ptit.edu.vn", "dup_user", "Password123")
        assert e_user.value.status == 409 and e_user.value.code == "USERNAME_EXISTS"

    # Bảng roles chưa seed -> 500 ROLES_NOT_SEEDED
    with patch.object(auth, "q1", side_effect=[None, None, None]):
        with pytest.raises(ApiError) as e_role:
            auth.register(object(), "ok@ptit.edu.vn", "new_user", "Password123")
        assert e_role.value.status == 500 and e_role.value.code == "ROLES_NOT_SEEDED"


def test_login_distinguishes_invalid_credentials_from_locked_account():
    valid_hash = auth.hash_password("Secret123!")

    with patch.object(auth, "q1", return_value=None):
        with pytest.raises(ApiError) as e_none:
            auth.login(object(), "ghost", "Secret123!")
        assert e_none.value.status == 401

    locked_row = {"user_id": 5, "password_hash": valid_hash, "status": "locked", "role": "learner"}
    with patch.object(auth, "q1", return_value=locked_row):
        with pytest.raises(ApiError) as e_locked:
            auth.login(object(), "locked_sv", "Secret123!")
        assert e_locked.value.status == 403 and e_locked.value.code == "ACCOUNT_LOCKED"


def test_admin_update_user_prevents_self_demotion_and_self_lockout():
    admin = {"user_id": 1, "role": "admin"}

    with patch.object(auth, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            auth.admin_update_user(object(), admin, 999, "learner", None)
        assert e_nf.value.status == 404

    with patch.object(auth, "q1", return_value={"user_id": 1}):
        with pytest.raises(ApiError) as e_demote:
            auth.admin_update_user(object(), admin, 1, "learner", None)
        assert e_demote.value.status == 400

        with pytest.raises(ApiError) as e_lock:
            auth.admin_update_user(object(), admin, 1, None, "locked")
        assert e_lock.value.status == 400
