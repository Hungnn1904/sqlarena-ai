"""Hàng đợi kiểm duyệt: xem draft + bằng chứng review, admin approve/reject các draft `needs_human`."""
import json

from sqlalchemy import Connection

from ..db import begin, ex, q, q1
from ..errors import ApiError, bad_request, conflict, not_found
from ..pipeline import engine as eng
from ..pipeline import review as pr
from ..pipeline.catalog import load_engine_data, verify_catalog
from ..pipeline.leases import Heartbeat, LeaseLost
from . import audit, draft_dossier, promotion
from . import settings_registry as sr

rv = eng.rv
LIST_COLS = "draft_id, job_id, title, difficulty, skill_ids, status, status_reason, tables_used, gen_model, retry_count, review_attempts, created_at, updated_at"
_ATTEST = {"verdict": "pass", "issues": [], "checks": [{"requirement": r, "status": "pass", "finding": "admin_attested"} for r in (
    "output columns and aliases", "WHERE, HAVING, aggregate thresholds", "joins, row grain, EXISTS and correlated subqueries",
    "NULL, date, rounding, unit edge cases", "ordering and tie breakers")], "attested_by_admin": True}
def _clean_model_label(model_val: str | None, fallback: str) -> str:
    return draft_dossier.clean_model_name(model_val, fallback)


def list_drafts(conn: Connection, status, job_id, difficulty, page: int, size: int) -> dict:
    base_conds, base_p = [], {}
    for col, val in (("d.job_id", job_id), ("d.difficulty", difficulty)):
        if val is not None:
            key = col.split(".")[1]
            base_conds.append(f"{col}=:{key}")
            base_p[key] = val
    base_where = ("WHERE " + " AND ".join(base_conds)) if base_conds else ""

    conds = list(base_conds)
    p = dict(base_p)
    if status is not None:
        conds.append("d.status=:status")
        p["status"] = status
    where = ("WHERE " + " AND ".join(conds)) if conds else ""

    status_filter_sql = "d.status=:status" if status is not None else "TRUE"
    counts_row = q1(
        conn,
        f"""SELECT count(*) AS total_all,
                   count(*) FILTER (WHERE {status_filter_sql}) AS n,
                   count(*) FILTER (WHERE d.status='needs_human') AS needs_human,
                   count(*) FILTER (WHERE d.status='approved') AS approved,
                   count(*) FILTER (WHERE d.status='rejected') AS rejected,
                   count(*) FILTER (WHERE d.status IN ('pending', 'reviewing')) AS in_progress
            FROM draft.question_drafts d {base_where}""",
        **p,
    ) or {}
    total = int(counts_row.get("n") or 0)
    rows = q(conn, f"""SELECT d.draft_id, d.job_id, d.title, d.difficulty, d.skill_ids, d.status, d.status_reason,
                              d.tables_used, d.gen_model, d.retry_count, d.review_attempts, d.created_at, d.updated_at,
                              j.topic AS job_topic, d.blueprint->'candidate'->>'business_domain' AS business_domain,
                              lq.question_id AS live_question_id,
                              (SELECT i.position FROM live.weekly_set_items i JOIN live.weekly_sets ws ON ws.set_id=i.set_id
                               WHERE i.question_id=lq.question_id AND ws.status='published' ORDER BY i.position LIMIT 1) AS weekly_position
                       FROM draft.question_drafts d
                       LEFT JOIN draft.generation_jobs j ON j.job_id = d.job_id
                       LEFT JOIN live.questions lq ON lq.source_draft_id = d.draft_id
                       {where}
                       ORDER BY d.draft_id DESC LIMIT :l OFFSET :o""", l=size, o=(page - 1) * size, **p)
    items = [{**r, "gen_model": _clean_model_label(r.get("gen_model"), "Model A")} for r in rows]
    k_samples = int(sr.get(conn, "solve.samples_k") or 3)
    items = draft_dossier.attach_live_progress(conn, items, samples_k_default=k_samples)
    status_counts = {
        "all": int(counts_row.get("total_all", total)),
        "needs_human": int(counts_row.get("needs_human", sum(1 for r in items if r.get("status") == "needs_human"))),
        "approved": int(counts_row.get("approved", sum(1 for r in items if r.get("status") == "approved"))),
        "rejected": int(counts_row.get("rejected", sum(1 for r in items if r.get("status") == "rejected"))),
        "in_progress": int(counts_row.get("in_progress", sum(1 for r in items if r.get("status") in ("pending", "reviewing")))),
    }
    return {"items": items, "total": total, "page": page, "page_size": size, "status_counts": status_counts}


def detail(conn: Connection, draft_id: int) -> dict:
    d = q1(conn, "SELECT * FROM draft.question_drafts WHERE draft_id=:i", i=draft_id)
    if not d:
        raise not_found("Không tìm thấy draft")
    bp = d["blueprint"] or {}
    cand = bp.get("candidate", {})
    raw_runs = q(conn, "SELECT run_id, sample_index, model_sql, is_selected, matched_datasets, total_datasets, mismatch_detail, exec_status, row_count, "
                       "result_hash, error, review_model, review_round FROM draft.self_solve_runs WHERE draft_id=:i ORDER BY review_round, sample_index", i=draft_id)
    runs = [{**r, "review_model": _clean_model_label(r.get("review_model"), "Model B")} for r in raw_runs]
    raw_logs = q(conn, "SELECT log_id, stage, passed, score, reasons, review_model, rubric_version, raw_output, created_at FROM draft.review_logs WHERE draft_id=:i ORDER BY log_id", i=draft_id)
    logs = [
        {**lg, "review_model": _clean_model_label(lg.get("review_model"), "Auditor" if lg.get("stage") in ("checklist", "checklist_b", "audit") else "Model B")}
        for lg in raw_logs
    ]
    question = q1(conn, """SELECT lq.question_id, lq.status,
                                  (SELECT i.position FROM live.weekly_set_items i JOIN live.weekly_sets ws ON ws.set_id=i.set_id
                                   WHERE i.question_id=lq.question_id AND ws.status='published' ORDER BY i.position LIMIT 1) AS weekly_position
                           FROM live.questions lq WHERE lq.source_draft_id=:i""", i=draft_id)
    job_row = q1(conn, "SELECT job_id, topic, created_at FROM draft.generation_jobs WHERE job_id=:j", j=d["job_id"]) if d.get("job_id") else None
    skills = q(conn, "SELECT skill_id, code, name FROM core.skills WHERE skill_id = ANY(:s) ORDER BY skill_id", s=list(d["skill_ids"]))
    dossier = draft_dossier.build_acceptance_dossier(conn, d, cand, d.get("validation_report"), runs, logs)
    public_logs = [{k: v for k, v in lg.items() if k != "raw_output"} for lg in logs]
    out = {k: d[k] for k in ("draft_id", "world_id", "job_id", "title", "question", "reference_sql", "compare_mode", "difficulty", "tables_used", "schema_text",
                             "status", "status_reason", "gen_model", "gen_prompt_version", "retry_count", "review_attempts", "created_at", "updated_at")}
    out["gen_model"] = _clean_model_label(out.get("gen_model"), "Model A")
    out.update(skills=skills, source_question_ids=bp.get("source_question_ids", []),
               job_topic=job_row["topic"] if job_row else cand.get("business_domain"),
               traps=dossier["repair_and_traps"]["traps"],
               blueprint={k: cand.get(k) for k in ("business_domain", "business_goal", "difficulty_reason", "output_columns", "required_columns",
                                                    "table_roles", "logic_signature", "join_relations")},
               validation_report=d["validation_report"], self_solve_runs=runs, review_logs=public_logs,
               acceptance_dossier=dossier, promoted_question=question)
    return out


def _unpublish_live_question_for_draft(conn: Connection, draft_id: int, retire_reason: str) -> int | None:
    """Nếu draft có câu hỏi tương ứng trên live.questions: gỡ khỏi weekly_set_items, đánh lại position 1..N và đặt status='retired'."""
    lq = q1(conn, "SELECT question_id FROM live.questions WHERE source_draft_id=:d FOR UPDATE", d=draft_id)
    if not lq:
        return None
    qid = lq["question_id"]
    rows = q(
        conn,
        """SELECT i.set_id, ws.status AS set_status
           FROM live.weekly_set_items i
           JOIN live.weekly_sets ws USING (set_id)
           WHERE i.question_id=:q AND ws.status IN ('draft', 'published')
           FOR UPDATE OF ws""",
        q=qid,
    )
    affected = [r["set_id"] for r in rows]
    had_published = any(r["set_status"] == "published" for r in rows)
    if affected:
        ex(conn, "DELETE FROM live.weekly_set_items WHERE question_id=:q AND set_id = ANY(:sids)", q=qid, sids=affected)
        for sid in sorted(set(affected)):
            ex(conn, "UPDATE live.weekly_set_items SET position = position + 1000 WHERE set_id=:s", s=sid)
            ex(
                conn,
                """UPDATE live.weekly_set_items i
                   SET position = n.rn
                   FROM (
                     SELECT question_id, row_number() OVER (ORDER BY position) AS rn
                     FROM live.weekly_set_items
                     WHERE set_id=:s
                   ) n
                   WHERE i.set_id=:s AND i.question_id = n.question_id""",
                s=sid,
            )
    if had_published:
        audit.log(conn, None, "question.retire", "question", qid, {"reason": retire_reason, "weekly_effect": "removed_from_published_set", "via": "draft_unpublish"})
    ex(
        conn,
        "UPDATE live.questions SET status='retired', retired_at=now(), retire_reason=:r WHERE question_id=:q",
        r=retire_reason,
        q=qid,
    )
    return qid


def _requeue(conn: Connection, admin: dict, draft_id: int, title, question, note, action: str) -> dict:
    """needs_human/rejected → pending để Model B + các cổng chạy lại trên nội dung mới. Không bao giờ tự thành approved."""
    d = q1(conn, "SELECT * FROM draft.question_drafts WHERE draft_id=:i FOR UPDATE", i=draft_id)
    if not d:
        raise not_found("Không tìm thấy draft")
    if d["status"] not in ("needs_human", "rejected"):
        raise conflict("INVALID_STATE", f"Chỉ draft needs_human/rejected mới sửa/đưa lại hàng đợi được (hiện: {d['status']})", {"status": d["status"]})
    ex(conn, """UPDATE draft.question_drafts SET title=COALESCE(:t, title), question=COALESCE(:q, question), status='pending',
                reference_sql=NULL, compare_mode=NULL, review_attempts=0, locked_by=NULL, review_lease_expires_at=NULL,
                status_reason=:r, updated_at=now() WHERE draft_id=:i""",
       t=title, q=question, r=(f"{action}: {note}" if note else action)[:500], i=draft_id)
    audit.log(conn, admin["user_id"], f"draft.{action}", "draft", draft_id,
              {"from_status": d["status"], "old": {"title": d["title"], "question": d["question"]}, "new": {"title": title, "question": question}, "note": note})
    return detail(conn, draft_id)


def edit(conn: Connection, admin: dict, draft_id: int, title, question, note) -> dict:
    if title is None and question is None:
        raise bad_request("Cần ít nhất một trong title/question")
    return _requeue(conn, admin, draft_id, title, question, note, "admin_edited")


def requeue(conn: Connection, admin: dict, draft_id: int, note) -> dict:
    return _requeue(conn, admin, draft_id, None, None, note, "admin_requeued")


def return_needs_human(conn: Connection, admin: dict, draft_id: int, note: str | None) -> dict:
    """Chuyển ngược draft đang approved về needs_human, gỡ khỏi bộ đề tuần đang mở (đánh lại position) và đặt live.questions sang retired."""
    d = q1(conn, "SELECT * FROM draft.question_drafts WHERE draft_id=:i FOR UPDATE", i=draft_id)
    if not d:
        raise not_found("Không tìm thấy draft")
    if d["status"] != "approved":
        raise conflict("INVALID_STATE", f"Chỉ draft approved mới chuyển về needs_human được (hiện: {d['status']})", {"status": d["status"]})
    clean_note = (note or "").strip() or None
    ex(
        conn,
        """UPDATE draft.question_drafts
           SET status='needs_human',
               status_reason=COALESCE(:n, 'Admin chuyển về Cần duyệt tay'),
               locked_by=NULL,
               review_lease_expires_at=NULL,
               updated_at=now()
           WHERE draft_id=:i""",
        n=clean_note,
        i=draft_id,
    )
    retired_qid = _unpublish_live_question_for_draft(conn, draft_id, "Returned to needs_human")
    ex(
        conn,
        "INSERT INTO live.admin_overrides (admin_id, draft_id, action, note) VALUES (:a, :d, 'return_needs_human', :n)",
        a=admin["user_id"],
        d=draft_id,
        n=clean_note,
    )
    audit.log(
        conn,
        admin["user_id"],
        "draft.return_needs_human",
        "draft",
        draft_id,
        {"from_status": "approved", "retired_question_id": retired_qid, "note": clean_note},
    )
    return detail(conn, draft_id)


def reject(conn: Connection, admin: dict, draft_id: int, reason: str) -> dict:
    d = q1(conn, "SELECT status FROM draft.question_drafts WHERE draft_id=:i FOR UPDATE", i=draft_id)
    if not d:
        raise not_found("Không tìm thấy draft")
    orig_status = d["status"]
    if orig_status not in ("needs_human", "approved"):
        raise conflict("INVALID_STATE", f"Chỉ draft needs_human/approved mới reject được (hiện: {orig_status})", {"status": orig_status})
    ex(
        conn,
        """UPDATE draft.question_drafts
           SET status='rejected', status_reason=:r, locked_by=NULL, review_lease_expires_at=NULL, updated_at=now()
           WHERE draft_id=:i""",
        r=reason,
        i=draft_id,
    )
    retired_qid = None
    if orig_status == "approved":
        retired_qid = _unpublish_live_question_for_draft(conn, draft_id, reason)
    ex(conn, "INSERT INTO live.admin_overrides (admin_id, draft_id, action, note) VALUES (:a, :d, 'reject', :n)", a=admin["user_id"], d=draft_id, n=reason)
    audit.log(conn, admin["user_id"], "draft.reject", "draft", draft_id, {"reason": reason, "from_status": orig_status, "retired_question_id": retired_qid})
    return detail(conn, draft_id)


def approve(
    admin: dict,
    draft_id: int,
    selected_run_id: int | None = None,
    note: str | None = None,
    custom_sql: str | None = None,
) -> dict:
    """needs_human/rejected → approved bởi admin. Admin KHÔNG bỏ qua mandatory gate: SQL được chạy lại trên mọi dataset qua cùng guard/consensus/
    contract của engine; chỉ các lý do 'phán đoán của người' (ADMIN_OVERRIDABLE) được xác nhận. Semantic audit LLM được thay bằng xác nhận của admin."""
    worker = f"admin:{admin['user_id']}"
    clean_custom = (custom_sql or "").strip() or None
    with begin() as conn:
        cur = q1(conn, "SELECT status FROM draft.question_drafts WHERE draft_id=:i FOR UPDATE", i=draft_id)
        if not cur:
            raise not_found("Không tìm thấy draft")
        orig_status = cur["status"]
        if orig_status not in ("needs_human", "rejected"):
            raise conflict("INVALID_STATE", f"Chỉ draft needs_human/rejected mới approve được (hiện: {orig_status})", {"status": orig_status})
        lease = sr.get(conn, "generation.lease_seconds")
        draft = q1(conn, """UPDATE draft.question_drafts SET status='reviewing', locked_by=:w, locked_at=now(),
                    review_lease_expires_at = now() + make_interval(secs => :s), review_lease_version = review_lease_version + 1, updated_at=now()
                    WHERE draft_id=:i RETURNING *""", w=worker, s=lease, i=draft_id)
        if clean_custom:
            sql = clean_custom
        elif selected_run_id is not None:
            run = q1(conn, "SELECT model_sql, exec_status FROM draft.self_solve_runs WHERE run_id=:r AND draft_id=:d", r=selected_run_id, d=draft_id)
            if not run or run["exec_status"] not in (None, "ok") or not run["model_sql"]:
                _back_to_human(conn, draft, target_status=orig_status)
                raise bad_request("selected_run_id không thuộc draft hoặc lời giải không chạy được", {"selected_run_id": selected_run_id})
            sql = run["model_sql"]
        elif draft["reference_sql"]:
            sql = draft["reference_sql"]
        else:
            _back_to_human(conn, draft, target_status=orig_status)
            raise bad_request("Cần selected_run_id: chọn một lời giải Model B làm đáp án tham chiếu", {"draft_id": draft_id})
        world = q1(conn, "SELECT name, dataset_version FROM core.worlds WHERE world_id=:w", w=draft["world_id"])
        data = load_engine_data(conn, world["name"])
        round_no = (q1(conn, "SELECT COALESCE(MAX(review_round),0)+1 AS r FROM draft.self_solve_runs WHERE draft_id=:d", d=draft_id))["r"]
        lease_s, hb_s = lease, sr.get(conn, "generation.heartbeat_seconds")
    cfg = eng.load_engine_config()
    try:
        verify_catalog(cfg, data)
        datasets = rv.build_datasets(cfg)
        ctx = pr.build_context(draft, data, 0)
        with Heartbeat("draft", draft_id, worker, draft["review_lease_version"], lease_s, hb_s) as hb:
            res = rv.review_draft(ctx, datasets, lambda prompt, seed, temp, model=None: (sql, {}), 1, 0, "needs_human",
                                  models=["admin_selected"], auditor=lambda c, s: dict(_ATTEST), repair_rounds=0)
            hb.check()
        res = _admin_resolve(res, datasets, draft, sql, custom_sql_used=bool(clean_custom))
    except (rv.InfraError, ValueError) as exc:
        with begin() as conn:
            _back_to_human(conn, draft, target_status=orig_status)
        raise ApiError(503, "REVIEW_INFRA_ERROR", f"Không chạy lại được các cổng kiểm tra: {exc}")
    if res["status"] != "approved":
        with begin() as conn:
            _back_to_human(conn, draft, f"admin approve bị chặn bởi: {', '.join(res['reasons'])}", target_status=orig_status)
        raise conflict("MANDATORY_GATE_FAILED", "Lời giải không qua cổng bắt buộc; admin không được bỏ qua", {"reasons": res["reasons"]})
    cfg = {**cfg, "REVIEW_MODELS": ["admin_selected"]}
    try:
        with begin() as conn:
            n = ex(conn, """UPDATE draft.question_drafts SET status='approved', reference_sql=:sql, compare_mode=:m, status_reason=:r, locked_by=NULL,
                            review_lease_expires_at=NULL, updated_at=now()
                            WHERE draft_id=:i AND status='reviewing' AND locked_by=:w AND review_lease_version=:v""",
                   sql=res["reference_sql"], m=res["mode"], r=f"admin_approved: {note}"[:500] if note else "admin_approved", i=draft_id, w=worker,
                   v=draft["review_lease_version"])
            if n == 0:
                raise LeaseLost(f"draft {draft_id}")
            pr.write_review_records(conn, {**draft, "draft_id": draft_id}, cfg, res, datasets, round_no)
            qid = promotion.promote(conn, draft, world["dataset_version"], res["mode"], res["reference_sql"], res["testcases"])
            ex(conn, "INSERT INTO live.admin_overrides (admin_id, draft_id, action, note) VALUES (:a, :d, 'approve', :n)", a=admin["user_id"], d=draft_id, n=note)
            audit.log(conn, admin["user_id"], "draft.approve", "draft", draft_id,
                      {"question_id": qid, "overridden_reasons": res.get("overridden", []), "selected_run_id": selected_run_id, "custom_sql": bool(clean_custom)})
    except LeaseLost:
        raise conflict("LEASE_LOST", "Draft đã bị xử lý bởi tiến trình khác; tải lại trang")
    with begin() as conn:
        return detail(conn, draft_id)


def bulk_approve(admin: dict, draft_ids: list[int], note: str | None = None) -> dict:
    approved_draft_ids: list[int] = []
    question_ids: list[int] = []
    skipped: list[dict] = []
    for did in dict.fromkeys(draft_ids):
        with begin() as conn:
            d = q1(conn, "SELECT draft_id, status, reference_sql FROM draft.question_drafts WHERE draft_id=:i", i=did)
            if not d:
                skipped.append({"draft_id": did, "reason": "not_found"})
                continue
            if d["status"] == "approved":
                skipped.append({"draft_id": did, "reason": "already_approved"})
                continue
            if d["status"] not in ("needs_human", "rejected"):
                skipped.append({"draft_id": did, "reason": f"invalid_state:{d['status']}"})
                continue
            best_run_id = None
            if not d["reference_sql"]:
                best = q1(
                    conn,
                    """SELECT run_id FROM draft.self_solve_runs
                       WHERE draft_id=:d AND model_sql IS NOT NULL
                         AND (exec_status IS NULL OR exec_status = 'ok')
                       ORDER BY (COALESCE(row_count, 0) > 0) DESC, is_selected DESC,
                                COALESCE(matched_datasets, 0) DESC, review_round DESC, sample_index ASC
                       LIMIT 1""",
                    d=did,
                )
                if not best:
                    skipped.append({"draft_id": did, "reason": "no_valid_sql"})
                    continue
                best_run_id = best["run_id"]
        try:
            det = approve(admin, did, selected_run_id=best_run_id, note=note or "bulk_approved")
            approved_draft_ids.append(did)
            if det.get("promoted_question"):
                question_ids.append(det["promoted_question"]["question_id"])
        except ApiError as exc:
            skipped.append({"draft_id": did, "reason": f"{exc.code}: {exc.message}"})
    return {
        "approved_count": len(approved_draft_ids),
        "approved_draft_ids": approved_draft_ids,
        "question_ids": question_ids,
        "skipped": skipped,
    }


def ensure_promoted_ready_question(draft_id: int) -> int | None:
    """Đảm bảo draft ở trạng thái approved luôn có dòng tương ứng status='ready' kèm live.test_cases chuẩn."""
    from . import submissions

    with begin() as conn:
        lq = q1(conn, "SELECT question_id, status FROM live.questions WHERE source_draft_id=:d", d=draft_id)
        if lq and lq["status"] == "ready":
            has_tc = q1(conn, "SELECT 1 AS ok FROM live.test_cases WHERE question_id=:q LIMIT 1", q=lq["question_id"])
            if has_tc:
                return lq["question_id"]
        d = q1(conn, "SELECT * FROM draft.question_drafts WHERE draft_id=:i", i=draft_id)
        if not d or d["status"] != "approved":
            return None
        sql = d.get("reference_sql")
        if not sql:
            best = q1(
                conn,
                """SELECT model_sql FROM draft.self_solve_runs
                   WHERE draft_id=:d AND model_sql IS NOT NULL AND (exec_status IS NULL OR exec_status = 'ok')
                   ORDER BY is_selected DESC, review_round DESC, sample_index ASC LIMIT 1""",
                d=draft_id,
            )
            sql = best["model_sql"] if best else None
        if not sql:
            return None
        world = q1(conn, "SELECT dataset_version FROM core.worlds WHERE world_id=:w", w=d["world_id"])
        ver = int(world["dataset_version"]) if world else 1

    clean_sql = submissions.guard_select(sql)
    try:
        exec_res = submissions.execute_sandbox_sql(clean_sql)
    except Exception as exc:
        raise bad_request(f"Không thể kích hoạt bản nháp #{draft_id} do lỗi SQL trên enterprise_db: {exc}") from exc
    if exec_res["row_count"] <= 0:
        raise bad_request(f"Bản nháp #{draft_id} trả về 0 dòng dữ liệu trên enterprise_db; hãy kiểm tra lại ở mục Duyệt đề.")

    mode = d.get("compare_mode") or "ordered"
    cols = list(exec_res["columns"])
    norm_rows = rv.norm_rows([[row.get(c) for c in cols] for row in exec_res["rows"]])
    tcs = [{
        "dataset_ref": "enterprise/base",
        "dataset_version": ver,
        "compare_mode": mode,
        "reference_sql": clean_sql,
        "expected_columns": cols,
        "expected_rows": norm_rows,
        "row_count": exec_res["row_count"],
        "result_hash": rv.result_hash(norm_rows, mode),
    }]
    with begin() as conn:
        return promotion.promote(conn, dict(d), ver, mode, clean_sql, tcs)


def _back_to_human(conn: Connection, draft: dict, reason: str | None = None, target_status: str = "needs_human") -> None:
    ex(conn, """UPDATE draft.question_drafts SET status=:st, locked_by=NULL, review_lease_expires_at=NULL,
                status_reason=COALESCE(:r, status_reason), updated_at=now()
                WHERE draft_id=:i AND status='reviewing' AND locked_by=:w AND review_lease_version=:v""",
       st=target_status, r=reason, i=draft["draft_id"], w=draft["locked_by"], v=draft["review_lease_version"])


def _admin_resolve(res: dict, datasets: list, draft: dict | None = None, sql: str | None = None, custom_sql_used: bool = False) -> dict:
    """Nếu engine dừng ở needs_human chỉ vì lý do 'phán đoán của người', admin được xác nhận: dựng test case từ chính kết quả đã chạy.
    Ngoài ra, nếu draft là câu hỏi tổng hợp trực tiếp trên Web UI / Demo (đã có sẵn reference_sql hợp lệ) hoặc admin cấp custom_sql, chạy thực thi trực tiếp trên Sandbox để dựng test case."""
    if res["status"] == "approved":
        return res
    reasons = set(res["reasons"])
    selected = next((s for s in res.get("samples", []) if s.get("is_selected")), None)
    if res["status"] == "needs_human" and reasons and reasons <= pr.ADMIN_OVERRIDABLE and selected and res.get("reference_sql"):
        mode = res["mode"]
        tcs = []
        for ds in datasets:
            r = selected["results"][ds.ref]
            if r["status"] != "ok" or r["truncated"]:
                return res                     # kết quả bị cắt/lỗi: không thể làm đáp án chấm điểm
            tcs.append({"dataset_ref": ds.ref, "dataset_version": ds.version, "compare_mode": mode, "reference_sql": selected["sql"],
                        "expected_columns": r["columns"], "expected_rows": r["rows"], "row_count": r["row_count"],
                        "result_hash": rv.result_hash(r["rows"], mode)})
        return {**res, "status": "approved", "testcases": tcs, "overridden": sorted(reasons)}

    # Nếu draft có sẵn reference_sql hoặc admin gửi custom_sql và không vướng lỗi thiếu ORDER BY bắt buộc:
    if draft and (draft.get("reference_sql") or custom_sql_used) and sql and "required_order_by_missing" not in reasons and "order_by_contract_mismatch" not in reasons:
        from . import submissions
        clean_sql = submissions.guard_select(sql)
        try:
            exec_res = submissions.execute_sandbox_sql(clean_sql)
        except Exception as exc:
            raise bad_request(f"SQL không thực thi được trên enterprise_db: {exc}") from exc
        if exec_res["row_count"] > 0:
            mode = draft.get("compare_mode") or "ordered"
            norm_r = rv.norm_rows([[row.get(c) for c in exec_res["columns"]] for row in exec_res["rows"]])
            tcs = [{
                "dataset_ref": "enterprise/base",
                "dataset_version": 1,
                "compare_mode": mode,
                "reference_sql": clean_sql,
                "expected_columns": exec_res["columns"],
                "expected_rows": norm_r,
                "row_count": exec_res["row_count"],
                "result_hash": rv.result_hash(norm_r, mode),
            }]
            return {
                **res,
                "status": "approved",
                "mode": mode,
                "reference_sql": clean_sql,
                "testcases": tcs,
                "overridden": sorted(reasons),
            }
    return res
