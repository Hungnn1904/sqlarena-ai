"""Unit tests cho `backend/app/services/settings_registry.py` (kiểm tra kiểu, khóa bất biến, min/max & trần an toàn)."""
from __future__ import annotations

import pytest

from app.errors import ApiError
from app.services import settings_registry as sr


def test_validate_rejects_unknown_and_immutable_keys():
    with pytest.raises(ApiError) as e_nf:
        sr.validate("unknown.setting", 1)
    assert e_nf.value.status == 404

    with pytest.raises(ApiError) as e_imm:
        sr.validate("solve.consensus", "majority")
    assert e_imm.value.status == 400


def test_validate_enforces_strict_types_and_blocks_bool_for_int():
    # Trong Python `isinstance(True, int)` là True — hàm validate phải chặn bool giả dạng int
    with pytest.raises(ApiError) as e_bool:
        sr.validate("solve.samples_k", True)
    assert e_bool.value.status == 400

    assert sr.validate("solve.samples_k", 3) == 3
    with pytest.raises(ApiError):
        sr.validate("solve.samples_k", 0)
    with pytest.raises(ApiError):
        sr.validate("solve.samples_k", 99)


def test_validate_weekly_question_count_and_enum_choices():
    assert sr.validate("weekly.question_count", {"1": 5, "3": 2}) == {"1": 5, "2": 0, "3": 2}

    for invalid_dict in ({}, {"1": 0, "2": 0, "3": 0}, {"1": -1}, {"4": 5}, {"1": 60, "2": 50}, {"1": True}):
        with pytest.raises(ApiError):
            sr.validate("weekly.question_count", invalid_dict)

    assert sr.validate("review.approval_mode", "calibrated") == "calibrated"
    assert sr.validate("review.approval_mode", "strict") == "strict"
    with pytest.raises(ApiError):
        sr.validate("review.approval_mode", "lenient")
