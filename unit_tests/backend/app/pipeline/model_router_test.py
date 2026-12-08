"""Unit tests cho `backend/app/pipeline/model_router.py` (xếp hạng độ ổn định model, circuit-breaker cooldown & instant fallback)."""
from __future__ import annotations

from app.pipeline import model_router as mr


def test_stability_tracker_promotes_most_stable_model_and_quarantines_failures():
    tracker = mr.ModelStabilityTracker()
    pool = ["gpt-6.1-terra", "gpt-6.1-sol", "gpt-6-sol", "gpt-6-astra"]

    # Ban đầu ưu tiên model Frontier mạnh nhất (gpt-6.1-terra) thay vì xoay vòng ngẫu nhiên
    assert tracker.rank_candidates(pool, preferred_model="auto-rotate", now=100.0) == pool
    assert tracker.most_stable_model(pool, now=100.0) == "gpt-6.1-terra"

    # Khi model #1 gặp lỗi -> đưa vào cooldown ngay lập tức và tự đẩy model kế tiếp lên #1
    tracker.record_failure("gpt-6.1-terra", "HTTP 503 Service Unavailable", now=101.0)
    ranked_after_fail = tracker.rank_candidates(pool, preferred_model="auto-rotate", now=102.0)
    assert ranked_after_fail[0] == "gpt-6.1-sol"
    assert ranked_after_fail[-1] == "gpt-6.1-terra"
    assert tracker.most_stable_model(pool, now=102.0) == "gpt-6.1-sol"

    # Model fallback (gpt-6.1-sol) chạy ổn định nhiều lượt -> điểm ổn định thực nghiệm vượt lên dẫn đầu ngay cả sau khi hết cooldown
    for i in range(4):
        tracker.record_success("gpt-6.1-sol", latency_ms=4100, now=110.0 + i)
    ranked_post_cooldown = tracker.rank_candidates(pool, preferred_model="auto-rotate", now=500.0)
    assert ranked_post_cooldown[0] == "gpt-6.1-sol"
    assert tracker.most_stable_model(pool, now=500.0) == "gpt-6.1-sol"

    # Nếu preferred_model cụ thể được chỉ định và đang khỏe -> ưu tiên đầu, nhưng khi lỗi vẫn tự fallback sang model ổn định nhất
    assert tracker.rank_candidates(pool, preferred_model="gpt-6-sol", now=501.0)[0] == "gpt-6-sol"
    tracker.record_failure("gpt-6-sol", "Timeout 35s", now=502.0)
    assert tracker.rank_candidates(pool, preferred_model="gpt-6-sol", now=503.0)[0] == "gpt-6.1-sol"

    # Ngay cả khi toàn bộ pool đều vừa lỗi thoáng qua -> vẫn trả đủ danh sách xếp theo thời điểm hết cooldown sớm nhất (không bao giờ rỗng)
    for m in pool:
        tracker.record_failure(m, "network blip", now=600.0)
    all_cooled = tracker.rank_candidates(pool, preferred_model="auto-rotate", now=601.0)
    assert len(all_cooled) == 4 and set(all_cooled) == set(pool)
    assert tracker.rank_candidates(pool, preferred_model="claude-sonnet-5-5", now=601.0)[0] == "claude-sonnet-5-5"

    snap = tracker.snapshot(pool, now=601.0)
    assert len(snap) == 4
    assert all("stability_score" in row and "in_cooldown" in row for row in snap)

    tracker.reset()
    assert tracker.rank_candidates([], preferred_model=None, now=700.0) == list(mr.DEFAULT_GATEWAY_MODELS)
    assert tracker.snapshot(["gpt-6.1-terra"], now=700.0)[0]["success_count"] == 0

    # AI Coach payload builder & normalizer edge cases
    body = mr.build_ai_coach_request_body(
        {"title": "T", "question": "Q", "difficulty": 2, "tables_used": ["orders"]},
        ["order_id"],
        "SELECT * FROM orders",
        "interview",
        "Gợi ý",
        "Sai cột",
    )
    assert "format" in body and "orders" in body["prompt"]
    assert mr.normalize_ai_coach_payload("not-a-dict", "review", "gpt-6.1-terra") is None  # type: ignore[arg-type]
    assert mr.normalize_ai_coach_payload({"suggested_sql": "", "insights": []}, "review", "gpt-6.1-terra") is None
    assert mr.normalize_ai_coach_payload({"suggested_sql": "SELECT 1", "insights": ["ok"]}, "interview", "gpt-6.1-terra") is None
    bad_score = mr.normalize_ai_coach_payload(
        {"suggested_sql": "SELECT 1", "insights": ["ok"], "clean_score": "nan"},
        "review",
        None,
    )
    assert bad_score is not None and bad_score["clean_score"] == 88 and bad_score["model_used"] == "apithat.dev"

    # Secret redaction in record_failure & read-only SELECT/WITH enforcement on AI Coach suggested_sql
    tracker.record_failure("gpt-6.1-terra", "Auth leaked sk-supersecretkey1234567890", now=800.0)
    err_snap = tracker.snapshot(["gpt-6.1-terra"], now=801.0)[0]["last_error"]
    assert "sk-supersecretkey" not in err_snap and "sk-***REDACTED***" in err_snap
    assert mr.is_readonly_select_sql("WITH cte AS (SELECT 1) SELECT * FROM cte;") is True
    assert mr.is_readonly_select_sql("SELECT 1; DROP TABLE users") is False
    assert mr.is_readonly_select_sql("DELETE FROM users") is False
    assert mr.is_readonly_select_sql("SELECT 1 FROM (DELETE FROM users)") is False
    assert mr.normalize_ai_coach_payload({"suggested_sql": "DROP TABLE orders;", "insights": ["bad"]}, "review", "gpt-6.1-terra") is None
