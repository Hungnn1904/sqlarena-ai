"""Unit tests cho `backend/app/services/settings_registry.py` (kiểm tra kiểu, khóa bất biến, min/max & trần an toàn)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from app.errors import ApiError
from app.services import settings_registry as sr


def test_ensure_defaults_get_and_list_all_merge_db_with_registry():
    fake_conn = object()
    inserted: list[dict] = []

    with patch.object(sr, "ex", side_effect=lambda _c, _sql, **kw: inserted.append(kw) or 1):
        sr.ensure_defaults(fake_conn)
    assert len(inserted) == len(sr.REGISTRY)
    assert any(item["k"] == "review.approval_mode" for item in inserted)

    with patch.object(sr, "q1", side_effect=[{"value": 5}, None]):
        assert sr.get(fake_conn, "solve.samples_k") == 5
        assert sr.get(fake_conn, "solve.samples_k") == sr.REGISTRY["solve.samples_k"].default

    db_rows = [
        {
            "key": "solve.samples_k",
            "value": 6,
            "description": "custom",
            "updated_at": "2026-05-01T00:00:00Z",
        }
    ]
    with patch.object(sr, "q", return_value=db_rows):
        all_items = sr.list_all(fake_conn)

    by_key = {item["key"]: item for item in all_items}
    assert len(by_key) == len(sr.REGISTRY)
    assert by_key["solve.samples_k"]["value"] == 6
    assert by_key["solve.samples_k"]["updated_at"] == "2026-05-01T00:00:00Z"
    assert by_key["generation.max_attempts"]["value"] == sr.REGISTRY["generation.max_attempts"].default
    assert by_key["generation.max_attempts"]["updated_at"] is None


def test_validate_rejects_unknown_and_immutable_keys():
    with pytest.raises(ApiError) as e_nf:
        sr.validate("unknown.setting", 1)
    assert e_nf.value.status == 404

    with pytest.raises(ApiError) as e_imm:
        sr.validate("solve.consensus", "majority")
    assert e_imm.value.status == 400


def test_validate_enforces_strict_types_bounds_and_hard_max():
    with pytest.raises(ApiError) as e_bool:
        sr.validate("solve.samples_k", True)
    assert e_bool.value.status == 400

    assert sr.validate("solve.samples_k", 3) == 3
    with pytest.raises(ApiError):
        sr.validate("solve.samples_k", 0)
    with pytest.raises(ApiError):
        sr.validate("solve.samples_k", 99)

    custom_spec = sr.Spec(int, 5, "Chỉ gắn hard_max không có maximum", minimum=1, maximum=None, hard_max=10)
    with patch.dict(sr.REGISTRY, {"custom.hard_cap_only": custom_spec}):
        assert sr.validate("custom.hard_cap_only", 8) == 8
        with pytest.raises(ApiError) as e_cap:
            sr.validate("custom.hard_cap_only", 11)
        assert e_cap.value.status == 400
        assert "trần an toàn" in e_cap.value.message

    assert sr.validate("weekly.close_requires_cutoff", True) is True


def test_validate_weekly_question_count_and_enum_choices():
    assert sr.validate("weekly.question_count", {"1": 5, "3": 2}) == {"1": 5, "2": 0, "3": 2}

    for invalid_dict in ({}, {"1": 0, "2": 0, "3": 0}, {"1": -1}, {"4": 5}, {"1": 60, "2": 50}, {"1": True}):
        with pytest.raises(ApiError):
            sr.validate("weekly.question_count", invalid_dict)

    assert sr.validate("review.approval_mode", "calibrated") == "calibrated"
    assert sr.validate("review.approval_mode", "strict") == "strict"
    with pytest.raises(ApiError):
        sr.validate("review.approval_mode", "lenient")
