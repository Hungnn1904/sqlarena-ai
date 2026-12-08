"""Cấu hình chung cho bộ Unit Test độc lập (`unit_tests/`).

Đặc điểm:
- Tự động nạp `backend/` và `ai/` vào `sys.path`.
- Chạy độc lập 100% trong bộ nhớ (không yêu cầu bật Docker hay PostgreSQL thật).
- Thiết lập khóa JWT >= 32 bytes chuẩn RFC 7518 và khôi phục sạch toàn bộ singleton sau mỗi test.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
AI_DIR = REPO_ROOT / "ai"

for p in (str(BACKEND_DIR), str(AI_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("JWT_SECRET", "unit-test-jwt-secret-key-minimum-32-bytes-long!!")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/sqlarena_unit_stub")
os.environ.setdefault("SQLARENA_OFFLINE_TESTS", "1")


def _reset_engine_singletons() -> None:
    from app.pipeline import engine as eng

    eng.clear_runtime_gateway_override()
    eng.set_transport(None)
    eng._reserve = None
    eng._finish = None
    eng.arena.ollama_request = eng._raw_ollama_request


@pytest.fixture(autouse=True)
def _reset_gateway_runtime_state():
    env_snapshot = os.environ.copy()
    _reset_engine_singletons()
    try:
        yield
    finally:
        os.environ.clear()
        os.environ.update(env_snapshot)
        _reset_engine_singletons()
