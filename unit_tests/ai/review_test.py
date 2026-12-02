"""Unit tests cho `ai/review.py` (chuẩn hóa, phân tích AST/hợp đồng ngữ nghĩa, tự giải k mẫu, sửa lỗi & CLI)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import psycopg
import pytest

import review as rv

_SCHEMA = {
    "employees": {"employee_id": "integer", "department_id": "integer", "full_name": "text", "salary": "numeric", "status": "text"},
    "departments": {"department_id": "integer", "department_name": "text"},
}
_FIVE_CHECKS = [
    {"requirement": req, "status": "pass", "finding": "ok"}
    for req in (
        "output columns and aliases", "WHERE/HAVING/aggregate thresholds",
        "joins, row grain, EXISTS and correlated subqueries",
        "NULL/date/rounding/unit edge cases", "ordering and tie-breakers",
    )
]
_BASE_CFG = {
    "AI_PROVIDER": "ollama", "MODEL_NAME": "m_gen", "OLLAMA_HOST": "http://localhost:11434",
    "MAX_RETRIES": 1, "STATEMENT_TIMEOUT_MS": 1500, "MAX_RESULT_ROWS": 500,
    "OLLAMA_TIMEOUT_SECONDS": 30, "OLLAMA_CONTEXT_SIZE": 4096, "DUPLICATE_REVIEW": 0.6, "DUPLICATE_HIGH": 0.85,
    "WORLD_ID": "enterprise_v1", "ENTERPRISE_DB_HOST": "localhost", "ENTERPRISE_DB_PORT": "5432",
    "ENTERPRISE_DB_NAME": "ent_db", "ENTERPRISE_DB_USER": "ro_u", "CATALOG_DB_HOST": "localhost",
    "CATALOG_DB_PORT": "5432", "CATALOG_DB_NAME": "ent_db", "CATALOG_DB_USER": "cat_u",
}


class _MemDataset:
    def __init__(self, rows_seq=None, columns=("employee_id", "full_name"), ref="enterprise/base"):
        self.ref, self.version, self.kwargs = ref, "v1", {"dbname": "ent_db"}
        self._seq = list(rows_seq) if rows_seq is not None else [[[1, "An"], [2, "Bình"]]]
        self._cols = list(columns)

    def run(self, _sql):
        item = self._seq.pop(0) if len(self._seq) > 1 else self._seq[0]
        if isinstance(item, dict):
            return item
        return {"status": "ok", "columns": list(self._cols), "rows": rv.norm_rows(item), "row_count": len(item), "truncated": False}


class _QueueConn:
    def __init__(self, responses: list): self._responses = list(responses)
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def transaction(self): return self
    def execute(self, _sql, _params=None):
        val = self._responses.pop(0) if self._responses else None
        res = MagicMock()
        res.fetchone.return_value = val
        res.fetchall.return_value = val if isinstance(val, list) else []
        return res


def _draft_row(overrides: dict | None = None) -> dict:
    cols_emp = [{"name": n, "type": t, "nullable": nl} for n, t, nl in (
        ("employee_id", "integer", False), ("department_id", "integer", True),
        ("full_name", "text", False), ("salary", "numeric", True), ("status", "text", False),
    )]
    cols_dept = [{"name": "department_id", "type": "integer", "nullable": False}, {"name": "department_name", "type": "text", "nullable": False}]
    base = {
        "draft_id": 10, "difficulty": "easy", "skills": ["S1"], "parent_ids": ["ENT-001"], "schema_text": "",
        "question": "Liệt kê mã và tên nhân viên. Cột kết quả: employee_id, full_name. Sắp xếp: employee_id tăng dần.",
        "schema_context": {
            "tables_used": ["employees"],
            "tables": [
                {"table": "employees", "primary_key": ["employee_id"], "checks": ["status IN ('active', 'inactive')"], "columns": cols_emp},
                {"table": "departments", "primary_key": ["department_id"], "checks": [], "columns": cols_dept},
            ],
            "fk_relations": [{"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]}],
            "business_rules": [{"code": "R1", "title": "Nhân sự", "related_tables": ["employees"]}],
        },
        "validation_report": {
            "candidate_metadata": {
                "primary_skill_group": "S1", "tables_used": ["employees"], "output_columns": ["employee_id", "full_name"],
                "logic_signature": {"output_grain": "mỗi nhân viên một dòng", "analysis_goal": "list", "filter_pattern": "none", "aggregation_pattern": "none"},
            },
            "duplicate": {},
        },
    }
    return {**base, **(overrides or {})}


def test_config_norm_value_and_result_comparisons():
    assert rv.norm_value(None) is None and rv.norm_value(True) is True
    assert rv.norm_value(Decimal("-0.00")) == "0" and rv.norm_value(Decimal("NaN")) == "NaN"
    assert rv.norm_value(Decimal("Infinity")) == "Infinity" and rv.norm_value(12.3400000001) == "12.34"
    assert rv.norm_value(date(2026, 12, 2)) == "2026-12-02"
    assert rv.norm_value(timedelta(seconds=1.5)) == "1.5" and rv.norm_value(b"\x0a") == "0a"
    assert rv.norm_value([Decimal("1.0"), {"b": 2, "a": 1}]) == ["1", {"a": "1", "b": "2"}]
    assert isinstance(rv.norm_value(object()), str)

    r1 = {"status": "ok", "columns": ["a", "b"], "rows": [[1, "x"], [2, "y"]], "row_count": 2}
    r2 = {"status": "ok", "columns": ["c", "d"], "rows": [[2, "y"], [1, "x"]], "row_count": 2}
    assert rv.same_result(r1, {"status": "err"}, "unordered") is False
    assert rv.same_result(r1, {**r2, "columns": ["c"]}, "unordered") is False
    assert rv.same_result(r1, r2, "unordered") is True and rv.same_result(r1, r2, "ordered") is False
    assert rv.diff_hint(r1, r2, "ordered")["same_as_multiset"] is True

    with patch.object(rv.arena, "load_config", side_effect=lambda: dict(_BASE_CFG)):
        cfg = rv.load_review_config({"REVIEW_THINK": "true", "REVIEW_VARIANT_DBS": "v1, v2"})
        assert cfg["REVIEW_THINK"] is True and cfg["REVIEW_VARIANT_DBS"] == ["v1", "v2"]
        for bad_env, match in (
            ({"REVIEW_MODEL_NAME": " , "}, "REVIEW_MODEL_NAME"),
            ({"REVIEW_SAMPLES": -1}, "REVIEW_SAMPLES"),
            ({"REVIEW_ZERO_VALID_ACTION": "skip"}, "REVIEW_ZERO_VALID_ACTION"),
            ({"REVIEW_THINK": "maybe"}, "REVIEW_THINK"),
            ({"REVIEW_MODEL_NAME": "m1,m2,m3", "REVIEW_SAMPLES": 2}, "REVIEW_SAMPLES phai >="),
            ({"REVIEW_SEMANTIC_AUDIT": "invalid"}, "REVIEW_SEMANTIC_AUDIT"),
            ({"REVIEW_REPAIR_ROUNDS": 4}, "REVIEW_REPAIR_ROUNDS"),
        ):
            with pytest.raises(ValueError, match=match):
                rv.load_review_config(bad_env)


def test_ordering_parsers_and_ast_sort_determinism():
    assert rv.expected_columns_from_text("Tìm nhân viên. Cột kết quả: `id`, full_name.") == ["id", "full_name"]
    assert rv.expected_columns_from_text("Không có mục cột") == []
    assert rv.normalize_output_columns("bad") == [] and rv.normalize_output_columns([{"name": "c1"}, " c2 "]) == ["c1", "c2"]

    no_ord_q = "Thống kê tổng.\nSắp xếp: Một dòng nên không có yêu cầu thứ tự."
    assert rv.explicit_no_order_requested(no_ord_q) is True
    assert rv.ordering_requested(no_ord_q) is False
    assert rv.ordering_required({"question": no_ord_q, "ordering_required": True}) is False
    assert rv.expected_order_specs_full({"question": no_ord_q}) == []

    assert rv.parse_expected_order("") == [] and rv.parse_expected_order("bad syntax here") == []
    assert rv.parse_expected_order_full("e.salary giảm dần NULLS LAST, employee_id asc") == [("salary", "desc", "last"), ("employee_id", "asc", "default")]
    assert rv.expected_order_specs({"question": "x", "expected_order_by": [{"column": "e.id", "direction": "desc", "nulls": "first"}]}) == [("id", "desc")]
    assert rv.expected_order_specs({"question": "x", "expected_order_by": [{}]}) == []
    assert rv.expected_order_specs({"question": "x", "expected_order_by": [{"column": "e.id", "direction": "sideways"}]}) == []
    assert rv.expected_order_specs({"question": "x", "expected_order_by": "id asc"}) == [("id", "asc")]
    assert rv.ordering_required({"question": "x", "ordering_required": False}) is False
    assert rv.ordering_required({"question": "x", "ordering_required": "false"}) is False
    assert rv.ordering_required({"question": "x", "ordering_required": "yes"}) is True

    t1, _ = rv.guard_sql("SELECT employee_id, salary + 1 AS s2 FROM employees ORDER BY 1 DESC NULLS LAST, salary + 1 ASC NULLS FIRST", _SCHEMA)
    assert rv.actual_order_specs_full(t1) == [("employee_id", "desc", "last"), ("s2", "asc", "first")]
    assert rv.actual_order_specs(t1) == [("employee_id", "desc"), ("s2", "asc")]
    assert rv.decide_mode(t1, "Sắp xếp giảm dần") == "ordered" and rv.tiebreaker_ok(t1, {"employee_id"}) is True

    t_unres, _ = rv.guard_sql("SELECT employee_id FROM employees ORDER BY salary + 99", _SCHEMA)
    assert rv.order_keys(t_unres) == [None]
    assert rv.ordering_deterministic(t_unres, ["employee_id"], [{"rows": [[1]]}], {"employee_id"}) is False
    assert rv.ordering_deterministic(t1, ["employee_id", "s2"], [{"rows": [[1, 10], [1, 10]]}], {"employee_id"}) is False
    assert rv.ordering_deterministic(t1, ["employee_id", "s2"], [{"rows": [[1, 10], [2, 10]]}], {"employee_id"}) is True
    assert rv.order_specs_match([("a", "asc", "default")], [("a", "asc", "last")]) is True
    assert rv.order_specs_match([("a", "asc", "default")], [("a", "asc", "first")]) is False
    assert rv.order_specs_match([("a", "asc", "default")], [("b", "asc", "default")]) is False
    assert rv.order_specs_match([], [("a", "asc", "default")]) is False


def test_static_semantic_contract_grain_shadowing_and_literals():
    with pytest.raises(ValueError): rv.guard_sql("", _SCHEMA)
    with pytest.raises(ValueError): rv.guard_sql("SELECT " + "1," * 2600 + "1", _SCHEMA)
    tricky_sql = (
        "SELECT DATE_TRUNC('month', '2026-01-15'::date)::date AS month, ROUND(MIN(COALESCE(salary, '1''2'::numeric)), 2) AS min_hours, "
        "ROUND(MAX(\"salary\"), 2) max_hours, ROUND(AVG(salary), 2) + 1 AS avg_hours, $$SELECT FROM$$ AS note, e.status "
        "FROM employees e WHERE e.department_id IS NOT NULL GROUP BY 1, e.status HAVING COUNT(*) >= 5 AND 'a''b' <> \"e\".\"status\" AND 'c\"\"d' <> ''"
    )
    ctx_sem = {
        "question": "Thống kê theo department_id (loại NULL), ít nhất 5 đơn delivered, month là ngày đầu tháng, làm tròn 2 chữ số. Cột kết quả: month, min_hours, max_hours, avg_hours.",
        "expected_output_columns": ["month", "min_hours", "max_hours", "avg_hours"],
    }
    issues = rv.explicit_semantic_contract_issues(ctx_sem, tricky_sql)
    assert "conditional_having_threshold_missing_delivered_filter" in issues and "required_rounding_missing_avg_hours" in issues

    bad_sem_sql = "SELECT '2026-01-01' AS month, 1 AS min_hours, 2 AS max_hours, 3 AS avg_hours FROM employees HAVING COUNT(*) FILTER (WHERE status = 'delivered') >= 5"
    issues2 = rv.explicit_semantic_contract_issues(ctx_sem, bad_sem_sql)
    assert "explicit_null_exclusion_missing" in issues2 and "month_output_must_be_date" in issues2

    join_tree, join_info = rv.guard_sql("SELECT d.department_id, d.department_name FROM departments d JOIN employees e ON e.department_id = d.department_id", _SCHEMA)
    grain_ctx = {"output_grain": "Mỗi phòng ban một dòng", "fks": ["employees(department_id) -> departments(department_id)"]}
    assert rv.one_to_many_join_grain_issues(grain_ctx, join_tree, join_info) == ["one_to_many_join_may_duplicate_output_grain"]
    assert rv.one_to_many_join_grain_issues({"output_grain": ""}, join_tree, join_info) == []
    assert rv.one_to_many_join_grain_issues({"output_grain": "Mỗi phòng ban theo tháng"}, join_tree, join_info) == []
    dist_tree, dist_info = rv.guard_sql("SELECT DISTINCT d.department_id FROM departments d JOIN employees e ON e.department_id = d.department_id", _SCHEMA)
    assert rv.one_to_many_join_grain_issues(grain_ctx, dist_tree, dist_info) == []
    grp_tree, grp_info = rv.guard_sql("SELECT d.department_id, COUNT(e.employee_id) AS c FROM departments d JOIN employees e ON e.department_id = d.department_id GROUP BY d.department_id", _SCHEMA)
    assert rv.one_to_many_join_grain_issues(grain_ctx, grp_tree, grp_info) == []

    sh_tree, _ = rv.guard_sql(
        "SELECT e.employee_id FROM employees e JOIN (SELECT employee_id FROM employees) s ON s.employee_id = e.employee_id "
        "WHERE EXISTS (SELECT 1 FROM employees e WHERE e.employee_id = 99 AND e.status = 'Invented')",
        _SCHEMA,
    )
    assert rv.shadowed_subquery_aliases(sh_tree) == ["e"]
    assert rv.hardcoded_id_literals(sh_tree, "Không nêu số") == ["employee_id=99"]
    assert rv.unstated_string_literals(sh_tree, "Không nêu nhãn", []) == ["Invented"]

    f_empty = {"joins": 0, "aggregate": False, "ctes": 0, "sublinks": 0, "range_subselects": 0, "window": False, "recursive": False, "selects": 1, "range_vars": 1}
    for sk in ("S2", "S3", "S4", "S5", "S6"):
        assert rv.skill_difficulty_issues(sk, "medium", f_empty)
    assert rv.skill_difficulty_issues("S1", "easy", {**f_empty, "ctes": 1}) == ["skill_s1_has_forbidden_features", "difficulty_easy_exceeded"]


def test_pg_dataset_build_datasets_and_migration_gaps():
    class _Cur:
        def __init__(self, batches):
            self._b, self.description = list(batches), [SimpleNamespace(name="id")]

        def __enter__(self): return self
        def __exit__(self, *e): return False
        def execute(self, _s): return None
        def fetchmany(self, _n): return self._b.pop(0) if self._b else []

    class _PgConn:
        def __init__(self, batches): self._b = batches
        def __enter__(self): return self
        def __exit__(self, *e): return False
        def transaction(self): return self
        def execute(self, *_a): return None
        def cursor(self, name=None): return _Cur(self._b)

    ds = rv.PgDataset("enterprise/base", {}, "v1", 1000, 2)
    with patch.object(rv.psycopg, "connect", return_value=_PgConn([[(1,), (2,), (3,)]])):
        res = ds.run("SELECT 1")
        assert res["status"] == "ok" and res["truncated"] is True and res["row_count"] == 2
    with patch.object(rv.psycopg, "connect", return_value=_PgConn([[(1,)], []])): assert ds.run("SELECT 1")["truncated"] is False
    with patch.object(rv.psycopg, "connect", side_effect=psycopg.errors.QueryCanceled("tle")): assert ds.run("SELECT 1")["status"] == "timeout"
    with patch.object(rv.psycopg, "connect", side_effect=psycopg.OperationalError("down")), pytest.raises(rv.InfraError): ds.run("SELECT 1")
    with patch.object(rv.psycopg, "connect", side_effect=psycopg.DataError("bad")): assert ds.run("SELECT 1")["status"] == "execution_error"

    with patch.object(rv.arena, "load_config", return_value=dict(_BASE_CFG)):
        cfg = rv.load_review_config({"REVIEW_VARIANT_DBS": "var1"})
    with pytest.raises(ValueError, match="ENTERPRISE_DB_USER"): rv.build_datasets({**cfg, "ENTERPRISE_DB_USER": ""})

    cat_conn = _QueueConn([[("employees",)], (2, "md5"), [("employees", "employee_id", "integer")]])
    with patch.object(rv.psycopg, "connect", return_value=cat_conn):
        ver, tbls, cols = rv.catalog_version(cfg, "ent_db")
        assert len(ver) == 16 and tbls == ["employees"]

    with patch.object(rv, "catalog_version", side_effect=[("v1", ["employees"], cols), ("v2", ["employees"], [])]), \
         patch.object(rv.psycopg, "connect", return_value=_QueueConn([])), patch.object(rv, "verify_readonly", return_value=True), \
         pytest.raises(ValueError, match="Variant var1"):
        rv.build_datasets(cfg)
    with patch.object(rv, "catalog_version", return_value=("v1", ["employees"], cols)), \
         patch.object(rv.psycopg, "connect", return_value=_QueueConn([])), patch.object(rv, "verify_readonly", return_value=True):
        assert len(rv.build_datasets(cfg)) == 2
    with patch.object(rv, "catalog_version", return_value=("v1", ["employees"], cols)), \
         patch.object(rv.psycopg, "connect", side_effect=psycopg.OperationalError("no login")), pytest.raises(rv.InfraError):
        rv.build_datasets(cfg)
    with patch.object(rv, "catalog_version", return_value=("v1", ["employees"], cols)), \
         patch.object(rv.psycopg, "connect", return_value=_QueueConn([])), patch.object(rv, "verify_readonly", side_effect=ValueError("super")), \
         pytest.raises(ValueError, match="Role chi doc"):
        rv.build_datasets(cfg)
    assert len(rv.migration_gaps(_QueueConn([{"t": None}, [], []]))) >= 8


def test_solver_and_semantic_auditor_wrappers():
    with patch.object(rv.arena, "load_config", return_value=dict(_BASE_CFG)):
        cfg = rv.load_review_config({"REVIEW_THINK": "false"})
    ctx = rv.draft_context(_draft_row())
    ctx["examples"] = [{"question": "Ví dụ", "sql": "SELECT 1"}]
    prompt = rv.build_solver_prompt(ctx, feedback="Sửa lỗi cột")
    assert "SOLVED EXAMPLES" in prompt and "PREVIOUS ATTEMPT" in prompt

    with patch.object(rv.arena, "ollama_request", side_effect=ValueError("offline")), pytest.raises(rv.InfraError):
        rv.call_solver(cfg, "p", 1, 0.2)
    for bad_resp, exc_cls in (
        ({"done_reason": "length", "response": "{}"}, rv.SolverOutputError), ({"prompt_eval_count": 4050, "response": "{}"}, rv.InfraError),
        ({"response": "not-json"}, rv.SolverOutputError), ({"response": '{"sql": "  "}'}, rv.SolverOutputError),
    ):
        with patch.object(rv.arena, "ollama_request", return_value=bad_resp), pytest.raises(exc_cls):
            rv.call_solver(cfg, "p", 1, 0.2)
    with patch.object(rv.arena, "ollama_request", return_value={"response": '{"sql": "SELECT 1;"}', "eval_count": 5}):
        sql, metrics = rv.make_solver(cfg)("p", 1, None)
        assert sql == "SELECT 1" and metrics["eval_count"] == 5
    assert rv.call_semantic_auditor({**cfg, "REVIEW_SEMANTIC_AUDIT": False}, ctx, "SELECT 1")["verdict"] == "needs_human"
    with patch.object(rv.arena, "ollama_request", side_effect=ValueError("offline")), pytest.raises(rv.InfraError):
        rv.call_semantic_auditor(cfg, ctx, "SELECT 1")
    for resp in ({"done_reason": "length"}, {"response": "{bad"}, {"response": '{"verdict": "bad"}'}, {"response": '{"verdict": "pass", "issues": [], "checks": [{"requirement": "unknown", "status": "pass", "finding": "ok"}]}'}):
        with patch.object(rv.arena, "ollama_request", return_value=resp):
            assert rv.call_semantic_auditor(cfg, ctx, "SELECT 1")["verdict"] == "needs_human"
    with patch.object(rv.arena, "ollama_request", return_value={"response": rv.json.dumps({"verdict": "pass", "issues": [], "checks": _FIVE_CHECKS})}):
        assert rv.make_auditor(cfg)(ctx, "SELECT 1")["verdict"] == "pass"
    with patch.object(rv.arena, "ollama_request", return_value={"response": rv.json.dumps({"verdict": "pass", "issues": [], "checks": [{"requirement": "x", "status": "fail", "finding": "sai lọc"}]})}):
        assert rv.make_auditor(cfg, calibrated=True)(ctx, "SELECT 1")["verdict"] == "needs_human"


def test_review_draft_consensus_calibrated_outliers_post_checks_and_repair():
    ctx = rv.draft_context(_draft_row())
    pass_audit = lambda _c, _s: {"verdict": "pass", "issues": [], "checks": _FIVE_CHECKS}
    s_ord = "SELECT employee_id, full_name FROM employees ORDER BY employee_id ASC"
    s_no_ord = "SELECT employee_id, full_name FROM employees"
    s_desc = "SELECT employee_id, full_name FROM employees ORDER BY employee_id DESC"

    # Pre-check, no_valid_solution & insufficient_valid_solutions
    bad_ctx = rv.draft_context(_draft_row({"question": "SELECT * FROM", "skills": ["S9"], "difficulty": "weird", "schema_context": {"tables": []}}))
    assert rv.review_draft(bad_ctx, [_MemDataset()], lambda *_a: ("SELECT 1", {}), 2, 0)["status"] == "rejected"
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: ("DELETE FROM x", {}), 2, 0)["reasons"] == ["no_valid_solution"]
    insuff = iter([s_ord, "DELETE FROM x"])
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: (next(insuff), {}), 2, 0)["reasons"] == ["insufficient_valid_solutions"]

    # Solve retry qua lỗi format, guard, dataset error rồi đồng thuận -> approved
    calls = iter([rv.SolverOutputError("fmt"), ("DELETE FROM employees", {}), (s_ord, {}), (s_ord, {}), (s_ord, {})])
    ds_flaky = _MemDataset([{"status": "execution_error", "error": "boom"}, [[1, "An"], [2, "Bình"]]])
    ok_res = rv.review_draft(ctx, [ds_flaky], lambda *_a: (_ for _ in ()).throw(nxt) if isinstance((nxt := next(calls)), Exception) else nxt, k=2, retries=3, models=["m1", "m2"], auditor=pass_audit)
    assert ok_res["status"] == "approved" and len(ok_res["testcases"]) == 1

    # Ordering contract & consensus failures (uncalibrated vs calibrated outlier/cluster recovery)
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: (s_no_ord, {}), k=2, retries=0)["reasons"] == ["required_order_by_missing"]
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: (s_desc, {}), k=2, retries=0)["reasons"] == ["order_by_contract_mismatch"]
    for sql_seq in ([s_ord, s_ord, s_no_ord], [s_ord, s_ord, s_desc]):
        it = iter(sql_seq)
        assert rv.review_draft(ctx, [_MemDataset()], lambda *_a, _it=it: (next(_it), {}), k=3, retries=0, auditor=pass_audit, calibrated=True)["status"] == "approved"

    loose_ctx = rv.draft_context(_draft_row({"question": "Liệt kê nhân viên từ thấp lên cao. Cột kết quả: employee_id, full_name."}))
    ds_tie = _MemDataset([[[1, "An"], [2, "Bình"]], [[1, "An"], [2, "Bình"]], [[2, "Bình"], [1, "An"]], [[1, "An"], [2, "Bình"]]])
    tie_sqls = iter([s_ord, s_ord, s_desc])
    assert rv.review_draft(loose_ctx, [ds_tie], lambda *_a: (next(tie_sqls), {}), k=3, retries=0, auditor=pass_audit, calibrated=True)["status"] == "approved"

    unord_ctx = rv.draft_context(_draft_row({"question": "Liệt kê nhân viên không sắp xếp. Cột kết quả: employee_id, full_name."}))
    assert rv.review_draft(unord_ctx, [_MemDataset([[[1, "An"]], [[2, "Bình"]]])], lambda *_a: (s_no_ord, {}), k=2, retries=0)["reasons"] == ["consensus_disagreement"]

    # Post-checks: truncated, empty, nondeterministic, uncalibrated vs calibrated notes (duplicate, literals, tiebreaker, month)
    assert rv.review_draft(ctx, [_MemDataset([{"status": "ok", "columns": ["employee_id", "full_name"], "rows": [["1", "An"]], "row_count": 1, "truncated": True}])], lambda *_a: (s_ord, {}), k=2, retries=0)["reasons"] == ["result_too_large"]
    assert rv.review_draft(ctx, [_MemDataset([[]])], lambda *_a: (s_ord, {}), k=2, retries=0)["reasons"] == ["empty_result"]
    assert rv.review_draft(ctx, [_MemDataset([[[1, "An"]], [[1, "An"]], [[9, "Khác"]]])], lambda *_a: (s_ord, {}), k=2, retries=0, auditor=pass_audit)["status"] == "rejected"

    rich_sql = (
        "SELECT e.employee_id, e.full_name FROM employees e "
        "WHERE EXISTS (SELECT 1 FROM employees e WHERE e.employee_id = 77 AND e.status = 'Invented') ORDER BY e.full_name ASC"
    )
    dup_base = _draft_row()
    dup_row = _draft_row({
        "question": "Liệt kê nhân viên. Cột kết quả: employee_id, full_name. Sắp xếp: full_name tăng dần.",
        "validation_report": {
            "candidate_metadata": {**dup_base["validation_report"]["candidate_metadata"], "tables_used": ["employees", "departments"]},
            "duplicate": {"suspected_duplicate": True, "similarity": 0.80},
        },
    })
    post_unc = rv.review_draft(rv.draft_context(dup_row), [_MemDataset([[[1, "A"], [2, "A"]]], columns=("employee_id", "full_name"))], lambda *_a: (rich_sql, {}), k=2, retries=0)
    for expected_flag in ("skill_s1_has_forbidden_features", "order_tiebreaker_missing", "subquery_alias_shadowing", "hardcoded_id_literal", "tables_mismatch", "unstated_string_literal", "suspected_duplicate"):
        assert expected_flag in post_unc["reasons"]

    # Calibrated cho phép status phổ biến ('active'), nới duplicate thấp, tiebreaker & month_output_must_be_date
    cal_month_row = _draft_row({
        "question": "Thống kê month là ngày đầu tháng từ thấp lên cao.",
        "skills": ["S2"],
        "validation_report": {
            "candidate_metadata": {"primary_skill_group": "S2", "tables_used": ["employees"], "output_columns": ["other_col"]},
            "duplicate": {"suspected_duplicate": True, "similarity": 0.40, "logic_review_pairs": [{"matching_fields": ["a"]}]},
        },
    })
    cal_m = rv.review_draft(rv.draft_context(cal_month_row), [_MemDataset([[[1, "2026-01-01"], [2, "2026-01-01"]]], columns=("employee_id", "month"))], lambda *_a: ("SELECT employee_id, '2026-01-01' AS month FROM employees WHERE status = 'active' ORDER BY month ASC", {}), k=3, retries=0, auditor=lambda _c, _s: {"verdict": "pass", "issues": [], "checks": []}, calibrated=True)
    assert cal_m["status"] == "approved"
    cal_inv = rv.review_draft(rv.draft_context({**cal_month_row, "validation_report": {**cal_month_row["validation_report"], "duplicate": {"suspected_duplicate": True, "similarity": 0.85}}}), [_MemDataset([[[1, "2026-01-01"]]], columns=("employee_id", "month"))], lambda *_a: ("SELECT employee_id, '2026-01-01' AS month FROM employees WHERE status = 'Invented' ORDER BY month ASC", {}), k=3, retries=0, calibrated=True)
    assert "unstated_string_literal" in cal_inv["reasons"] and "suspected_duplicate" in cal_inv["reasons"]

    # Auditor missing / exception & repair loop (approved_after_repair)
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: (s_ord, {}), k=2, retries=0, auditor=None)["reasons"] == ["semantic_audit_unavailable"]
    assert rv.review_draft(ctx, [_MemDataset()], lambda *_a: (s_ord, {}), k=2, retries=0, auditor=lambda *_a: (_ for _ in ()).throw(RuntimeError("err")))["reasons"] == ["semantic_audit_flagged"]
    rep_sqls = iter(["SELECT employee_id AS id, full_name FROM employees ORDER BY id ASC"] * 2 + [s_ord] * 2)
    repaired = rv.review_draft(ctx, [_MemDataset()], lambda *_a: (next(rep_sqls), {}), k=2, retries=0, auditor=pass_audit, repair_rounds=1)
    assert repaired["status"] == "approved" and repaired["stages"]["repair"]["approved_after_repair"] is True


def test_persistence_examples_and_cli_commands(tmp_path: Path):
    with patch.object(rv.arena, "load_config", return_value=dict(_BASE_CFG)):
        cfg = rv.load_review_config()
    ctx = rv.draft_context(_draft_row())
    pass_audit = lambda _c, _s: {"verdict": "pass", "issues": [], "checks": _FIVE_CHECKS}
    s_ord = "SELECT employee_id, full_name FROM employees ORDER BY employee_id ASC"
    ds = _MemDataset()
    approved_res = rv.review_draft(ctx, [ds], lambda *_a: (s_ord, {}), k=2, retries=0, auditor=pass_audit)

    with patch.object(rv.arena, "connect", return_value=_QueueConn([{"draft_id": 10}])):
        rv.persist(cfg, approved_res, [ds])
    with patch.object(rv.arena, "connect", return_value=_QueueConn([{"draft_id": 10}])):
        rv.persist(cfg, {**approved_res, "status": "needs_human", "testcases": [], "stages": {**approved_res["stages"], "repair": {"attempted": 1, "approved_after_repair": False}}}, [ds])
    with patch.object(rv.arena, "connect", return_value=_QueueConn([None])):
        with pytest.raises(ValueError, match="reviewing"):
            rv.persist(cfg, approved_res, [ds])

    pool = rv.load_example_pool(_QueueConn([[
        {"question_id": "E1", "difficulty": "easy", "primary_skill_group": "S1", "question_text": "Q1", "reference_sql": "SELECT 1", "metadata": {"tables_used": ["employees"]}},
        {"question_id": "E2", "difficulty": "hard", "primary_skill_group": "S3", "question_text": "Q2", "reference_sql": "", "metadata": {}},
    ]]), "enterprise_v1")
    assert rv.pick_examples(pool, ctx, 0) == [] and len(rv.pick_examples(pool, ctx, 2)) == 1

    with patch.object(rv.arena, "ollama_request", return_value={"models": []}):
        with pytest.raises(ValueError, match="ollama pull"):
            rv.ensure_model(cfg)
    with patch.object(rv.arena, "ollama_request", return_value={"models": [{"name": "m_gen:latest"}]}):
        rv.ensure_model(cfg)

    with patch.object(rv, "HERE", tmp_path):
        assert rv.new_output("review") != rv.new_output("review")
        with patch.object(Path, "open", side_effect=FileExistsError):
            with pytest.raises(ValueError):
                rv.new_output("review")

    with patch.object(rv.arena, "connect", return_value=_QueueConn([{"draft_id": 10}])):
        assert rv.claim(cfg, 10) is True
        rv.release(cfg, 10)
    assert rv.confirm("Continue?", True) is True
    with patch("builtins.input", return_value="y"):
        assert rv.confirm("Continue?", False) is True

    world_stub = {"schema_description": {"tables": [{"table": "employees", "primary_key": ["employee_id"], "constraints": [{"kind": "c", "definition": "employee_id > 0"}], "columns": [{"name": "employee_id", "postgres_type": "integer", "nullable": False}, {"name": "full_name", "postgres_type": "text", "nullable": False}]}]}, "fk_relations": []}
    src_item = {"question_id": "ENT-001", "difficulty": "easy", "primary_skill_group": "S1", "question_text": ctx["question"], "reference_sql": s_ord, "metadata": {"tables_used": ["employees"], "output_columns": ["employee_id", "full_name"]}}

    with patch.object(rv, "load_review_config", return_value=cfg), patch.object(rv, "HERE", tmp_path), \
         patch.object(rv, "ensure_model"), patch.object(rv, "build_datasets", return_value=[ds]), \
         patch.object(rv, "catalog_version", return_value=("v1", ["employees"], [])), patch("builtins.print"):
        with patch.object(rv, "migration_gaps", return_value=["gap1"]), patch.object(rv.arena, "connect", return_value=_QueueConn([[{"status": "pending", "n": 1}]])):
            assert rv.main(["--check"]) == 1
        with patch.object(rv.arena, "connect", return_value=_QueueConn([None])):
            assert rv.main(["--show", "99"]) == 1
        show_conn = _QueueConn([
            {"draft_id": 10, "status": "approved", "difficulty": "easy", "compare_mode": "ordered", "question": "Q"},
            [{"stage": "decision", "passed": True, "score": 100, "reasons": [], "created_at": datetime(2026, 12, 2, 10, 0)}],
            [{"sample_index": 0, "is_selected": True, "exec_status": "ok", "row_count": 2, "error": None, "model_sql": s_ord}],
            [{"dataset_ref": "enterprise/base", "dataset_version": "v1", "compare_mode": "ordered", "row_count": 2, "result_hash": "h"}],
        ])
        with patch.object(rv.arena, "connect", side_effect=[show_conn, _QueueConn([[]]), _QueueConn([[{"draft_id": 10}], None])]):
            assert rv.main(["--show", "10"]) == 0
            assert rv.main(["--reset-stuck", "--yes"]) == 0
            assert rv.main(["--reset-stuck", "--yes"]) == 0
        cal_ds = _MemDataset([[[99, "Sai"]], [[1, "An"]], [[1, "An"]], [[1, "An"]], [[1, "An"]]])
        with patch.object(rv.arena, "connect", return_value=_QueueConn([world_stub, [src_item, src_item], [src_item]])), \
             patch.object(rv, "build_datasets", return_value=[cal_ds]), patch.object(rv, "make_solver", return_value=lambda *_a: (s_ord, {})), \
             patch.object(rv, "make_auditor", side_effect=[pass_audit, lambda _c, _s: {"verdict": "needs_human", "issues": ["flag"], "checks": []}]):
            assert rv.main(["--calibrate", "--limit", "2", "--yes"]) == 0
        with patch.object(rv, "migration_gaps", return_value=["g1"]), patch.object(rv.arena, "connect", return_value=_QueueConn([])):
            assert rv.main(["--yes"]) == 1
        with patch.object(rv, "migration_gaps", return_value=[]), patch.object(rv.arena, "connect", return_value=_QueueConn([[_draft_row()], []])), patch.object(rv, "confirm", return_value=False):
            assert rv.main([]) == 0
        with patch.object(rv, "migration_gaps", return_value=[]), patch.object(rv.arena, "connect", return_value=_QueueConn([[_draft_row()], []])), patch.object(rv, "claim", return_value=False):
            assert rv.main(["--yes"]) == 0
        with patch.object(rv, "migration_gaps", return_value=[]), patch.object(rv.arena, "connect", return_value=_QueueConn([[_draft_row()], []])), patch.object(rv, "claim", return_value=True), patch.object(rv, "release"), patch.object(rv, "review_draft", side_effect=KeyboardInterrupt):
            assert rv.main(["--yes"]) == 1
        with patch.object(rv, "cmd_review", side_effect=rv.InfraError("infra")):
            assert rv.main(["--yes"]) == 1
        with patch.object(rv, "migration_gaps", return_value=[]), patch.object(rv.arena, "connect", return_value=_QueueConn([[_draft_row()], [src_item]])), \
             patch.object(rv, "claim", return_value=True), patch.object(rv, "persist"), \
             patch.object(rv, "make_solver", return_value=lambda *_a: (s_ord, {})), patch.object(rv, "make_auditor", return_value=pass_audit):
            assert rv.main(["--yes"]) == 0
        with patch.object(rv, "migration_gaps", return_value=[]), patch.object(rv.arena, "connect", return_value=_QueueConn([[_draft_row()], []])), \
             patch.object(rv, "claim", return_value=True), patch.object(rv, "release") as mock_rel, \
             patch.object(rv, "review_draft", side_effect=rv.InfraError("ollama down")):
            assert rv.main(["--yes"]) == 1 and mock_rel.called
        with patch.object(rv, "cmd_review", side_effect=KeyboardInterrupt):
            assert rv.main(["--yes"]) == 1
