"""Unit tests cho `backend/app/config.py` (nạp biến môi trường & cache Settings)."""
from __future__ import annotations

from app import config


def test_paths_and_settings_defaults_and_env_override(monkeypatch):
    assert config.BACKEND_DIR.name == "backend"
    assert config.REPO_ROOT == config.BACKEND_DIR.parent

    config.get_settings.cache_clear()
    try:
        monkeypatch.setenv("APP_TIMEZONE", "UTC")
        monkeypatch.setenv("WORKER_POLL_SECONDS", "1.5")
        monkeypatch.setenv("STATEMENT_TIMEOUT_MS", "5000")
        s1 = config.get_settings()
        s2 = config.get_settings()
        assert s1 is s2
        assert s1.app_timezone == "UTC"
        assert s1.worker_poll_seconds == 1.5
        assert s1.statement_timeout_ms == 5000
        assert s1.jwt_algorithm == "HS256"
        assert s1.seed_path == config.BACKEND_DIR / "seed" / "core_seed.json"
    finally:
        config.get_settings.cache_clear()
