"""Unit & Integration tests cho AI Gateway (apithat.dev), CLI vận hành, Worker/Heartbeat, Dossier & Startup Self-Heal."""
from __future__ import annotations

import io
import json
import time
import urllib.error
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app import cli, db
from app.errors import ApiError
from app.pipeline import engine as eng
from app.pipeline.leases import Heartbeat, LeaseLost
from app.services import auth as auth_svc
from app.services import draft_dossier, drafts, feedback, groups, jobs, questions, submissions, weekly
from app.worker import Worker
from conftest import enqueue_job, make_question
from fakes import FakeOllama


class _FakeHttpResp:
    def __init__(self, payload: str | bytes):
        self._bytes = payload if isinstance(payload, bytes) else payload.encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_engine_gateway_probe_key_masking_and_env_upsert(tmp_path: Path, client, admin_h):
    eng.clear_runtime_gateway_override()
    assert eng._normalize_apithat_base("https://apithat.dev") == "https://apithat.dev/v1"
    assert eng._normalize_apithat_base("https://apithat.dev/v1/") == "https://apithat.dev/v1"
    assert eng._mask_secret("") is None
    assert eng._mask_secret("sk-your-placeholder") is None
    assert eng._mask_secret("short123") == "***"
    assert eng._mask_secret("sk-live-1234567890abcdef") == "sk-l...cdef"

    env_file = tmp_path / ".env"
    env_file.write_text("# comment\nAPITHAT_MODEL=old\nOTHER=1\n", encoding="utf-8")
    eng._upsert_env_secret(env_file, {"APITHAT_MODEL": "gpt-5.6-sol", "APITHAT_API_KEY": "sk-test-abcdef123456"})
    txt = env_file.read_text(encoding="utf-8")
    assert "APITHAT_MODEL=gpt-5.6-sol" in txt and "APITHAT_API_KEY=sk-test-abcdef123456" in txt and "OTHER=1" in txt

    with pytest.raises(ValueError):
        eng.probe_apithat_key("short")

    models_json = json.dumps({
        "data": [
            {"id": "whisper-1"},
            {"id": "gpt-6.1-terra"},
            {"id": "gpt-5.6-sol"},
            {"id": "custom-coder-x"},
        ]
    })
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(models_json)), patch.object(eng, "BACKEND_DIR", tmp_path), patch.object(eng, "REPO_ROOT", tmp_path):
        discovered = eng.probe_apithat_key("sk-valid-1234567890abcdef", "https://apithat.dev")
        assert discovered[0] == "gpt-6.1-terra" and "whisper-1" not in discovered
        assert eng.probe_apithat_key("sk-valid-1234567890abcdef", "https://apithat.dev") == discovered

        info = eng.set_runtime_gateway_key("sk-valid-1234567890abcdef", "https://apithat.dev", persist_env=True)
        assert info["valid"] is True and info["masked_key"] == "sk-v...cdef"
        assert (tmp_path / ".runtime" / "gateway.env").is_file()
        st = eng.get_gateway_status()
        assert st["valid"] is True and st["provider"] == "apithat.dev"

    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(models_json)):
        rk = client.post(
            "/api/v1/admin/gateway-key",
            json={"api_key": "sk-valid-9999888877776666", "base_url": "https://apithat.dev/v1", "persist_env": False},
            headers=admin_h,
        )
        assert rk.status_code == 200 and rk.json()["valid"] is True
        gs = client.get("/api/v1/admin/gateway-status", headers=admin_h)
        assert gs.status_code == 200 and gs.json()["configured"] is True
        assert client.get("/api/v1/admin/llm-usage", headers=admin_h).json()["active_provider"] == "apithat.dev"

    assert client.post("/api/v1/admin/gateway-key", json={"api_key": "bad", "persist_env": False}, headers=admin_h).status_code == 400

    eng.clear_runtime_gateway_override()
    err_401 = urllib.error.HTTPError("https://apithat.dev/v1/models", 401, "Unauthorized", hdrs=None, fp=io.BytesIO(b"{}"))
    with patch("urllib.request.urlopen", side_effect=err_401):
        with pytest.raises(ValueError, match="401"):
            eng.probe_apithat_key("sk-unauth-1234567890abcdef")
        eng._runtime_gateway_override["APITHAT_API_KEY"] = "sk-unauth-1234567890abcdef"
        assert eng.get_gateway_status()["valid"] is False

    err_502 = urllib.error.HTTPError("https://apithat.dev/v1/models", 502, "Bad Gateway", hdrs=None, fp=io.BytesIO(b"{}"))
    with patch("urllib.request.urlopen", side_effect=err_502):
        with pytest.raises(ValueError, match="502"):
            eng.probe_apithat_key("sk-badgw-1234567890abcdef")
    eng.clear_runtime_gateway_override()


def test_gateway_or_ollama_request_prompts_sse_json_claude_and_errors():
    eng.clear_runtime_gateway_override()
    cfg = {"APITHAT_API_KEY": "sk-live-abcdef1234567890", "APITHAT_BASE_URL": "https://apithat.dev/v1"}

    tags = eng.gateway_or_ollama_request(cfg, "/api/tags")
    assert any(m["name"] == "llama3" for m in tags["models"])

    ctx_payload = {
        "world_schema": {
            "context_group": {"domain": "Human Resources", "min_tables": 1, "max_tables": 2, "primary_tables": ["employees"]},
            "tables": [{"table": "employees", "columns": [{"name": "employee_id"}, {"name": "full_name"}]}],
            "fk_relations": [],
        },
        "source_references": [{"goal_to_avoid": "Đếm nhân sự"}],
    }
    model_a_prompt = (
        'TASK: {"skill": "S1", "difficulty": "easy"}\n'
        f"CONTEXT:\n{json.dumps(ctx_payload)}\n\nPREVIOUS ATTEMPT FAILED: fix cols\n\nOUTPUT OBJECT:\n{{}}"
    )
    sse_body = (
        "\n"
        'data: {"choices":[{"delta":{"content":"```json\\n{\\"title\\": \\"Test SSE\\","}}]}\n'
        "data: malformed-json-line\n"
        'data: {"choices":[{"delta":{"content":" \\"ok\\": true}\\n```"}}]}\n'
        "data: [DONE]\n"
    )
    models_resp = _FakeHttpResp(json.dumps({"data": [{"id": "gpt-5.6-sol"}]}))
    with patch("urllib.request.urlopen", side_effect=[models_resp, _FakeHttpResp(sse_body)]):
        out_a = eng.gateway_or_ollama_request(
            cfg,
            "/api/generate",
            {"prompt": model_a_prompt, "format": {"properties": {"title": {"type": "string"}}}},
        )
        assert out_a["done"] is True and json.loads(out_a["response"])["title"] == "Test SSE"

    solver_prompt = "Role header\n\nNORMALIZED QUESTION CONTRACT\ncontract\n\nSQL RULES:\nrules\n\nSOLVED EXAMPLES\nex\n\nReturn only JSON:\n{}"
    non_stream = json.dumps({"choices": [{"message": {"content": '{"sql": "SELECT 1"}'}}]})
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(non_stream)):
        out_b = eng.gateway_or_ollama_request(
            cfg,
            "/api/generate",
            {"prompt": solver_prompt, "format": {"properties": {"sql": {"type": "string"}}}},
        )
        assert json.loads(out_b["response"])["sql"] == "SELECT 1"

    audit_prompt = "AUDIT INPUT JSON:\n" + json.dumps({
        "query_contract": {"question_lines": ["Liệt kê cột employee_id từ employees."]},
        "allowed_tables_and_columns": {"employees": ["employee_id"]},
        "foreign_keys": [],
        "check_constraints": [],
        "candidate_sql": "SELECT employee_id FROM employees",
    })
    claude_cfg = {**cfg, "APITHAT_MODEL": "claude-sonnet-5-5"}
    claude_json = json.dumps({"content": [{"type": "text", "text": '{"verdict": "pass", "issues": [], "checks": []}'}]})
    with patch("urllib.request.urlopen", return_value=_FakeHttpResp(claude_json)):
        out_c = eng.gateway_or_ollama_request(
            claude_cfg,
            "/api/generate",
            {"prompt": audit_prompt, "format": {"properties": {"verdict": {"type": "string"}}}},
        )
        assert json.loads(out_c["response"])["verdict"] == "pass"

    with patch("urllib.request.urlopen", side_effect=OSError("network down")):
        with pytest.raises(ValueError, match="Gateway apithat.dev error"):
            eng.gateway_or_ollama_request(cfg, "/api/generate", {"prompt": "hi"})

    with pytest.raises(RuntimeError):
        eng.ledgered_request({}, "/api/generate", {"prompt": "hi"})
    eng.clear_runtime_gateway_override()


def test_cli_entrypoints_worker_leases_and_startup_self_heal(admin_id, capsys):
    eng.set_transport(FakeOllama())

    assert cli.main(["seed"]) == 0
    assert cli.main(["seed-demo"]) == 0
    assert cli.main(["create-admin", "--email", "cli_admin@test.io", "--username", "cli_admin"]) == 0
    assert cli.main(["token", "--user-id", str(admin_id)]) == 0
    with patch.object(eng.arena, "check_ollama", return_value={"available": True}):
        assert cli.main(["check"]) == 0

    enqueue_job(admin_id, quantity=1, difficulty=1, code="S1")
    assert cli.main(["worker", "--once"]) == 0
    with patch("subprocess.call", return_value=0) as mock_call:
        assert cli.main(["migrate"]) == 0
        mock_call.assert_called_once()
    _ = capsys.readouterr()

    jid = enqueue_job(admin_id, quantity=1, difficulty=1, code="S1")
    with Heartbeat("job", jid, "ghost-worker", version=999, lease_seconds=30, interval=0.03) as hb:
        time.sleep(0.09)
        with pytest.raises(LeaseLost):
            hb.check()

    w = Worker(worker_id="w-cov")
    enqueue_job(admin_id, quantity=1, difficulty=1, code="S1")
    with patch.object(w.gen, "run_job", side_effect=LeaseLost("lost job lease")):
        st = w.run_once()
        assert st["job"][1] == "lease_lost"

    with db.begin() as conn:
        w_id = db.q1(conn, "SELECT world_id FROM core.worlds LIMIT 1")["world_id"]
        db.ex(
            conn,
            "INSERT INTO draft.question_drafts (world_id, title, question, difficulty, skill_ids, blueprint, status, gen_model, gen_prompt_version) "
            "VALUES (:w, 'D1', 'Q1', 1, ARRAY[1], '{}'::jsonb, 'pending', 'manual', 'v1')",
            w=w_id,
        )
    with patch.object(w.rev, "review", side_effect=LeaseLost("lost draft lease")):
        st2 = w.run_once()
        assert st2["reviewed"][0][1] == "lease_lost"

    with patch.object(w, "run_once", return_value={"job": None, "reviewed": []}), patch("time.sleep", side_effect=StopIteration):
        with pytest.raises(StopIteration):
            w.run_forever()
    with patch.object(w, "run_once", side_effect=RuntimeError("boom")), patch("time.sleep", side_effect=StopIteration):
        with pytest.raises(StopIteration):
            w.run_forever()

    jobs._release_dead_reload_leases()
    with patch("time.sleep"), patch.object(jobs, "run_worker_until_idle"):
        jobs._run_worker_in_background()
    with patch.object(jobs, "run_worker_until_idle"), patch.object(jobs._wake_event, "wait", side_effect=StopIteration):
        with pytest.raises(StopIteration):
            jobs._background_worker_daemon()
    old_flag = jobs._daemon_started
    try:
        jobs._daemon_started = False
        with patch("threading.Thread", return_value=MagicMock()) as mock_th:
            jobs.start_background_worker_loop()
            jobs.start_background_worker_loop()
            mock_th.assert_called_once()
    finally:
        jobs._daemon_started = old_flag

    qid_keep = make_question(1, title="Câu giữ lại")
    qid_ret = make_question(1, title="Câu đã retire cũ", status="retired")
    with db.begin() as conn:
        w_id = db.q1(conn, "SELECT world_id FROM core.worlds LIMIT 1")["world_id"]
        did = db.q1(
            conn,
            """INSERT INTO draft.question_drafts (world_id, title, question, difficulty, skill_ids, blueprint, status, reference_sql, compare_mode, gen_model, gen_prompt_version)
               VALUES (:w, 'Draft cũ còn approved', 'Mô tả', 1, ARRAY[1], '{}'::jsonb, 'approved', 'SELECT 1', 'unordered', 'manual', 'v1') RETURNING draft_id""",
            w=w_id,
        )["draft_id"]
        db.ex(conn, "UPDATE live.questions SET source_draft_id=:d WHERE question_id=:q", d=did, q=qid_ret)
        db.ex(conn, "DELETE FROM live.weekly_set_items")
        db.ex(conn, "DELETE FROM live.weekly_sets")
        sid = db.q1(
            conn,
            "INSERT INTO live.weekly_sets (week_start, title, status, published_at) VALUES (DATE '2099-01-05', 'Set Heal', 'published', now()) RETURNING set_id",
        )["set_id"]
        db.ex(conn, "INSERT INTO live.weekly_set_items (set_id, question_id, position) VALUES (:s, :q1, 1), (:s, :q2, 2)", s=sid, q1=qid_ret, q2=qid_keep)

    db.ensure_runtime_schema()
    with db.begin() as conn:
        rem = db.q(conn, "SELECT question_id, position FROM live.weekly_set_items WHERE set_id=:s ORDER BY position", s=sid)
        assert [(r["question_id"], r["position"]) for r in rem] == [(qid_keep, 1)]
        assert db.q1(conn, "SELECT status FROM draft.question_drafts WHERE draft_id=:d", d=did)["status"] == "rejected"


def test_dossier_submissions_feedback_and_draft_edge_helpers(admin_id):
    assert submissions.json_value(Decimal("12.50")) == "12.5"
    assert submissions.json_value(Decimal("0")) == "0"
    assert submissions.json_value(Decimal("NaN")) == "NaN"
    assert submissions.json_value(3.25) == "3.25"
    assert submissions.json_value(timedelta(seconds=90)) == "90"
    assert submissions.json_value(b"abc") == "616263"
    assert submissions.json_value([1, {"k": Decimal("2.0")}]) == [1, {"k": "2"}]
    assert submissions.json_value(datetime(2026, 12, 1, 10, 0, 0)).startswith("2026-12-01")
    assert submissions._canonical_cell([1, {"a": "007", "b": "10.00"}]) == ["1", {"a": "007", "b": "10"}]
    assert submissions._normalize_expected_rows({"columns": ["a"], "rows": []}) == []
    assert submissions.diagnose_mismatch(
        {"columns": ["a"], "rows": [{"a": 1}], "row_count": 1},
        {"columns": ["a"], "rows": [{"a": 2}], "row_count": 1},
    )["reason_code"] == "VALUE_MISMATCH"

    plan_nodes, warns = [], []
    submissions._walk_plan_nodes(
        {"Node Type": "Seq Scan", "Relation Name": "employees", "Actual Rows": 250, "Plans": [{"Node Type": "Hash"}]},
        plan_nodes,
        warns,
    )
    assert len(plan_nodes) == 2 and len(warns) == 1

    # Domain inference coverage across all 6 enterprise domains
    for bp_dom in ("finance", "hr", "crm", "product", "inventory", "sales", "general"):
        cat, top = weekly._infer_domain_and_topic([], None, bp_dom)
        assert cat and top

    assert draft_dossier.clean_model_name("ollama:llama3", "Model A") == "Model A"
    assert draft_dossier.clean_model_name("gpt-5.6-sol", "Model B") == "gpt-5.6-sol"
    assert draft_dossier.parse_solve_prompt_tag("solve_b:s2_k3_r1") == (2, 3, 1)
    assert draft_dossier.parse_solve_prompt_tag("custom") == (None, None, 0)
    assert draft_dossier.parse_solve_prompt_tag(None) == (None, None, 0)
    for err_sample in ("403 quota", "401 unauthorized", "429 rate", "TimeoutError", "budget cap", "orphaned", "other_err"):
        _ = draft_dossier.format_error_alert(err_sample)
    assert draft_dossier._safe_json('{"a": 1}') == {"a": 1}
    assert draft_dossier._safe_json("not-json") == {}

    traps = draft_dossier.derive_pedagogical_traps(
        {
            "tables_used": ["employees", "departments"],
            "required_columns": {"employees": ["manager_id"]},
            "logic_signature": {"filter_pattern": "status active", "aggregation_pattern": "COUNT"},
            "skills": ["S2", "S3"],
            "question": "Sắp xếp giảm dần và xử lý NULL",
        },
        {"tables": [{"table": "employees", "columns": [{"name": "manager_id", "nullable": True}]}]},
    )
    assert len(traps) >= 3
    assert draft_dossier.derive_pedagogical_traps({"traps": ["Bẫy có sẵn"]}) == ["Bẫy có sẵn"]

    with db.begin() as conn:
        w_id = db.q1(conn, "SELECT world_id FROM core.worlds LIMIT 1")["world_id"]
        did = db.q1(
            conn,
            """INSERT INTO draft.question_drafts
               (world_id, title, question, difficulty, skill_ids, blueprint, status, status_reason, reference_sql, compare_mode, gen_model, gen_prompt_version)
               VALUES (:w, 'T1', 'Sắp xếp giảm dần', 2, ARRAY[1], '{}'::jsonb, 'reviewing', 'low_consensus, custom_flag', 'SELECT employee_id FROM employees', 'unordered', 'manual', 'v1')
               RETURNING draft_id""",
            w=w_id,
        )["draft_id"]
        db.ex(
            conn,
            """INSERT INTO draft.llm_call_ledger
               (draft_id, stage, attempt_no, provider, model, prompt_name, prompt_version, prompt_hash, request_hash, status, started_at)
               VALUES (:d, 'solve_b', 1, 'ollama', 'gpt-5.6-sol', 'solve_b:s1_k3_r1', 'v1', 'h1', 'r1', 'running', :st)""",
            d=did,
            st=datetime.now(timezone.utc) - timedelta(seconds=3),
        )
        enriched = draft_dossier.attach_live_progress(conn, [{"draft_id": did, "status": "reviewing", "job_id": None}])
        assert enriched[0]["live_progress"]["step"] == 3 and enriched[0]["live_progress"]["active_sample"] == 1

        dossier = draft_dossier.build_acceptance_dossier(
            conn,
            {"draft_id": did, "status": "needs_human", "question": "Sắp xếp giảm dần", "status_reason": "low_consensus", "tables_used": ["employees"]},
            {},
            {"duplicate": {"similarity": 0.8, "suspected_duplicate": True}},
            [{"run_id": 1, "review_round": 1, "sample_index": 0, "model_sql": "SELECT 1", "exec_status": "ok", "row_count": 1, "result_hash": "h1", "is_selected": True}],
            [
                {"stage": "decision", "reasons": ["low_consensus"]},
                {"stage": "repair", "raw_output": json.dumps({"phase": "repair", "attempted": 1, "history": [{"round": 1, "prior_reasons": ["empty_result"], "outcome": "needs_human"}]})},
            ],
        )
        assert dossier["originality"]["suspected_duplicate"] is True
        assert dossier["repair_and_traps"]["repair_history"]["attempted"] == 1

        did_app = db.q1(
            conn,
            """INSERT INTO draft.question_drafts
               (world_id, title, question, difficulty, skill_ids, blueprint, status, reference_sql, compare_mode, gen_model, gen_prompt_version)
               VALUES (:w, 'Approved Seed', 'Liệt kê employee_id', 1, ARRAY[1], '{}'::jsonb, 'approved', 'SELECT employee_id FROM employees ORDER BY employee_id', 'ordered', 'manual', 'v1')
               RETURNING draft_id""",
            w=w_id,
        )["draft_id"]

    promoted_qid = drafts.ensure_promoted_ready_question(did_app)
    assert promoted_qid is not None
    assert drafts.ensure_promoted_ready_question(did_app) == promoted_qid
    assert drafts.ensure_promoted_ready_question(999999) is None

    q_s5 = make_question(3, code="S5", title="Nhân viên không có quản lý trực tiếp")
    q_s3 = make_question(2, code="S3", title="Tổng hợp đa bảng")
    admin_user = {"user_id": admin_id, "role": "admin"}
    empty_grp = groups.create(admin_user, "Nhóm Rỗng", None, None, None)
    with db.begin() as conn:
        with pytest.raises(ApiError):
            groups.publish(conn, admin_user, empty_grp["group_id"], "append_active", None)
    grp = groups.create(admin_user, "Nhóm S5 S3", "Mô tả", [q_s5], None)
    with db.begin() as conn:
        pub = groups.publish(conn, admin_user, grp["group_id"], "new_weekly_set", "Set S5")
        assert pub["set_id"] >= 1
        with pytest.raises(ApiError):
            groups.delete(conn, admin_user, grp["group_id"])
    grp2 = groups.create(admin_user, "Nhóm Append", None, [q_s3], None)
    with db.begin() as conn:
        groups.publish(conn, admin_user, grp2["group_id"], "append_active", None)
        assert submissions._resolve_question_id(conn, "ENT-006") == q_s5
        assert submissions._resolve_question_id(conn, str(q_s5)) == q_s5
        with pytest.raises(ApiError):
            submissions._resolve_question_id(conn, "SQL999")
        assert submissions.question_submissions(conn, None, q_s5) == {"items": []}
        assert submissions.ai_coach_assist(conn, q_s5, "SELECT employee_id FROM employees", mode="interview")["mode"] == "interview"
        assert submissions.ai_coach_assist(conn, q_s5, "SELECT employee_id FROM employees", mode="review")["clean_score"] >= 45
        assert submissions.ai_coach_assist(conn, q_s3, "SELECT 1", mode="interview")["mode"] == "interview"
        assert questions.admin_list(conn, "ready", 3, 1, "Nhân viên", 1, 20, has_reports=False)["total"] >= 0

        learner_uid = db.q1(conn, "SELECT user_id FROM live.users WHERE email='learner@test.io'")["user_id"]
        r1 = feedback.submit_report(conn, learner_uid, q_s5, "wrong_answer_or_testcase", "Kiểm tra lại SQL")
        r2 = feedback.submit_report(conn, learner_uid, q_s3, "typo_or_column_name", "Góp ý nhỏ")

    res_rework = feedback.resolve_report(
        admin_user,
        r1["report_id"],
        {"action": "rework", "updated_sql": "SELECT employee_id, full_name FROM employees ORDER BY employee_id", "admin_note": "Đã sửa SQL"},
    )
    assert res_rework["report"]["status"] == "resolved"
    res_dismiss = feedback.resolve_report(admin_user, r2["report_id"], {"action": "dismiss", "admin_note": "Đề chuẩn"})
    assert res_dismiss["report"]["status"] == "dismissed"

    assert auth_svc.verify_password("pw", "invalid_hash") is False
    assert auth_svc.verify_password("pw", "pbkdf2_sha256$not_an_int$salt$digest") is False
    with db.begin() as conn:
        with pytest.raises(ApiError):
            groups._validate_ready_questions(conn, [999999])
        with pytest.raises(ApiError):
            questions.admin_detail(conn, 999999)
        with pytest.raises(ApiError):
            questions.restore(conn, admin_user, 999999, None)
        with pytest.raises(ApiError):
            feedback.resolve_report(admin_user, 999999, {"action": "dismiss"})
