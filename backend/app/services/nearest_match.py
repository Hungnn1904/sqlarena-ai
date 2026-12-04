"""Tra cứu câu hỏi gần giống nhất & sinh mô tả chi tiết từng bước con cho tiến trình 5 chặng AI."""
from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any

from ..db import q, q1


def _norm_text(txt: str | None) -> str:
    s = re.sub(r"\s+", " ", (txt or "").strip().lower())
    return f"  {s}  " if s else ""


def char_ngram_cosine(text_a: str | None, text_b: str | None) -> float:
    na, nb = _norm_text(text_a), _norm_text(text_b)
    if len(na) < 4 or len(nb) < 4:
        return 0.0
    ca = Counter(na[i : i + n] for n in (3, 4) for i in range(len(na) - n + 1))
    cb = Counter(nb[i : i + n] for n in (3, 4) for i in range(len(nb) - n + 1))
    dot = sum(v * cb[k] for k, v in ca.items() if k in cb)
    if dot == 0:
        return 0.0
    denom = math.sqrt(sum(v * v for v in ca.values()) * sum(v * v for v in cb.values()))
    return round(dot / denom, 4) if denom > 0 else 0.0


def _format_match(item_id: str, origin: str, origin_label: str, row: dict, sim_pct: float) -> dict:
    return {
        "id": item_id,
        "origin": origin,
        "origin_label": origin_label,
        "title": str(row.get("title") or item_id),
        "question": str(row.get("question") or row.get("question_text") or ""),
        "reference_sql": str(row.get("reference_sql") or ""),
        "similarity_pct": sim_pct,
    }


def _lookup_explicit_ref(conn: Any, cur_did: int, ref_id: Any, origin: str, sim_pct: float) -> dict | None:
    ref_str = str(ref_id).strip()
    if not ref_str:
        return None
    if origin == "core" or not ref_str.isdigit():
        row = q1(conn, "SELECT code, title, question_text, reference_sql FROM core.source_questions WHERE code = :c LIMIT 1", c=ref_str)
        if row:
            return _format_match(str(row["code"]), "core", f"Ngân hàng đề gốc ({row['code']})", row, sim_pct)
    if ref_str.isdigit():
        num_id = int(ref_str)
        if origin in ("draft", "session", "") and num_id != cur_did:
            drow = q1(conn, "SELECT draft_id, title, question, reference_sql, status FROM draft.question_drafts WHERE draft_id = :d LIMIT 1", d=num_id)
            if drow:
                lbl = f"Bản nháp #{drow['draft_id']}"
                return _format_match(f"#{drow['draft_id']}", "draft", lbl, drow, sim_pct)
        lrow = q1(conn, "SELECT question_id, title, question, reference_sql FROM live.questions WHERE question_id = :qid LIMIT 1", qid=num_id)
        if lrow:
            return _format_match(f"SQL-{lrow['question_id']}", "live", f"Ngân hàng đề #{lrow['question_id']}", lrow, sim_pct)
    return None


def resolve_nearest_question(conn: Any, draft_row: dict, dup: dict | None) -> dict:
    dup_obj = dup if isinstance(dup, dict) else {}
    sim_raw = float(dup_obj.get("similarity") or 0.0)
    sim_pct = round(max(0.0, min(100.0, sim_raw * 100.0)), 1)
    cur_did = int(draft_row.get("draft_id") or 0)
    q_text = str(draft_row.get("question") or "").strip()

    ref_id = (
        dup_obj.get("duplicate_of")
        or dup_obj.get("closest_question")
        or dup_obj.get("nearest_id")
        or dup_obj.get("most_similar_id")
    )
    origin = str(dup_obj.get("duplicate_origin") or dup_obj.get("closest_origin") or "").strip().lower()

    nearest_obj: dict | None = None
    try:
        if ref_id is not None:
            nearest_obj = _lookup_explicit_ref(conn, cur_did, ref_id, origin, sim_pct)

        if nearest_obj is None and q_text:
            candidates: list[tuple[str, str, str, dict]] = []
            for r in q(conn, "SELECT code, title, question_text, reference_sql FROM core.source_questions ORDER BY source_id LIMIT 80"):
                candidates.append((str(r["code"]), "core", f"Ngân hàng đề gốc ({r['code']})", r))
            for r in q(conn, "SELECT question_id, title, question, reference_sql FROM live.questions WHERE status = 'ready' AND NOT is_source ORDER BY question_id DESC LIMIT 50"):
                candidates.append((f"SQL-{r['question_id']}", "live", f"Ngân hàng đề #{r['question_id']}", r))
            for r in q(conn, "SELECT draft_id, title, question, reference_sql FROM draft.question_drafts WHERE draft_id <> :d ORDER BY draft_id DESC LIMIT 40", d=cur_did):
                candidates.append((f"#{r['draft_id']}", "draft", f"Bản nháp #{r['draft_id']}", r))

            best_score = -1.0
            best_entry: tuple[str, str, str, dict] | None = None
            for entry in candidates:
                cand_txt = entry[3].get("question") or entry[3].get("question_text") or ""
                sc = char_ngram_cosine(q_text, str(cand_txt))
                if sc > best_score:
                    best_score = sc
                    best_entry = entry
            if best_entry is not None and best_score > 0:
                if sim_raw <= 0.0:
                    sim_pct = round(max(0.0, min(100.0, best_score * 100.0)), 1)
                else:
                    best_pct = round(max(0.0, min(100.0, best_score * 100.0)), 1)
                    sim_pct = sim_pct or best_pct
                nearest_obj = _format_match(best_entry[0], best_entry[1], best_entry[2], best_entry[3], sim_pct)
    except AttributeError:
        pass

    nearest_id = nearest_obj["id"] if nearest_obj else (str(ref_id) if ref_id is not None else None)
    orig_pct = round(max(0.0, 100.0 - sim_pct), 1)
    return {
        "similarity_pct": sim_pct,
        "originality_pct": orig_pct,
        "nearest_id": nearest_id,
        "nearest_question": nearest_obj,
    }


def build_stage_ladder(step: int, status: str, meta: dict) -> dict:
    is_running = bool(meta.get("is_running"))
    s_done = int(meta.get("samples_done") or 0)
    s_total = max(1, int(meta.get("samples_total") or 3))
    act_s = meta.get("active_sample")
    rep = int(meta.get("repair_round") or 0)

    if not is_running and status in ("approved", "needs_human", "rejected"):
        pct = 100
    elif step <= 1:
        pct = 16
    elif step == 2:
        pct = 32
    elif step == 3:
        pct = 45 + int(22 * min(s_done, s_total) / s_total)
    elif step == 4:
        pct = 78
    else:
        pct = 92

    if not is_running and status == "approved":
        detail = f"Đã hoàn tất 5/5 chặng kiểm định: {s_total}/{s_total} mẫu giải Model B đồng thuận kết quả trên PostgreSQL 17 và vượt qua Kiểm toán viên."
    elif not is_running and status == "needs_human":
        detail = "Đã chạy xong 5 chặng tự động; hệ thống phát hiện điểm cần Giảng viên rà soát thủ công trong Hồ sơ nghiệm thu trước khi duyệt."
    elif not is_running and status == "rejected":
        detail = "Bản nháp đã bị từ chối đưa lên kệ chính thức."
    elif step <= 1:
        detail = "Model A đang nạp lược đồ bảng/khóa ngoại miền nghiệp vụ, chọn đề nguồn đối chứng và tổng hợp đề bài tiếng Việt kèm Blueprint JSON."
    elif step == 2:
        detail = "Validator đang kiểm tra liên thông khóa ngoại, xác thực bảng/cột vật lý trên enterprise_db và quét độ tương đồng TF-IDF chống trùng đề."
    elif step == 3:
        cur_lbl = f"Mẫu {act_s}/{s_total}" if act_s else f"{s_done}/{s_total} mẫu"
        rep_txt = f" (đang tự sửa SQL vòng {rep}/2)" if rep > 0 else ""
        detail = f"Model B đang giải mù độc lập ({cur_lbl}){rep_txt}: ẩn toàn bộ gợi ý gốc, kiểm tra cây cú pháp AST chỉ-đọc và chạy thật trên PostgreSQL 17 Sandbox."
    elif step == 4:
        detail = f"Đang chuẩn hóa kiểu số/thời gian, so khớp mã băm kết quả giữa {s_done}/{s_total} mẫu giải Model B và sinh bộ Test Case biên ẩn."
    else:
        detail = "Kiểm toán viên (Auditor) đang rà soát 6 tiêu chí ngữ nghĩa (tên cột, điều kiện lọc, JOIN 1-N, NULL, ORDER BY) để chốt trạng thái câu hỏi."

    return {"progress_pct": pct, "detail_message": detail}
