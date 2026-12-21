"""Bộ định tuyến độ ổn định Model, Nén Prompt & Instant-Fallback Circuit Breaker cho cổng AI `apithat.dev`."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
import threading
import time
from typing import Any, Callable

DEFAULT_GATEWAY_MODELS: list[str] = [
    "gpt-6.1-sol",
    "gpt-6-sol",
    "gpt-6-astra",
    "gpt-6.3-astra",
    "gpt-6.1-terra",
    "gpt-5.6-sol",
]

EXTENDED_PRIORITY_ORDER: list[str] = [
    *DEFAULT_GATEWAY_MODELS,
    "gpt-5.6-terra",
    "claude-sonnet-5-5",
    "claude-haiku-4-5",
    "deepseek-v3",
    "qwen2.5-coder",
]

AUTO_MODEL_ALIASES = frozenset({"", "auto-rotate", "auto-best", "llama3", "llama3:latest", "qwen2.5-coder:7b"})
_SECRET_TOKEN_RE = re.compile(r"sk-[A-Za-z0-9_-]{8,}")
_UNSAFE_COACH_SQL_RE = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|TRUNCATE|GRANT|REVOKE|CREATE|COPY|CALL|DO)\b",
    re.IGNORECASE,
)


def scrub_secret_tokens(text: str) -> str:
    return _SECRET_TOKEN_RE.sub("sk-***REDACTED***", str(text or ""))


def normalize_apithat_base(url: str | None) -> str:
    raw = (url or "https://apithat.dev/v1").strip().rstrip("/")
    if raw in ("https://apithat.dev", "http://apithat.dev", "https://api.apithat.dev"):
        return f"{raw}/v1"
    return raw


def mask_secret(secret: str | None) -> str | None:
    val = (secret or "").strip()
    if not val or val.startswith("sk-your-"):
        return None
    if len(val) <= 10:
        return "***"
    return f"{val[:4]}...{val[-4:]}"


def extract_clean_json(raw_text: str) -> str:
    cleaned = re.sub(r"^```(?:json)?\s*", "", (raw_text or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    first, last = cleaned.find("{"), cleaned.rfind("}")
    if first >= 0 and last > first:
        sub = cleaned[first : last + 1]
        try:
            return json.dumps(json.loads(sub), ensure_ascii=False)
        except Exception:
            return sub
    return cleaned


def is_readonly_select_sql(sql_text: str) -> bool:
    cleaned = str(sql_text or "").strip().rstrip(";").strip()
    if not cleaned or ";" in cleaned:
        return False
    upper = cleaned.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        return False
    return _UNSAFE_COACH_SQL_RE.search(cleaned) is None


@dataclass
class _ModelStats:
    success_count: int = 0
    failure_count: int = 0
    consecutive_failures: int = 0
    ewma_latency_ms: float = 0.0
    cooldown_until: float = 0.0
    last_error: str | None = None


class ModelStabilityTracker:
    """Theo dõi sức khỏe từng model theo thời gian thực (thread-safe) và xếp hạng ứng viên fallback."""

    def __init__(self, base_cooldown_sec: float = 90.0) -> None:
        self._base_cooldown_sec = base_cooldown_sec
        self._lock = threading.Lock()
        self._stats: dict[str, _ModelStats] = {}

    def reset(self) -> None:
        with self._lock:
            self._stats.clear()

    def record_success(self, model: str, latency_ms: float, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        lat = max(1.0, float(latency_ms))
        with self._lock:
            st = self._stats.setdefault(model, _ModelStats())
            st.success_count += 1
            st.consecutive_failures = 0
            st.cooldown_until = min(st.cooldown_until, t)
            st.ewma_latency_ms = lat if st.ewma_latency_ms <= 0 else (0.7 * st.ewma_latency_ms + 0.3 * lat)
            st.last_error = None

    def record_failure(self, model: str, error_text: str, now: float | None = None) -> None:
        t = time.monotonic() if now is None else now
        safe_err = scrub_secret_tokens(error_text)[:240]
        with self._lock:
            st = self._stats.setdefault(model, _ModelStats())
            st.failure_count += 1
            st.consecutive_failures += 1
            mult = min(4, st.consecutive_failures)
            st.cooldown_until = t + (self._base_cooldown_sec * mult)
            st.last_error = safe_err

    def _score_healthy(self, st: _ModelStats, prior_idx: int) -> tuple[float, float, int]:
        reliability = (st.success_count + 2.0) / (st.success_count + st.failure_count + 2.0)
        proven_bonus = min(st.success_count, 50) * 0.001 if st.failure_count == 0 else 0.0
        slow_penalty = max(0.0, (st.ewma_latency_ms - 18000.0) / 100000.0) if st.ewma_latency_ms > 18000.0 else 0.0
        return (reliability + proven_bonus - slow_penalty, -st.ewma_latency_ms if st.ewma_latency_ms > 0 else 0.0, -prior_idx)

    def rank_candidates(
        self,
        available_models: list[str] | None,
        preferred_model: str | None = None,
        now: float | None = None,
    ) -> list[str]:
        t = time.monotonic() if now is None else now
        pool = list(dict.fromkeys(m.strip() for m in (available_models or []) if m and m.strip()))
        if not pool:
            pool = list(DEFAULT_GATEWAY_MODELS)

        req = (preferred_model or "").strip()
        if req and req not in AUTO_MODEL_ALIASES and req.startswith("claude-") and req not in pool:
            pool = [req, *pool]

        with self._lock:
            healthy: list[tuple[tuple[float, float, int], str]] = []
            cooled: list[tuple[tuple[float, int], str]] = []
            for idx, mid in enumerate(pool):
                st = self._stats.get(mid) or _ModelStats()
                if st.cooldown_until > t:
                    cooled.append(((st.cooldown_until, idx), mid))
                else:
                    healthy.append((self._score_healthy(st, idx), mid))

            healthy.sort(key=lambda item: item[0], reverse=True)
            cooled.sort(key=lambda item: item[0])
            ordered = [m for _, m in healthy] + [m for _, m in cooled]

            if req and req not in AUTO_MODEL_ALIASES and req in pool:
                req_st = self._stats.get(req)
                if req_st is None or req_st.cooldown_until <= t:
                    ordered = [req] + [m for m in ordered if m != req]

            return ordered

    def most_stable_model(
        self,
        available_models: list[str] | None,
        preferred_model: str | None = None,
        now: float | None = None,
    ) -> str:
        ranked = self.rank_candidates(available_models, preferred_model=preferred_model, now=now)
        return ranked[0] if ranked else DEFAULT_GATEWAY_MODELS[0]

    def snapshot(self, models: list[str] | None, now: float | None = None) -> list[dict[str, Any]]:
        t = time.monotonic() if now is None else now
        pool = list(dict.fromkeys(m for m in (models or DEFAULT_GATEWAY_MODELS) if m))
        out: list[dict[str, Any]] = []
        with self._lock:
            for idx, mid in enumerate(pool):
                st = self._stats.get(mid) or _ModelStats()
                score = round((st.success_count + 2.0) * 100.0 / (st.success_count + st.failure_count + 2.0), 1)
                out.append({
                    "model": mid,
                    "success_count": st.success_count,
                    "failure_count": st.failure_count,
                    "stability_score": score,
                    "avg_latency_ms": int(round(st.ewma_latency_ms)) if st.ewma_latency_ms > 0 else None,
                    "in_cooldown": st.cooldown_until > t,
                    "cooldown_remaining_sec": max(0, int(round(st.cooldown_until - t))) if st.cooldown_until > t else 0,
                    "priority_rank": idx + 1,
                    "last_error": st.last_error,
                })
        return out


GLOBAL_STABILITY_TRACKER = ModelStabilityTracker()


def compact_gateway_prompt(
    body: dict[str, Any] | None,
    expected_columns_fn: Callable[[str], list[str]],
) -> tuple[str, str, dict[str, Any]]:
    """Nén prompt Model sinh đề / Model duyệt đề / Kiểm toán và dựng system prompt JSON tương ứng."""
    prompt = (body or {}).get("prompt", "")
    marker = "CONTEXT:\n"
    if marker in prompt and "\n\nOUTPUT OBJECT" in prompt:
        try:
            head, rest = prompt.split(marker, 1)
            before_out, tail = rest.split("\n\nOUTPUT OBJECT", 1)
            retry_block = ""
            if "\n\nPREVIOUS ATTEMPT FAILED" in before_out:
                ctx_json_str, retry_tail = before_out.split("\n\nPREVIOUS ATTEMPT FAILED", 1)
                retry_block = "\n\nPREVIOUS ATTEMPT FAILED" + retry_tail
            else:
                ctx_json_str = before_out
            ctx_obj = json.loads(ctx_json_str)
            ws = ctx_obj.get("world_schema") or {}
            grp = ws.get("context_group") or {}
            t_cols = {t["table"]: [c["name"] for c in t.get("columns", [])] for t in ws.get("tables", [])}
            fks = [
                {
                    "table_name": f["table_name"],
                    "columns": f["columns"],
                    "referenced_table": f["referenced_table"],
                    "referenced_columns": f["referenced_columns"],
                }
                for f in ws.get("fk_relations", [])
            ]
            avoid_goals = [
                r.get("goal_to_avoid")
                for r in (ctx_obj.get("source_references") or [])
                if isinstance(r, dict)
                and r.get("goal_to_avoid")
                and "Outside this topic group" not in str(r.get("goal_to_avoid"))
            ][:5]
            task_line = next((line for line in head.splitlines() if line.startswith("TASK: ")), "")
            task_obj = json.loads(task_line[6:]) if task_line else {}
            skill = task_obj.get("skill", "S2")
            diff = task_obj.get("difficulty", "medium")
            dom = grp.get("domain") or task_obj.get("domain") or "Sales & Orders"
            min_t = grp.get("min_tables", 1)
            max_t = grp.get("max_tables", 2)
            prim_t = grp.get("primary_tables", [])
            avoid_str = f" Avoid repeating these existing goals: {json.dumps(avoid_goals, ensure_ascii=False)}." if avoid_goals else ""
            prompt = (
                f"Generate 1 Vietnamese PostgreSQL question JSON (no SQL code). "
                f"difficulty={diff!r}, primary_skill_group={skill!r}, skills={[skill]!r}, business_domain={dom!r}. "
                f"Use {min_t}..{max_t} connected tables from {list(t_cols.keys())} "
                f"(must include at least one of {prim_t}). "
                f"Columns per table: {json.dumps(t_cols, ensure_ascii=False)}. "
                f"Allowed join_relations: {json.dumps(fks, ensure_ascii=False)}."
                f"{avoid_str} "
                f"State exact output_columns and clear deterministic sorting ('Sắp xếp kết quả theo <column> tăng dần/giảm dần') in Vietnamese. "
                f"Keep all string fields to 1-2 short sentences.{retry_block}\nOUTPUT OBJECT" + tail
            )
        except Exception:
            pass
    elif "SOLVED EXAMPLES" in prompt and "\n\nReturn only JSON:" in prompt:
        try:
            head, tail = prompt.split("\n\nSOLVED EXAMPLES", 1)
            _, end_tail = tail.split("\n\nReturn only JSON:", 1)
            if "NORMALIZED QUESTION CONTRACT" in head and "\n\nSQL RULES:" in head:
                h1, h2 = head.split("\n\nNORMALIZED QUESTION CONTRACT", 1)
                _, h3 = h2.split("\n\nSQL RULES:", 1)
                head = h1 + "\n\nSQL RULES:" + h3
            prompt = head + "\n\nReturn only JSON:" + end_tail
        except Exception:
            pass
    elif "AUDIT INPUT JSON:\n" in prompt:
        try:
            _, audit_json_str = prompt.split("AUDIT INPUT JSON:\n", 1)
            audit_obj = json.loads(audit_json_str)
            qc = audit_obj.get("query_contract") or {}
            q_lines = qc.get("question_lines", [])
            explicit_cols = expected_columns_fn("\n".join(str(x) for x in q_lines))
            compact_audit = {
                "question_lines": q_lines,
                "explicit_output_columns_in_question": explicit_cols,
                "tables": audit_obj.get("allowed_tables_and_columns", {}),
                "foreign_keys": audit_obj.get("foreign_keys", []),
                "check_constraints": audit_obj.get("check_constraints", []),
                "candidate_sql": audit_obj.get("candidate_sql", ""),
            }
            prompt = (
                "Audit candidate_sql ONLY against explicit requirements in question_lines. "
                "Ignore SQL column alias naming differences unless explicit_output_columns_in_question is non-empty. "
                "Standard INNER JOIN on foreign_keys is VALID unless question_lines explicitly asks to keep unmatched/zero/NULL rows "
                "(e.g. 'kể cả', 'bao gồm cả', 'chưa có', 'không có', 'NULL'). Never invent unstated nullable FK, tie-breaker, or rounding rules. "
                "Return JSON with verdict ('pass' when candidate_sql faithfully computes the answer, 'needs_human' only on a genuine logic defect), "
                "issues ([] for pass; concise Vietnamese if non-empty), and checks (5 items with status='pass' and requirement matching the 5 required labels).\nINPUT:\n"
                + json.dumps(compact_audit, ensure_ascii=False)
            )
        except Exception:
            pass

    fmt = (body or {}).get("format")
    opts = (body or {}).get("options") or {}
    if isinstance(fmt, dict):
        props = fmt.get("properties") or {}
        if "title" in props:
            sys_prompt = (
                "You are a strict JSON generator for PostgreSQL 17 SQLArena (Model A). Return ONLY a single valid JSON object "
                "matching OUTPUT OBJECT (no markdown fences, no commentary). Keep each string field concise (1-2 sentences). "
                "Never include SELECT/FROM SQL answers in any field. Ensure required_columns keys exactly match tables_used "
                "and use only real physical columns from world_schema. Every string literal filter value (e.g. status = 'active') "
                "and every output column name MUST be written verbatim in the Vietnamese question text."
            )
        elif "verdict" in props:
            sys_prompt = (
                "You are a strict PostgreSQL 17 SQL Semantic Auditor for SQLArena. Return ONLY a single valid JSON object "
                "matching this exact JSON Schema (no markdown fences, no commentary). Return at least 5 checks with requirement labels "
                "EXACTLY matching: 'output columns and aliases', 'WHERE/HAVING/aggregate thresholds', "
                "'joins, row grain, EXISTS and correlated subqueries', 'NULL/date/rounding/unit edge cases', 'ordering and tie-breakers':\n"
                + json.dumps(fmt, ensure_ascii=False)
            )
        else:
            sys_prompt = (
                "You are a strict JSON generator for PostgreSQL 17 SQLArena. Return ONLY a single valid JSON object matching "
                "this exact JSON Schema (no markdown fences, no commentary):\n"
                + json.dumps(fmt, ensure_ascii=False)
            )
    else:
        sys_prompt = "Return ONLY valid JSON without markdown code fences."
    return prompt, sys_prompt, opts


def build_ai_coach_request_body(
    question_row: dict[str, Any],
    expected_columns: list[str],
    raw_sql: str,
    mode: str,
    prompt: str | None,
    error_context: str | None,
) -> dict[str, Any]:
    """Đóng gói yêu cầu JSON cho trợ lý AI SQL Coach (không bao giờ truyền đáp án gốc hay dòng dữ liệu test ẩn)."""
    safe_ctx = {
        "mode": mode,
        "question_title": question_row.get("title", ""),
        "question_text": question_row.get("question", ""),
        "difficulty": question_row.get("difficulty", 1),
        "tables_used": list(question_row.get("tables_used") or []),
        "expected_output_columns": list(expected_columns or []),
        "compare_mode": question_row.get("compare_mode", "unordered"),
        "learner_sql": (raw_sql or "").strip()[:2000],
        "learner_prompt": (prompt or "").strip()[:400] or None,
        "error_context": (error_context or "").strip()[:400] or None,
    }
    schema = {
        "type": "object",
        "required": ["headline", "clean_score", "insights", "suggested_sql"],
        "properties": {
            "headline": {"type": "string"},
            "clean_score": {"type": "integer"},
            "insights": {"type": "array", "items": {"type": "string"}},
            "suggested_sql": {"type": "string"},
            "interview_q": {"type": ["string", "null"]},
            "interview_answer": {"type": ["string", "null"]},
        },
    }
    user_msg = (
        "Bạn là Cố vấn PostgreSQL 17 cho học viên SQLArena. Hãy phản hồi hoàn toàn bằng tiếng Việt rõ ràng, thực chiến "
        f"theo chế độ mode={mode!r} ('review': nhận xét & chấm điểm clean_score 45..100, 'nl2sql': gợi ý khung truy vấn chuẩn "
        "từ yêu cầu tự nhiên, 'interview': đặt 1 câu hỏi phỏng vấn Data Engineer sâu về Index/NULL/JOIN fan-out trong interview_q "
        "và câu trả lời mẫu trong interview_answer, 'autofix': chẩn đoán lỗi SQL và đề xuất khung SELECT chỉ-đọc sửa lỗi). "
        "suggested_sql BẮT BUỘC chỉ là 1 câu lệnh SELECT hoặc WITH chỉ-đọc hợp lệ. "
        "Trả về DUY NHẤT 1 JSON object khớp schema.\nINPUT:\n"
        + json.dumps(safe_ctx, ensure_ascii=False)
    )
    return {"prompt": user_msg, "format": schema, "options": {"temperature": 0.2, "max_attempts": 2, "timeout_sec": 22}}


def normalize_ai_coach_payload(parsed: dict[str, Any], mode: str, model_used: str | None) -> dict[str, Any] | None:
    if not isinstance(parsed, dict):
        return None
    suggested_sql = str(parsed.get("suggested_sql") or "").strip()
    insights_raw = parsed.get("insights")
    insights = [str(x).strip() for x in (insights_raw if isinstance(insights_raw, list) else []) if str(x).strip()][:5]
    if not suggested_sql or not insights or not is_readonly_select_sql(suggested_sql):
        return None
    try:
        score = max(45, min(100, int(parsed.get("clean_score", 88))))
    except (TypeError, ValueError):
        score = 88
    headline = str(parsed.get("headline") or f"AI SQL Coach ({mode})").strip()
    iq = str(parsed.get("interview_q") or "").strip() or None
    ia = str(parsed.get("interview_answer") or "").strip() or None
    if mode == "interview" and (not iq or not ia):
        return None
    return {
        "mode": mode,
        "headline": headline,
        "clean_score": score,
        "insights": insights,
        "suggested_sql": suggested_sql,
        "interview_q": iq if mode == "interview" else None,
        "interview_answer": ia if mode == "interview" else None,
        "model_used": model_used or "apithat.dev",
    }
