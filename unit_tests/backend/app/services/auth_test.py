"""Unit tests cho `backend/app/services/auth.py` (PBKDF2-SHA256, biên đăng ký/đăng nhập, hồ sơ & quản lý user Admin)."""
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


def test_register_detects_conflicts_unseeded_roles_and_succeeds():
    with patch.object(auth, "q1", side_effect=[{"1": 1}]):
        with pytest.raises(ApiError) as e_email:
            auth.register(object(), "dup@ptit.edu.vn", "user1", "Password123")
        assert e_email.value.status == 409 and e_email.value.code == "EMAIL_EXISTS"

    with patch.object(auth, "q1", side_effect=[None, {"1": 1}]):
        with pytest.raises(ApiError) as e_user:
            auth.register(object(), "ok@ptit.edu.vn", "dup_user", "Password123")
        assert e_user.value.status == 409 and e_user.value.code == "USERNAME_EXISTS"

    with patch.object(auth, "q1", side_effect=[None, None, None]):
        with pytest.raises(ApiError) as e_role:
            auth.register(object(), "ok@ptit.edu.vn", "new_user", "Password123")
        assert e_role.value.status == 500 and e_role.value.code == "ROLES_NOT_SEEDED"

    user_row = {
        "user_id": 12,
        "email": "sv@ptit.edu.vn",
        "username": "sv_new",
        "display_name": "Sinh Viên Mới",
        "avatar_url": None,
        "bio": None,
        "status": "active",
        "created_at": "2026-01-01",
        "last_login_at": None,
        "role": "learner",
    }
    stats_row = {"total_submissions": 4, "passed_submissions": 3, "solved_questions": 2}
    with patch.object(auth, "q1", side_effect=[None, None, {"role_id": 2}, {"user_id": 12}, user_row, stats_row]):
        out = auth.register(object(), " SV@ptit.edu.vn ", " sv_new ", "Password123", " Sinh Viên Mới ")

    assert out["token_type"] == "bearer"
    assert out["access_token"]
    assert out["user"]["user_id"] == 12
    assert out["user"]["stats"] == {
        "total_submissions": 4,
        "passed_submissions": 3,
        "solved_questions": 2,
        "accuracy_percent": 75,
    }


def test_login_handles_invalid_locked_and_active_accounts():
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

    active_row = {"user_id": 8, "password_hash": valid_hash, "status": "active", "role": "learner"}
    prof_row = {"user_id": 8, "email": "a@b.c", "username": "u8", "display_name": "U8", "role": "learner"}
    with (
        patch.object(auth, "q1", side_effect=[active_row, prof_row, None]),
        patch.object(auth, "ex", return_value=1) as m_ex,
    ):
        res = auth.login(object(), " u8 ", "Secret123!")

    assert m_ex.called
    assert res["user"]["user_id"] == 8
    assert res["user"]["stats"]["accuracy_percent"] == 0

    with patch.object(auth, "q1", side_effect=[prof_row, None]):
        refreshed = auth.refresh_session(object(), 8)
    assert refreshed["token_type"] == "bearer"
    assert refreshed["access_token"]
    assert refreshed["user"]["user_id"] == 8


def test_get_profile_not_found_update_profile_and_change_password():
    with patch.object(auth, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            auth.get_profile(object(), 404)
        assert e_nf.value.status == 404

    updates: list[dict] = []
    prof = {"user_id": 3, "username": "u3", "stats": {}}
    with (
        patch.object(auth, "ex", side_effect=lambda _c, _sql, **kw: updates.append(kw) or 1),
        patch.object(auth, "get_profile", return_value=prof),
    ):
        res = auth.update_profile(object(), 3, " Tên mới ", " Tiểu sử ", " https://img.example/a.png ")
    assert res == prof
    assert len(updates) == 3
    assert updates[0]["d"] == "Tên mới" and updates[1]["b"] == "Tiểu sử" and updates[2]["a"] == "https://img.example/a.png"

    with pytest.raises(ApiError) as e_short:
        auth.change_password(object(), 3, "oldpass", "12345")
    assert e_short.value.status == 400

    old_hash = auth.hash_password("OldPass123")
    with patch.object(auth, "q1", return_value={"password_hash": old_hash}):
        with pytest.raises(ApiError) as e_wrong:
            auth.change_password(object(), 3, "WrongOld", "NewPass123")
        assert e_wrong.value.code == "INVALID_PASSWORD"

    with (
        patch.object(auth, "q1", return_value={"password_hash": old_hash}),
        patch.object(auth, "ex", return_value=1) as m_pw_ex,
    ):
        assert auth.change_password(object(), 3, "OldPass123", "NewPass123") == {"updated": True}
        assert m_pw_ex.called


def test_admin_list_update_and_get_user_detail_cover_all_branches():
    captured_params: dict = {}
    with (
        patch.object(auth, "q1", side_effect=lambda _c, _s, **kw: captured_params.update(kw) or {"n": 1}),
        patch.object(auth, "q", return_value=[{"user_id": 2, "username": "sv_100%"}]),
    ):
        listed = auth.admin_list_users(object(), role="learner", status="active", search=r"sv_100% \test", page=2, page_size=10)
    assert listed == {"items": [{"user_id": 2, "username": "sv_100%"}], "total": 1, "page": 2, "page_size": 10}
    assert captured_params["r"] == "learner" and captured_params["st"] == "active"
    assert r"\%" in captured_params["tk_0"] and r"\_" in captured_params["tk_0"]
    assert r"\\" in captured_params["tk_1"]

    admin = {"user_id": 1, "role": "admin"}
    with patch.object(auth, "q1", return_value=None):
        with pytest.raises(ApiError) as e_nf:
            auth.admin_update_user(object(), admin, 999, "learner", None)
        assert e_nf.value.status == 404

    with patch.object(auth, "q1", return_value={"user_id": 2}):
        with pytest.raises(ApiError) as e_bad_role:
            auth.admin_update_user(object(), admin, 2, "superadmin", None)
        assert e_bad_role.value.status == 400
        with pytest.raises(ApiError) as e_bad_st:
            auth.admin_update_user(object(), admin, 2, None, "banned")
        assert e_bad_st.value.status == 400

    with patch.object(auth, "q1", return_value={"user_id": 1}):
        with pytest.raises(ApiError):
            auth.admin_update_user(object(), admin, 1, "learner", None)
        with pytest.raises(ApiError):
            auth.admin_update_user(object(), admin, 1, None, "locked")

    with (
        patch.object(auth, "q1", side_effect=[{"user_id": 2}, {"role_id": 1}]),
        patch.object(auth, "ex", return_value=1) as m_upd_ex,
        patch.object(auth.audit, "log") as m_audit,
        patch.object(auth, "get_profile", return_value={"user_id": 2, "role": "admin", "status": "locked"}),
    ):
        updated = auth.admin_update_user(object(), admin, 2, "admin", "locked")
    assert updated["role"] == "admin" and m_upd_ex.call_count == 2 and m_audit.called

    with patch.object(auth, "q1", return_value=None):
        with pytest.raises(ApiError) as e_det_nf:
            auth.admin_get_user_detail(object(), 999)
        assert e_det_nf.value.status == 404

    u_detail = {"user_id": 2, "email": "u2@ptit.edu.vn", "username": "u2", "display_name": "U2", "role": "learner"}
    st_detail = {"total_submissions": 5, "passed_submissions": 2, "solved_questions": 2}
    recent_rows = [{"submission_id": 100, "question_id": 10, "submission_status": "passed"}]
    with (
        patch.object(auth, "q1", side_effect=[u_detail, st_detail]),
        patch.object(auth, "q", return_value=recent_rows),
    ):
        detail = auth.admin_get_user_detail(object(), 2)
    assert detail["stats"] == {
        "total_submissions": 5,
        "passed_submissions": 2,
        "failed_submissions": 3,
        "solved_questions": 2,
        "accuracy_percent": 40,
    }
    assert detail["recent_submissions"] == recent_rows
