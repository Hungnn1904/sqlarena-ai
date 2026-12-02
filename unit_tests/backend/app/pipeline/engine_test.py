"""Unit tests cho `backend/app/pipeline/engine.py` (cổng apithat.dev, lọc model, tách JSON & sổ cái LLM)."""
from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from unittest.mock import patch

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


def test_url_normalization_key_masking_and_clean_json_extraction():
    assert eng._normalize_apithat_base(None) == "https://apithat.dev/v1"
    assert eng._normalize_apithat_base("https://apithat.dev") == "https://apithat.dev/v1"
    assert eng._normalize_apithat_base("https://apithat.dev/v1/") == "https://apithat.dev/v1"

    assert eng._mask_secret("") is None
    assert eng._mask_secret("sk-your-demo-key") is None
    assert eng._mask_secret("1234567890") == "***"
    assert eng._mask_secret("sk-live-1234567890abcdef") == "sk-l...cdef"

    assert json.loads(eng._extract_clean_json("```json\n{\"ok\": true}\n```")) == {"ok": True}
    assert json.loads(eng._extract_clean_json(" commentary before {\"a\": 1} trailing ")) == {"a": 1}
    assert eng._extract_clean_json("{broken json}") == "{broken json}"


def test_probe_apithat_key_filters_non_text_models_and_maps_http_errors():
    with pytest.raises(ValueError, match="APITHAT_API_KEY"):
        eng.probe_apithat_key("short")

    payload = json.dumps({
        "data": [
            {"id": "text-embedding-3-large"},
            {"id": "whisper-large"},
            {"id": "gpt-6.1-terra"},
            {"id": "gpt-5.6-sol"},
            {"id": "custom-sql-model"},
        ]
    })
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(payload)) as mock_open:
        models = eng.probe_apithat_key("sk-valid-1234567890abcdef")
        assert models == ["gpt-5.6-sol", "gpt-6.1-terra", "custom-sql-model"]
        # Lần gọi thứ 2 trong 300s lấy từ bộ nhớ đệm, không mở lại kết nối HTTP
        assert eng.probe_apithat_key("sk-valid-1234567890abcdef") == models
        assert mock_open.call_count == 1

    eng.clear_runtime_gateway_override()
    err_401 = urllib.error.HTTPError("https://apithat.dev/v1/models", 401, "Unauthorized", hdrs=None, fp=None)
    try:
        with patch("urllib.request.urlopen", side_effect=err_401):
            with pytest.raises(ValueError, match="401"):
                eng.probe_apithat_key("sk-expired-1234567890abcdef")
    finally:
        err_401.close()

    err_503 = urllib.error.HTTPError("https://apithat.dev/v1/models", 503, "Unavailable", hdrs=None, fp=None)
    try:
        with patch("urllib.request.urlopen", side_effect=err_503):
            with pytest.raises(ValueError, match="503"):
                eng.probe_apithat_key("sk-servererr-1234567890abcdef")
    finally:
        err_503.close()


def test_gateway_request_handles_sse_stream_claude_messages_and_non_dict_rejection(tmp_path: Path):
    env_file = tmp_path / ".env"
    env_file.write_text("KEEP=1\nAPITHAT_MODEL=old\n", encoding="utf-8")
    eng._upsert_env_secret(env_file, {"APITHAT_MODEL": "gpt-5.6-sol", "NEW_KEY": "val"})
    saved = env_file.read_text(encoding="utf-8")
    assert "KEEP=1" in saved and "APITHAT_MODEL=gpt-5.6-sol" in saved and "NEW_KEY=val" in saved

    cfg = {"APITHAT_API_KEY": "sk-live-abcdef1234567890", "APITHAT_BASE_URL": "https://apithat.dev/v1"}
    sse = (
        'data: {"choices":[{"delta":{"content":"{\\"sql\\": "}}]}\n'
        'data: {"choices":[{"delta":{"content":"\\"SELECT 1\\"}"}}]}\n'
        "data: [DONE]\n"
    )
    models_resp = _FakeHttpResp(json.dumps({"data": [{"id": "gpt-5.6-sol"}]}))
    with patch("urllib.request.urlopen", side_effect=[models_resp, _FakeHttpResp(sse)]):
        out = eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "Write SQL", "format": {"properties": {"sql": {"type": "string"}}}})
        assert out["done"] is True and json.loads(out["response"]) == {"sql": "SELECT 1"}

    # Mảng JSON `[1, 2]` không phải JSON object -> bị từ chối sau khi thử hết candidate
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp('{"choices":[{"message":{"content":"[1,2]"}}]}')):
        with pytest.raises(ValueError, match="Gateway apithat.dev error"):
            eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "Write SQL"})


def test_ledgered_request_enforces_context_and_records_timeout_vs_success():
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

    def _timeout_transport(*_a, **_k):
        raise TimeoutError("Request timeout after 75s")

    eng.set_transport(_timeout_transport)
    with eng.llm_context(job_id=1, draft_id=2, stage="solve_b", prompt_name="p", prompt_version="v1"):
        with pytest.raises(TimeoutError):
            eng.ledgered_request({}, "/api/generate", {"prompt": "hi"})
    assert [e[1] for e in events] == ["running", "timed_out"]
    eng.set_transport(None)
