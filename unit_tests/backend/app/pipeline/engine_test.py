"""Unit tests cho `backend/app/pipeline/engine.py` (cổng apithat.dev, nén prompt, xoay vòng model & sổ cái LLM)."""
from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.pipeline import engine as eng


class _FakeHttpResp:
    def __init__(self, body: str):
        self._data = body.encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


_FAKE_KEY_LIVE = "sk-" + "live-1234567890abcdef"
_FAKE_KEY_HEX = "sk-" + "live-abcdef1234567890"
_FAKE_KEY_VALID = "sk-" + "valid-1234567890abcdef"
_FAKE_KEY_EXPIRED = "sk-" + "expired-1234567890abcdef"
_FAKE_KEY_SERVERERR = "sk-" + "servererr-1234567890abcdef"
_FAKE_KEY_NETERR = "sk-" + "neterr-1234567890abcdef"


def test_url_normalization_key_masking_and_clean_json_extraction():
    assert eng._normalize_apithat_base(None) == "https://apithat.dev/v1"
    assert eng._normalize_apithat_base("https://apithat.dev") == "https://apithat.dev/v1"
    assert eng._normalize_apithat_base("https://apithat.dev/v1/") == "https://apithat.dev/v1"

    assert eng._mask_secret("") is None
    assert eng._mask_secret("sk-your-demo-key") is None
    assert eng._mask_secret("1234567890") == "***"
    assert eng._mask_secret(_FAKE_KEY_LIVE) == "sk-l...cdef"

    assert json.loads(eng._extract_clean_json("```json\n{\"ok\": true}\n```")) == {"ok": True}
    assert json.loads(eng._extract_clean_json(" commentary before {\"a\": 1} trailing ")) == {"a": 1}
    assert eng._extract_clean_json("{broken json}") == "{broken json}"
    assert eng._extract_clean_json("plain text no braces") == "plain text no braces"


def test_merged_env_set_runtime_gateway_key_status_and_load_config(tmp_path: Path, monkeypatch):
    fake_repo = tmp_path / "repo"
    fake_backend = fake_repo / "backend"
    fake_runtime = fake_repo / ".runtime"
    fake_backend.mkdir(parents=True)
    fake_runtime.mkdir(parents=True)
    (fake_backend / ".env").write_text(
        "# comment\nKEEP=1\nCATALOG_DB_USER=\nCATALOG_DB_PASSWORD=\nENTERPRISE_DB_USER=ent_u\nENTERPRISE_DB_PASSWORD=ent_p\n",
        encoding="utf-8",
    )
    (fake_runtime / "gateway.env").write_text("APITHAT_MODEL=gpt-6-sol\n", encoding="utf-8")

    monkeypatch.delenv("CATALOG_DB_USER", raising=False)
    monkeypatch.delenv("CATALOG_DB_PASSWORD", raising=False)
    monkeypatch.delenv("ENTERPRISE_DB_USER", raising=False)
    monkeypatch.delenv("ENTERPRISE_DB_PASSWORD", raising=False)
    monkeypatch.delenv("APITHAT_API_KEY", raising=False)

    with (
        patch.object(eng, "REPO_ROOT", fake_repo),
        patch.object(eng, "BACKEND_DIR", fake_backend),
        patch.object(eng.Path, "home", return_value=tmp_path / "nohome"),
    ):
        merged = eng._merged_env()
        assert merged["CATALOG_DB_USER"] == "ent_u"
        assert merged["CATALOG_DB_PASSWORD"] == "ent_p"

        st_unconf = eng.get_gateway_status()
        assert st_unconf["configured"] is False and st_unconf["valid"] is False

        models_json = json.dumps({"data": [{"id": "gpt-5.6-sol"}, {"id": "whisper-1"}]})
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(models_json)):
            info = eng.set_runtime_gateway_key(_FAKE_KEY_LIVE, persist_env=True)
            assert info["valid"] is True and info["preferred_model"] == "gpt-5.6-sol"
            st_ok = eng.get_gateway_status()
            assert st_ok["valid"] is True

        # Nhánh chịu lỗi OSError khi chmod / mkdir + tự chuyển model cũ sang model sống & giữ nguyên auto-rotate
        with (
            patch("urllib.request.urlopen", return_value=_FakeHttpResp(models_json)),
            patch.object(eng.os, "chmod", side_effect=OSError("ro fs")),
            patch.object(Path, "mkdir", side_effect=OSError("ro dir")),
        ):
            fb = eng.set_runtime_gateway_key(_FAKE_KEY_LIVE, preferred_model="gpt-6.1-terra", persist_env=True)
            assert fb["preferred_model"] == "gpt-5.6-sol"
            ar = eng.set_runtime_gateway_key(_FAKE_KEY_LIVE, preferred_model="auto-rotate", persist_env=False)
            assert ar["preferred_model"] == "auto-rotate" and eng.get_gateway_status()["preferred_model"] == "auto-rotate"

        # get_gateway_status khi probe báo lỗi
        with patch.object(eng, "probe_apithat_key", side_effect=ValueError("expired key")):
            st_bad = eng.get_gateway_status()
            assert st_bad["configured"] is True and st_bad["valid"] is False and "expired key" in st_bad["error"]

        orig_dv = eng.arena.dotenv_values
        try:
            with patch.object(eng.rv, "load_review_config", return_value={"MAX_RETRIES": 5, "REVIEW_REPAIR_ROUNDS": 3}):
                cfg = eng.load_engine_config({"CUSTOM": 1})
            assert cfg["MAX_RETRIES"] == 2
            assert cfg["REVIEW_REPAIR_ROUNDS"] == 1
            assert cfg["MODEL_NAME"] == "llama3"
            assert cfg["APITHAT_API_KEY"] == _FAKE_KEY_LIVE
        finally:
            eng.arena.dotenv_values = orig_dv


def test_probe_apithat_key_filters_models_and_maps_http_and_network_errors():
    with pytest.raises(ValueError, match="APITHAT_API_KEY"):
        eng.probe_apithat_key("short")

    payload = json.dumps({
        "data": [
            {"id": "text-embedding-3-large"},
            {"id": "gpt-6.1-terra"},
            {"id": "gpt-5.6-sol"},
            {"id": "custom-sql-model"},
        ]
    })
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(payload)) as mock_open:
        models = eng.probe_apithat_key(_FAKE_KEY_VALID)
        assert models == ["gpt-6.1-terra", "gpt-5.6-sol", "custom-sql-model"]
        assert eng.probe_apithat_key(_FAKE_KEY_VALID) == models
        assert mock_open.call_count == 1

    eng.clear_runtime_gateway_override()
    err_401 = urllib.error.HTTPError("https://apithat.dev/v1/models", 401, "Unauthorized", hdrs=None, fp=None)
    try:
        with patch("urllib.request.urlopen", side_effect=err_401):
            with pytest.raises(ValueError, match="401"):
                eng.probe_apithat_key(_FAKE_KEY_EXPIRED)
    finally:
        err_401.close()

    err_503 = urllib.error.HTTPError("https://apithat.dev/v1/models", 503, "Unavailable", hdrs=None, fp=None)
    try:
        with patch("urllib.request.urlopen", side_effect=err_503):
            with pytest.raises(ValueError, match="503"):
                eng.probe_apithat_key(_FAKE_KEY_SERVERERR)
    finally:
        err_503.close()

    with patch("urllib.request.urlopen", side_effect=urllib.error.URLError("DNS lookup failed")):
        with pytest.raises(ValueError, match="Lỗi mạng"):
            eng.probe_apithat_key(_FAKE_KEY_NETERR)


def test_gateway_request_passthrough_tags_prompt_compaction_and_claude_messages(monkeypatch):
    monkeypatch.delenv("APITHAT_API_KEY", raising=False)
    with (
        patch.object(eng, "_merged_env", return_value={}),
        patch.object(eng, "_raw_ollama_request", return_value={"raw": True}) as m_raw,
    ):
        assert eng.gateway_or_ollama_request({}, "/api/generate", {"prompt": "hi"}) == {"raw": True}
        assert m_raw.call_count == 1

    cfg = {"APITHAT_API_KEY": _FAKE_KEY_HEX, "APITHAT_BASE_URL": "https://apithat.dev/v1"}
    tags = eng.gateway_or_ollama_request(cfg, "/api/tags")
    assert any(m["name"] == "llama3" for m in tags["models"])

    with patch.object(eng, "_raw_ollama_request", return_value={"ver": "0.1"}) as m_ver:
        assert eng.gateway_or_ollama_request(cfg, "/api/version") == {"ver": "0.1"}
        m_ver.assert_called_once()

    # 1) Model A prompt compaction + SSE keepalive/malformed line
    ctx_payload = {
        "world_schema": {
            "tables": [{"table": "orders", "columns": [{"name": "order_id"}]}],
            "fk_relations": [{"table_name": "orders", "columns": ["order_id"], "referenced_table": "orders", "referenced_columns": ["order_id"]}],
            "context_group": {"domain": "Sales", "min_tables": 1, "max_tables": 2, "primary_tables": ["orders"]},
        },
        "source_references": [{"goal_to_avoid": "Liệt kê đơn hàng cũ"}],
    }
    prompt_a = (
        'TASK: {"skill": "S2", "difficulty": "medium"}\n'
        f"CONTEXT:\n{json.dumps(ctx_payload)}\n\nPREVIOUS ATTEMPT FAILED: missing col\n\nOUTPUT OBJECT: {{}}"
    )
    sse = (
        ": keepalive\n"
        "data: {not-valid-json}\n"
        'data: {"choices":[{"delta":{"content":"{\\"title\\": \\"T\\""}}]}\n'
        'data: {"choices":[{"delta":{"content":", \\"ok\\": true}"}}]}\n'
        "data: [DONE]\n"
    )
    with (
        patch.object(eng, "probe_apithat_key", side_effect=RuntimeError("probe blip")),
        patch("urllib.request.urlopen", return_value=_FakeHttpResp(sse)),
    ):
        out_a = eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": prompt_a, "format": {"properties": {"title": {"type": "string"}}}})
        assert out_a["model"] == "llama3" and json.loads(out_a["response"])["ok"] is True

    # 2) Model B solver prompt compaction + Anthropic claude-* messages endpoint
    prompt_b = "Head\n\nNORMALIZED QUESTION CONTRACT\nold\n\nSQL RULES:\nrules\n\nSOLVED EXAMPLES\nex\n\nReturn only JSON:\n{}"
    anth_body = json.dumps({"content": [{"type": "text", "text": '{"sql": "SELECT 1"}'}]})
    cfg_claude = {**cfg, "APITHAT_MODEL": "claude-sonnet-5-5"}
    with (
        patch.object(eng, "probe_apithat_key", return_value=["gpt-5.6-sol"]),
        patch("urllib.request.urlopen", return_value=_FakeHttpResp(anth_body)),
    ):
        out_b = eng.gateway_or_ollama_request(cfg_claude, "/api/generate", {"prompt": prompt_b})
        assert out_b["model"] == "qwen2.5-coder:7b" and json.loads(out_b["response"]) == {"sql": "SELECT 1"}

    # 3) Auditor prompt compaction + non-stream JSON response + fallback malformed JSON prompts
    audit_in = {"query_contract": {"question_lines": ["Trả về cột order_id"]}, "candidate_sql": "SELECT order_id FROM orders"}
    prompt_aud = "AUDIT INPUT JSON:\n" + json.dumps(audit_in)
    non_stream = json.dumps({"choices": [{"message": {"content": '{"verdict": "pass"}'}}]})
    with (
        patch.object(eng, "probe_apithat_key", return_value=["gpt-5.6-sol"]),
        patch("urllib.request.urlopen", return_value=_FakeHttpResp(non_stream)),
    ):
        out_aud = eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": prompt_aud, "format": {"properties": {"verdict": {"type": "string"}}}})
        assert json.loads(out_aud["response"]) == {"verdict": "pass"}

    for broken_prompt in (
        "CONTEXT:\n{bad\n\nOUTPUT OBJECT",
        "H\n\nSQL RULES:\nr\n\nNORMALIZED QUESTION CONTRACT\nc\n\nSOLVED EXAMPLES\ne\n\nReturn only JSON:\n{}",
        "AUDIT INPUT JSON:\n{bad",
    ):
        with (
            patch.object(eng, "probe_apithat_key", return_value=["gpt-5.6-sol"]),
            patch("urllib.request.urlopen", return_value=_FakeHttpResp(non_stream)),
        ):
            assert eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": broken_prompt})["done"] is True

    with (
        patch.object(eng, "probe_apithat_key", return_value=["gpt-5.6-sol"]),
        patch("urllib.request.urlopen", return_value=_FakeHttpResp('{"choices":[{"message":{"content":"[1,2]"}}]}')),
    ):
        with pytest.raises(ValueError, match="Gateway apithat.dev error"):
            eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "Write SQL", "format": {"properties": {"sql": {}}}})

    # 4) Stale preferred_model ('gpt-5.6-sol') skipped automatically when key pool only exposes gpt-6.* models
    sent_models: list[str] = []

    def _capture_open(req, timeout=75):
        sent_models.append(json.loads(req.data.decode("utf-8"))["model"])
        return _FakeHttpResp(non_stream)

    with (
        patch.object(eng, "probe_apithat_key", return_value=["gpt-6.1-sol", "gpt-6-sol"]),
        patch("urllib.request.urlopen", side_effect=_capture_open),
    ):
        eng.gateway_or_ollama_request({**cfg, "APITHAT_MODEL": "gpt-5.6-sol"}, "/api/generate", {"prompt": "SELECT 1"})
    assert sent_models == ["gpt-6-sol"]

    # 5) Instant fallback on primary model failure + sticky promotion of the proven most-stable model on next call
    eng.clear_runtime_gateway_override()
    attempted_models: list[str] = []

    def _flaky_primary_open(req, timeout=45):
        mdl = json.loads(req.data.decode("utf-8"))["model"]
        attempted_models.append(mdl)
        if mdl == "gpt-6.1-terra":
            raise TimeoutError("primary model timed out")
        return _FakeHttpResp(non_stream)

    assert eng.resolve_role_models(["gpt-6.1-terra", "gpt-6.1-sol", "gpt-6-sol", "gpt-6-astra"]) == ("gpt-6.1-sol", "gpt-6-sol")
    assert eng.resolve_role_models(["gpt-5.6-sol"], "claude-sonnet-5-5") == ("claude-sonnet-5-5", "claude-sonnet-5-5")

    with (
        patch.object(eng, "probe_apithat_key", return_value=["gpt-6.1-terra", "gpt-6-sol"]),
        patch("urllib.request.urlopen", side_effect=_flaky_primary_open),
    ):
        first_res = eng.gateway_or_ollama_request(
            cfg, "/api/generate", {"prompt": "SELECT 1", "format": {"properties": {"title": {"type": "string"}}}}
        )
        assert first_res["gateway_model"] == "gpt-6-sol"
        assert attempted_models == ["gpt-6.1-terra", "gpt-6-sol"]

        # Next call goes straight to proven stable gpt-6-sol without hitting quarantined gpt-6.1-terra
        attempted_models.clear()
        second_res = eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "SELECT 2"})
        assert second_res["gateway_model"] == "gpt-6-sol"
        assert attempted_models == ["gpt-6-sol"]

        # AI Coach live gateway helper uses the same best-model + instant fallback router
        coach_json = json.dumps({
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "headline": "AI Coach Live",
                        "clean_score": 94,
                        "insights": ["Chọn đúng cột cần thiết"],
                        "suggested_sql": "SELECT order_id FROM orders ORDER BY order_id ASC;",
                        "interview_q": "Index nào tối ưu?",
                        "interview_answer": "Dùng B-Tree trên order_id.",
                    })
                }
            }]
        })
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(coach_json)):
            live_coach = eng.call_ai_coach_gateway(
                question_row={"question_id": 7, "title": "Đơn hàng", "question": "Liệt kê mã đơn", "difficulty": 1, "tables_used": ["orders"], "compare_mode": "ordered"},
                expected_columns=["order_id"],
                raw_sql="SELECT * FROM orders",
                mode="interview",
                prompt="Tối ưu",
                error_context=None,
                config=cfg,
            )
            assert live_coach is not None
            assert live_coach["model_used"] == "gpt-6-sol"
            assert live_coach["clean_score"] == 94
            assert live_coach["interview_q"] == "Index nào tối ưu?"

        # When gateway raises or key is missing -> call_ai_coach_gateway returns None gracefully (never raises)
        assert eng.call_ai_coach_gateway({"title": "T"}, ["id"], "SELECT 1", "review", config={"APITHAT_API_KEY": ""}) is None
        with patch("urllib.request.urlopen", side_effect=RuntimeError("gateway down")):
            assert eng.call_ai_coach_gateway({"title": "T"}, ["id"], "SELECT 1", "review", config=cfg) is None

        # HTTP 401 key failure short-circuits immediately without poisoning per-model health stats
        eng.clear_runtime_gateway_override()
        err_401_chat = urllib.error.HTTPError("https://apithat.dev/v1/chat/completions", 401, "Unauthorized", hdrs=None, fp=None)
        with patch("urllib.request.urlopen", side_effect=err_401_chat):
            with pytest.raises(ValueError, match="401"):
                eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "SELECT 1"})
        assert eng.mr.GLOBAL_STABILITY_TRACKER.snapshot(["gpt-6.1-terra"])[0]["failure_count"] == 0
    eng.clear_runtime_gateway_override()


def test_ledgered_request_concurrency_tags_bypass_and_timeout_vs_success():
    eng.set_concurrency(3)
    eng.set_transport(lambda *_a, **_k: {"models": []})
    assert eng.ledgered_request({}, "/api/tags") == {"models": []}
    eng.set_transport(None)

    with pytest.raises(RuntimeError, match="fail closed"):
        eng.ledgered_request({}, "/api/generate", {"prompt": "SELECT 1"})

    events: list[tuple] = []
    eng.install_ledger(
        reserve=lambda ctx, meta: 101,
        finish=lambda cid, st, info=None: events.append((cid, st, (info or {}).get("error_code"))),
    )
    eng.set_transport(lambda *_a, **_k: {"prompt_eval_count": 20, "eval_count": 10, "response": "{}"})
    with eng.llm_context(job_id=1, draft_id=2, stage="model_a", prompt_name="p", prompt_version="v1"):
        res = eng.ledgered_request({}, "/api/generate", {"prompt": "hi"})
        assert res["eval_count"] == 10
    assert [e[1] for e in events] == ["running", "succeeded"]

    events.clear()
    eng.set_transport(MagicMock(side_effect=TimeoutError("Request timeout after 75s")))
    with eng.llm_context(job_id=1, draft_id=2, stage="solve_b", prompt_name="p", prompt_version="v1"):
        with pytest.raises(TimeoutError):
            eng.ledgered_request({}, "/api/generate", {"prompt": "hi"})
    assert [e[1] for e in events] == ["running", "timed_out"]
    eng.set_transport(None)
