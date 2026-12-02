"""Unit tests cho `ai/main.py` (kiểm tra cặp kỹ năng × độ khó hợp lệ & ràng buộc cấu hình ngưỡng trùng lặp)."""
from __future__ import annotations

from unittest.mock import patch

import pytest

import main as arena


def test_feasible_pairs_and_check_feasible_block_zero_quota_combinations():
    rules = {
        "quota_matrix": {
            "S1": {"easy": 10, "medium": 0, "hard": 0},
            "S5": {"easy": 0, "medium": 5, "hard": 5},
        }
    }
    pairs = arena.feasible_pairs(rules)
    assert pairs == {"S1": {"easy"}, "S5": {"medium", "hard"}}

    arena.check_feasible(rules, {"skill": "S1", "difficulty": "easy"})
    with pytest.raises(ValueError, match="S1 chi hop le voi: easy"):
        arena.check_feasible(rules, {"skill": "S1", "difficulty": "hard"})


def test_load_config_validates_provider_and_duplicate_threshold_order():
    valid_env = {
        "AI_PROVIDER": "ollama",
        "MODEL_NAME": "llama3",
        "OLLAMA_HOST": "http://localhost:11434",
        "MAX_RETRIES": "2",
        "STATEMENT_TIMEOUT_MS": "2000",
        "MAX_RESULT_ROWS": "1000",
        "OLLAMA_TIMEOUT_SECONDS": "60",
        "OLLAMA_CONTEXT_SIZE": "4096",
        "DUPLICATE_REVIEW": "0.65",
        "DUPLICATE_HIGH": "0.80",
    }
    with patch.object(arena, "dotenv_values", return_value={}), patch.dict(arena.os.environ, valid_env, clear=True):
        cfg = arena.load_config()
        assert cfg["DUPLICATE_REVIEW"] == 0.65 and cfg["DUPLICATE_HIGH"] == 0.80

    # Ngưỡng review > high -> ném ValueError
    inverted_env = {**valid_env, "DUPLICATE_REVIEW": "0.90", "DUPLICATE_HIGH": "0.75"}
    with patch.object(arena, "dotenv_values", return_value={}), patch.dict(arena.os.environ, inverted_env, clear=True):
        with pytest.raises(ValueError, match="Nguong duplicate"):
            arena.load_config()
