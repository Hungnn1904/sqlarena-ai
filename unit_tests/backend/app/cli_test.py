"""Unit tests cho `backend/app/cli.py` (điều phối các lệnh quản trị & worker CLI)."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app import cli, db, security, seed, worker
from app.pipeline import catalog
from app.pipeline import engine as eng


@contextmanager
def _fake_begin():
    yield "FAKE_CONN"


def test_cli_migrate_seed_seed_demo_and_token(capsys):
    with patch.object(cli.subprocess, "call", return_value=0) as mock_call:
        assert cli.main(["migrate"]) == 0
        mock_call.assert_called_once()

    with patch.object(db, "begin", _fake_begin), patch.object(seed, "seed_core", return_value={"world_id": 1}) as m_sc:
        assert cli.main(["seed"]) == 0
        m_sc.assert_called_once_with("FAKE_CONN")

    with patch.object(db, "begin", _fake_begin), patch.object(seed, "seed_demo_live", return_value={"users": 5}) as m_sd:
        assert cli.main(["seed-demo"]) == 0
        m_sd.assert_called_once_with("FAKE_CONN")

    with patch.object(security, "make_token", return_value="jwt-dev-tok") as m_tok:
        assert cli.main(["token", "--user-id", "7"]) == 0
        m_tok.assert_called_once_with(7, 30)
    assert "jwt-dev-tok" in capsys.readouterr().out


def test_cli_create_admin_handles_new_and_existing_email(capsys):
    with patch.object(db, "begin", _fake_begin), patch.object(db, "q1", return_value={"user_id": 11}) as m_q1:
        assert cli.main(["create-admin", "--email", "a@ptit.edu.vn", "--username", "admin1"]) == 0
        assert m_q1.call_count == 1

    with patch.object(db, "begin", _fake_begin), patch.object(db, "q1", side_effect=[None, {"user_id": 12}]) as m_q1_dup:
        assert cli.main(["create-admin", "--email", "a@ptit.edu.vn", "--username", "admin1"]) == 0
        assert m_q1_dup.call_count == 2
    assert "user_id = 12" in capsys.readouterr().out


def test_cli_check_worker_and_fallback_unknown_command(capsys):
    fake_ds = [SimpleNamespace(ref="enterprise/base", version="1234567890abcdef")]
    with (
        patch.object(eng, "load_engine_config", return_value={"WORLD_ID": "enterprise_v1"}),
        patch.object(db, "begin", _fake_begin),
        patch.object(catalog, "load_engine_data", return_value={"worlds": []}) as m_load,
        patch.object(catalog, "verify_catalog") as m_verify,
        patch.object(eng.rv, "build_datasets", return_value=fake_ds),
        patch.object(eng.arena, "check_ollama", return_value={"available": True}),
    ):
        assert cli.main(["check"]) == 0
        m_load.assert_called_once_with("FAKE_CONN", "enterprise_v1")
        m_verify.assert_called_once()
    assert "Core + schema Enterprise: OK" in capsys.readouterr().out

    fake_worker = MagicMock()
    fake_worker.run_once.return_value = {"job": None, "reviewed": []}
    with patch.object(worker, "Worker", return_value=fake_worker):
        assert cli.main(["worker", "--once"]) == 0
        fake_worker.run_once.assert_called_once()
        assert cli.main(["worker"]) == 0
        fake_worker.run_forever.assert_called_once()

    with patch.object(argparse.ArgumentParser, "parse_args", return_value=SimpleNamespace(cmd="unknown")):
        assert cli.main([]) == 1
