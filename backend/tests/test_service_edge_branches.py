"""Unit tests bổ sung cho các nhánh biên của order_spec, multi-testcase grading, draft_dossier, jobs & groups."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app import db
from app.errors import ApiError
from app.services import auth as auth_svc
from app.services import draft_dossier, drafts, feedback, groups, jobs, order_spec, questions, submissions
from conftest import make_question, set_week_target


def test_order_spec_masking_and_sync_branches():
    masked = order_spec._mask_non_code_tokens(
        "SELECT 'it''s' AS a, \"col\"\"x\" AS b, $tag$body$tag$ AS c -- line\n/* blk */ FROM employees ORDER BY a DESC, b ASC"
    )
    assert "ORDER BY" in masked
    kept = order_spec._mask_non_code_tokens("SELECT 'it''s', \"col\"\"x\", $$txt$$ FROM employees", keep_literals_and_idents=True)
    assert "'it''s'" in kept

    q_txt, mode = order_spec.sync_question_order_contract(
        "Liệt kê nhân sự từ bảng employees.",
        "SELECT employee_id, full_name FROM employees ORDER BY hire_date DESC NULLS LAST, employee_id ASC",
        "ordered",
    )
    assert mode == "ordered" and "Sắp xếp" in q_txt

    q_unord, mode_u = order_spec.sync_question_order_contract(
        "Liệt kê nhân sự Sắp xếp theo hire_date giảm dần.",
        "SELECT employee_id, full_name FROM employees",
        "ordered",
    )
    assert mode_u == "unordered" and q_unord


def test_multi_testcase_submission_and_missing_testcases_error(client, admin_h, learner_h):
    set_week_target(client, admin_h, 2, 0, 0)
    q_multi = make_question(1, title="Câu 3 test cases")
    q_notc = make_question(1, title="Câu thiếu test case", with_test=False)

    with db.begin() as conn:
        for i, ref in enumerate(("enterprise/edge_null", "enterprise/edge_ties"), start=2):
            expected = '{"columns": ["x"], "rows": [[1]], "row_count": 1, "result_hash": "h", "compare_mode": "unordered"}'
            db.ex(
                conn,
                "INSERT INTO live.test_cases (question_id, dataset_ref, dataset_version, type, expected_result) "
                "VALUES (:q, :r, :v, 'edge', CAST(:e AS jsonb))",
                q=q_multi,
                r=ref,
                v=i,
                e=expected,
            )
        sid = db.q1(
            conn,
            "INSERT INTO live.weekly_sets (week_start, title, status, published_at) VALUES (DATE '2026-12-07', 'Set Multi', 'published', now()) RETURNING set_id",
        )["set_id"]
        db.ex(
            conn,
            "INSERT INTO live.weekly_set_items (set_id, question_id, position) VALUES (:s, :q1, 1), (:s, :q2, 2)",
            s=sid,
            q1=q_multi,
            q2=q_notc,
        )

    res_missing = client.post("/api/v1/submissions", json={"question_id": q_notc, "sql": "SELECT 1 AS x"}, headers=learner_h)
    assert res_missing.status_code == 409

    res_pass = client.post("/api/v1/submissions", json={"question_id": q_multi, "sql": "SELECT 1 AS x"}, headers=learner_h)
    assert res_pass.status_code == 200 and res_pass.json()["submission_status"] == "passed" and res_pass.json()["score"] == 100

    res_fail = client.post("/api/v1/submissions", json={"question_id": q_multi, "sql": "SELECT 2 AS x"}, headers=learner_h)
    assert res_fail.status_code == 200 and res_fail.json()["submission_status"] == "failed"


def test_draft_bulk_approve_skips_jobs_validation_and_dossier_steps(admin_id):
    admin_user = {"user_id": admin_id, "role": "admin"}
    with db.begin() as conn:
        w_id = db.q1(conn, "SELECT world_id FROM core.worlds LIMIT 1")["world_id"]
        d_pend = db.q1(
            conn,
            """INSERT INTO draft.question_drafts (world_id, title, question, difficulty, skill_ids, blueprint, status, gen_model, gen_prompt_version)
               VALUES (:w, 'P1', 'Q1', 1, ARRAY[1], '{}'::jsonb, 'pending', 'manual', 'v1') RETURNING draft_id""",
            w=w_id,
        )["draft_id"]
        d_nosql = db.q1(
            conn,
            """INSERT INTO draft.question_drafts (world_id, title, question, difficulty, skill_ids, blueprint, status, gen_model, gen_prompt_version)
               VALUES (:w, 'NH1', 'Q2', 1, ARRAY[1], '{}'::jsonb, 'needs_human', 'manual', 'v1') RETURNING draft_id""",
            w=w_id,
        )["draft_id"]
        d_aud = db.q1(
            conn,
            """INSERT INTO draft.question_drafts (world_id, title, question, difficulty, skill_ids, blueprint, status, gen_model, gen_prompt_version)
               VALUES (:w, 'AUD1', 'Q3', 1, ARRAY[1], '{}'::jsonb, 'reviewing', 'manual', 'v1') RETURNING draft_id""",
            w=w_id,
        )["draft_id"]
        db.ex(
            conn,
            """INSERT INTO draft.llm_call_ledger
               (draft_id, stage, attempt_no, provider, model, prompt_name, prompt_version, prompt_hash, request_hash, status, started_at)
               VALUES (:d, 'checklist_b', 1, 'ollama', 'gpt-5.6-sol', 'audit', 'v1', 'h', 'r', 'running', :st)""",
            d=d_aud,
            st=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        prog = draft_dossier.attach_live_progress(
            conn,
            [
                {"draft_id": d_pend, "status": "pending", "job_id": None},
                {"draft_id": d_aud, "status": "reviewing", "job_id": None},
            ],
        )
        assert prog[0]["live_progress"]["step"] == 2 and prog[1]["live_progress"]["step"] == 5

        dos_app = draft_dossier.build_acceptance_dossier(
            conn,
            {"draft_id": d_pend, "status": "approved", "question": "Liệt kê", "reference_sql": "SELECT 1"},
            {},
            None,
            [],
            [],
        )
        assert dos_app["consensus"]["consensus_pct"] == 100.0

        # Jobs validation & manual question validation branches
        with pytest.raises(ApiError):
            jobs.create(conn, admin_user, {"difficulty": 1, "skill_ids": [999], "quantity": 1}, None)
        with pytest.raises(ApiError):
            jobs.create(conn, admin_user, {"world_id": 999, "difficulty": 1, "skill_ids": [1], "quantity": 1}, None)
        with pytest.raises(ApiError):
            jobs.create(conn, admin_user, {"difficulty": 1, "skill_ids": [1], "quantity": 9999}, None)
        # Remap legacy skill_id 19..24 -> S1..S6
        j_ok, created = jobs.create(conn, admin_user, {"difficulty": 1, "skill_ids": [19], "quantity": 1}, "idem-remap")
        assert created is True and j_ok["job_id"] >= 1
        with pytest.raises(ApiError):
            jobs.create(conn, admin_user, {"difficulty": 1, "skill_ids": [19], "quantity": 2}, "idem-remap")

        with pytest.raises(ApiError):
            questions.create_manual(conn, admin_user, {"title": "T", "question": "Q", "reference_sql": "SELECT 1", "difficulty": 1, "skill_ids": [999]})
        with pytest.raises(ApiError):
            questions.create_manual(conn, admin_user, {"title": "T", "question": "Q", "reference_sql": "SELECT employee_id FROM employees WHERE 1=0", "difficulty": 1, "skill_ids": [1]})

        with pytest.raises(ApiError):
            auth_svc.register(conn, "x@y.z", "a", "Password123!")
        with pytest.raises(ApiError):
            auth_svc.register(conn, "x@y.z", "valid_u", "123")
        with pytest.raises(ApiError):
            auth_svc.change_password(conn, admin_id, "x", "123")
        with pytest.raises(ApiError):
            auth_svc.admin_update_user(conn, admin_user, admin_id, "invalid_role", None)
        with pytest.raises(ApiError):
            auth_svc.admin_update_user(conn, admin_user, admin_id, None, "invalid_status")

    ba = drafts.bulk_approve(admin_user, [d_pend, d_nosql, 999999], note="skip check")
    reasons = {s["draft_id"]: s["reason"] for s in ba["skipped"]}
    assert reasons[999999] == "not_found"
    assert reasons[d_nosql] == "no_valid_sql"
    assert reasons[d_pend].startswith("invalid_state")

    q_det1 = make_question(1, title="Det 1")
    q_det2 = make_question(1, title="Det 2")
    q_ret_grp = make_question(1, title="Ret Grp", status="retired")
    with db.begin() as conn:
        assert groups.list_groups(conn) == {"items": [], "total": 0}
        with pytest.raises(ApiError):
            submissions.weekly_leaderboard(conn)
        with pytest.raises(ApiError):
            groups.get(conn, 999999)
        with pytest.raises(ApiError):
            groups._validate_ready_questions(conn, [q_ret_grp])
        dsid = db.q1(
            conn,
            "INSERT INTO live.weekly_sets (week_start, title, status) VALUES (DATE '2026-12-14', 'Draft WS', 'draft') RETURNING set_id",
        )["set_id"]
        db.ex(conn, "INSERT INTO live.weekly_set_items (set_id, question_id, position) VALUES (:s, :q1, 1), (:s, :q2, 2)", s=dsid, q1=q_det1, q2=q_det2)
    with pytest.raises(ApiError):
        groups.add_items(admin_user, 999999, [q_det1], None)
    g_det = groups.create(admin_user, "Group Detach", None, [q_det1], None)
    gid = g_det["group_id"]
    with db.begin() as conn:
        with pytest.raises(ApiError):
            groups.replace_items(conn, admin_user, gid, [q_det1, q_det1])
        with pytest.raises(ApiError):
            groups.publish(conn, admin_user, gid, "bad_mode", None)
        pub_out = groups.publish(conn, admin_user, gid, "append_active", "Auto Pub")
        assert submissions.weekly_leaderboard(conn, pub_out["set_id"])["set"]["set_id"] == pub_out["set_id"]
        with pytest.raises(ApiError):
            groups.update(conn, admin_user, gid, "X", None, {"name"})
        with pytest.raises(ApiError):
            groups.replace_items(conn, admin_user, gid, [q_det1])
        with pytest.raises(ApiError):
            groups.publish(conn, admin_user, gid, "append_active", None)
        rem_draft = db.q(conn, "SELECT question_id, position FROM live.weekly_set_items WHERE set_id=:s", s=dsid)
        assert [(r["question_id"], r["position"]) for r in rem_draft] == [(q_det2, 1)]

        learner_uid = db.q1(conn, "SELECT user_id FROM live.users WHERE email='learner@test.io'")["user_id"]
        rep_e = feedback.submit_report(conn, learner_uid, q_det1, feedback.REASON_LABELS["ambiguous_prompt"], "Check edge")
    with pytest.raises(ApiError):
        groups.add_items(admin_user, gid, [q_det2], None)
    with pytest.raises(ApiError):
        feedback.normalize_reason_type("unknown_code_xyz")
    with pytest.raises(ApiError):
        feedback.resolve_report(admin_user, rep_e["report_id"], {"action": "rework", "updated_sql": "DROP TABLE employees"})
    with pytest.raises(ApiError):
        feedback.resolve_report(admin_user, rep_e["report_id"], {"action": "rework", "updated_sql": "SELECT employee_id FROM employees WHERE 1=0"})
    with pytest.raises(ApiError):
        feedback.resolve_report(admin_user, rep_e["report_id"], {"action": "invalid_action"})

