"""Unit tests cho `backend/app/errors.py` (cấu trúc lỗi chuẩn OpenAPI & bộ xử lý ngoại lệ FastAPI)."""
from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from app.errors import ApiError, bad_request, conflict, install_handlers, not_found


class _ItemBody(BaseModel):
    qty: int = Field(ge=1)


def _make_error_test_app() -> FastAPI:
    app = FastAPI()
    install_handlers(app)

    @app.get("/api-err")
    def raise_api_err():
        raise ApiError(429, "RATE_LIMITED", "Quá giới hạn", {"limit": 10}, headers={"Retry-After": "60"})

    @app.post("/validate")
    def validate_body(body: _ItemBody):
        return {"qty": body.qty}

    @app.get("/http/{code}")
    def raise_http(code: int):
        raise HTTPException(status_code=code, detail=f"status-{code}")

    @app.get("/crash")
    def raise_crash():
        raise RuntimeError("db socket closed")

    return app


def test_helper_constructors_preserve_status_code_and_details():
    nf = not_found("Không thấy bản ghi")
    assert (nf.status, nf.code, nf.message, nf.details) == (404, "NOT_FOUND", "Không thấy bản ghi", {})

    cf = conflict("DUPLICATE_SLUG", "Đã tồn tại", {"slug": "s1"})
    assert (cf.status, cf.code, cf.details) == (409, "DUPLICATE_SLUG", {"slug": "s1"})

    br = bad_request("Sai tham số", {"field": "difficulty"})
    assert (br.status, br.code, br.details) == (400, "VALIDATION_ERROR", {"field": "difficulty"})


def test_exception_handlers_map_api_validation_http_and_crash_uniformly():
    client = TestClient(_make_error_test_app(), raise_server_exceptions=False)

    r_api = client.get("/api-err")
    assert r_api.status_code == 429
    assert r_api.headers["Retry-After"] == "60"
    assert r_api.json() == {"code": "RATE_LIMITED", "message": "Quá giới hạn", "details": {"limit": 10}}

    r_val = client.post("/validate", json={"qty": 0})
    assert r_val.status_code == 400
    assert r_val.json()["code"] == "VALIDATION_ERROR"
    assert r_val.json()["details"]["errors"][0]["loc"] == ["body", "qty"]

    for status_code, expected_code in ((401, "UNAUTHORIZED"), (403, "FORBIDDEN"), (404, "NOT_FOUND"), (418, "HTTP_ERROR")):
        r_http = client.get(f"/http/{status_code}")
        assert r_http.status_code == status_code
        assert r_http.json()["code"] == expected_code

    r_crash = client.get("/crash")
    assert r_crash.status_code == 500
    assert r_crash.json()["code"] == "INTERNAL_ERROR"
    assert "db socket closed" in r_crash.json()["message"]
