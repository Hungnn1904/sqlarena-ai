"""Unit tests cho `ai/validator.py` (AST PostgreSQL, SQLSchema, phát hiện trùng lặp, kiểm tra readonly & validate toàn trình)."""
from __future__ import annotations

from unittest.mock import patch
import psycopg
import pytest

import validator as vd

_SCHEMA = {
    "employees": {"employee_id": "int4", "full_name": "text", "department_id": "int4", "salary": "numeric", "status": "text"},
    "departments": {"department_id": "int4", "department_name": "text", "manager_employee_id": "int4"},
}
_REFS = ["Q1", "Q2", "Q3", "Q4", "Q5"]
_FKS = [
    {"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]},
]


def _base_request(overrides: dict | None = None) -> dict:
    req = {
        "skill": "S1",
        "difficulty": "easy",
        "domain": "Human Resources",
        "allowed_domains": ["Human Resources", "Finance"],
        "allowed_skills": ["S1", "S2", "S3", "S4", "S5", "S6"],
        "context_tables": ["employees", "departments"],
        "fk_relations": _FKS,
    }
    return {**req, **(overrides or {})}


def _base_candidate(overrides: dict | None = None) -> dict:
    cand = {
        "title": "Danh sách nhân viên đang làm việc",
        "question": "Liệt kê mã và họ tên nhân viên đang có trạng thái active.",
        "difficulty": "easy",
        "primary_skill_group": "S1",
        "skills": ["S1"],
        "business_domain": "Human Resources",
        "business_goal": "Tra cứu nhân sự đang hoạt động",
        "difficulty_reason": "Lọc trực tiếp trên một bảng",
        "tables_used": ["employees"],
        "required_columns": {"employees": ["employee_id", "full_name", "status"]},
        "source_question_ids": list(_REFS),
        "logic_signature": {
            "output_grain": "employee",
            "analysis_goal": "list active employees",
            "filter_pattern": "status equals active",
            "aggregation_pattern": "none",
        },
        "reference_sql": "SELECT e.employee_id AS id, e.full_name AS name FROM employees e WHERE e.status = 'active'",
    }
    return {**cand, **(overrides or {})}


@pytest.mark.parametrize(
    "unsafe_sql,err_match",
    [
        ("DELETE FROM employees", "Chi chap nhan mot SELECT"),
        ("SELECT 1; SELECT 2", "Chi chap nhan mot SELECT"),
        ("WITH d AS (DELETE FROM employees RETURNING employee_id) SELECT * FROM d", "SQL bi cam: DeleteStmt"),
        ("SELECT employee_id INTO backup_emp FROM employees", "(?i)intoclause"),
        ("SELECT employee_id FROM employees FOR UPDATE", "LockingClause"),
        ("SELECT CURRENT_DATE", "SQLValueFunction"),
        ("SELECT xmlelement(name emp, full_name) FROM employees", "AST node chua duoc cho phep"),
        ("SELECT custom_ns.count(*) FROM employees", "pg_catalog"),
        ("SELECT now()", "Ham khong nam trong allowlist: now"),
        ("SELECT employee_id::regclass FROM employees", "kieu built-in an toan"),
        ("SELECT employee_id::custom_ns.int4 FROM employees", "kieu built-in an toan"),
        ("SELECT 1 << 2", "Operator khong nam trong allowlist"),
        (
            "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 2) "
            "SEARCH DEPTH FIRST BY n SET seq SELECT n FROM r",
            "SEARCH/CYCLE",
        ),
    ],
)
def test_parse_select_blocks_unsafe_ast_constructs(unsafe_sql: str, err_match: str):
    with pytest.raises(ValueError, match=err_match):
        vd.parse_select(unsafe_sql)


def test_sql_schema_resolves_recursive_cte_union_using_lateral_and_wildcards():
    rec_sql = (
        "WITH RECURSIVE chain(emp_id, dept_id) AS ("
        "  SELECT employee_id, department_id FROM employees WHERE status = 'active' "
        "  UNION ALL "
        "  SELECT e.employee_id, c.dept_id FROM employees e JOIN chain c ON e.department_id = c.dept_id"
        ") SELECT emp_id, dept_id FROM chain"
    )
    meta = vd.derive_sql_metadata(rec_sql, _SCHEMA)
    assert meta == (["employees"], {"employees": ["department_id", "employee_id", "status"]})

    union_sql = (
        "SELECT employee_id AS id FROM employees "
        "UNION SELECT department_id AS id FROM departments ORDER BY id LIMIT 3"
    )
    assert vd.derive_sql_metadata(union_sql, _SCHEMA) == (
        ["departments", "employees"],
        {"departments": ["department_id"], "employees": ["employee_id"]},
    )

    using_lateral_sql = (
        "SELECT e.*, sub.cnt, COUNT(*) OVER () AS total_rows "
        "FROM (employees e JOIN departments d USING (department_id)) "
        "JOIN LATERAL (SELECT COUNT(d2.department_id) AS cnt FROM departments d2 WHERE d2.department_id = department_id) sub ON TRUE"
    )
    tables, cols = vd.derive_sql_metadata(using_lateral_sql, _SCHEMA)
    assert tables == ["departments", "employees"] and "salary" in cols["employees"]

    # Group/Order theo output alias + hàm không đặt alias + correlated outer alias
    alias_group_sql = "SELECT department_id AS dept_key, COUNT(*) FROM employees GROUP BY dept_key ORDER BY count DESC"
    assert vd.derive_sql_metadata(alias_group_sql, _SCHEMA) is not None
    corr_sql = "SELECT d.department_id FROM departments d WHERE EXISTS (SELECT 1 FROM employees e WHERE d.department_id = e.department_id)"
    assert vd.derive_sql_metadata(corr_sql, _SCHEMA) is not None
    assert vd.derive_sql_metadata("SELECT ghost_col FROM employees", _SCHEMA) is None


@pytest.mark.parametrize(
    "bad_sql,err_match",
    [
        ("SELECT employee_id, full_name FROM employees UNION SELECT department_id FROM departments", "khac so cot"),
        ("SELECT * FROM employees NATURAL JOIN departments", "NATURAL JOIN"),
        ("SELECT * FROM employees JOIN departments USING (ghost_id)", "Cot USING khong ton tai"),
        ("SELECT * FROM (employees e JOIN departments d ON e.department_id = d.department_id) AS j", "Alias cho ca JOIN"),
        ("SELECT * FROM other_schema.employees", "bang public cua world"),
        ("SELECT * FROM ghost_table", "Bang/CTE khong ton tai"),
        ("SELECT * FROM employees a, departments a", "Alias trung: a"),
        ("SELECT * FROM employees AS e(a, b, c, d, f, g)", "vuot so cot"),
        ("SELECT missing_alias.* FROM employees e", "Alias cua wildcard khong ton tai"),
        ("SELECT employee_id, employee_id FROM employees", "Cot ket qua trung ten"),
        ("SELECT 1 + 1, 2 + 2 FROM employees", "Cot ket qua trung ten"),
        ("SELECT json_build_object('x', e.*) FROM employees e", "Wildcard chi duoc dung o SELECT target"),
        ("SELECT other_db.public.employees.employee_id FROM employees", "ngoai schema public"),
        ("SELECT e.ghost_col FROM employees e", "Cot khong ton tai: e.ghost_col"),
        ("SELECT department_id FROM employees e JOIN departments d ON e.department_id = d.department_id", "Cot mo ho"),
    ],
)
def test_sql_schema_rejects_invalid_scopes_and_aliases(bad_sql: str, err_match: str):
    tree = vd.parse_select(bad_sql)
    with pytest.raises(ValueError, match=err_match):
        vd.SQLSchema(_SCHEMA).query(tree)


def test_sql_schema_rejects_unaliased_subselect_and_unsupported_from_node():
    resolver = vd.SQLSchema(_SCHEMA)
    with pytest.raises(ValueError, match="Subquery FROM can alias"):
        resolver.query({"SelectStmt": {"fromClause": [{"RangeSubselect": {"subquery": {"SelectStmt": {}}}}]}})
    with pytest.raises(ValueError, match="FROM chi ho tro"):
        resolver.query({"SelectStmt": {"fromClause": [{"UnknownFrom": {}}]}})


def test_skill_contract_repair_hints_sql_shape_and_detect_duplicate():
    assert len(vd.skill_contract("S1", "easy")) == 2
    hints = vd.repair_hints(["Bang ngoai context", "S2 thieu", "duplicate"], {"context_tables": ["employees"]})
    assert sum(h.startswith("FIX:") for h in hints) == 3

    s1 = vd.sql_shape("SELECT e1.employee_id FROM public.employees e1 JOIN employees e2 ON e1.department_id = e2.department_id WHERE e1.salary > 100")
    s2 = vd.sql_shape("SELECT a.employee_id FROM employees a JOIN employees b ON a.department_id = b.department_id WHERE a.salary > 999")
    assert s1 == s2

    cand = _base_candidate()
    assert vd.detect_duplicate(cand, [])["closest_question"] is None

    # 1) Trùng nguyên văn câu hỏi
    dup_exact = vd.detect_duplicate(cand, [{"id": "C1", "origin": "core", "question_text": cand["question"]}])
    assert dup_exact["exact_duplicate"] is True and dup_exact["duplicate_reason"] == "normalized_text"

    # 2) Trùng logic_signature dạng legacy metadata
    legacy_item = {
        "question_id": "C2",
        "origin": "core",
        "question": "Câu hỏi hoàn toàn khác về nhân sự",
        "metadata": {
            "logic_signature": {
                "goal": "list active employees",
                "grain": "employee",
                "predicate": "status equals active",
                "transformation": "none",
            }
        },
    }
    dup_sig = vd.detect_duplicate(cand, [legacy_item])
    assert dup_sig["logic_duplicate"] is True and dup_sig["duplicate_reason"] == "identical_logic_signature"

    # 3) Trùng hình thái AST SQL + bỏ qua SQL lỗi trong corpus + khớp 2/4 trường logic_signature
    shape_corpus = [
        {"id": "BAD_SQL", "question": "Câu hỏi có SQL hỏng", "reference_sql": "DELETE FROM employees"},
        {
            "id": "C3",
            "origin": "draft",
            "question": "Truy vấn nhân viên đang làm việc hiện tại",
            "reference_sql": "SELECT x.employee_id AS ma, x.full_name AS ten FROM employees x WHERE x.status = 'inactive'",
            "logic_signature": {
                "output_grain": "employee",
                "analysis_goal": "list active employees",
                "filter_pattern": "other",
                "aggregation_pattern": "other",
            },
        },
    ]
    dup_shape = vd.detect_duplicate(cand, shape_corpus, high=0.95, review=0.30)
    assert dup_shape["logic_duplicate"] is True and dup_shape["duplicate_reason"] == "same_SQL_shape_ignoring_literals_aliases"
    assert dup_shape["suspected_duplicate"] is True and dup_shape["logic_review_pairs"]


def test_validate_question_covers_error_branches_and_human_review_pass():
    req = _base_request({"context_group": None})
    q_cand = {k: v for k, v in _base_candidate().items() if k != "reference_sql"}
    q_cand["output_columns"] = ["id", "name"]

    assert vd.validate_question("not-a-dict", req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "sql": "SELECT 1"}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "notes": ["SELECT id FROM employees"]}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "title": " "}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "skills": ["S1", "S1"]}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "output_columns": []}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "logic_signature": {}}, req, _SCHEMA, _REFS, [])["passed_basic"] is False

    # Lỗi schema & metadata
    assert vd.validate_question({**q_cand, "required_columns": {}}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "tables_used": ["ghost"], "required_columns": {"ghost": ["id"]}}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "required_columns": {"employees": ["ghost"]}}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "required_columns": {"employees": ["status", "status"]}}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "difficulty": "hard"}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "business_domain": "Sales"}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "skills": ["S2"]}, req, _SCHEMA, _REFS, [])["passed_basic"] is False
    assert vd.validate_question({**q_cand, "source_question_ids": ["Q1"]}, req, _SCHEMA, _REFS, [])["passed_basic"] is False

    # Lỗi phụ thuộc câu hỏi & trùng lặp
    dep_fail = {**q_cand, "question": "Liệt kê tên khách hàng."}
    assert vd.validate_question(dep_fail, req, {**_SCHEMA, "customers": {"full_name": "text"}}, _REFS, [])["passed_basic"] is False
    assert vd.validate_question(q_cand, req, _SCHEMA, _REFS, [{"id": "D1", "question": q_cand["question"]}])["passed_basic"] is False

    near_corpus = [{"id": "D2", "question": q_cand["question"] + " đang làm việc tại công ty"}]
    ok_rep = vd.validate_question(q_cand, req, _SCHEMA, _REFS, near_corpus, high=0.99, review=0.20)
    assert ok_rep["passed_basic"] is True and ok_rep["review_disposition"] == "NEEDS_HUMAN"
    assert any("suspected_duplicate" in w for w in ok_rep["warnings"])


class _FakeResult:
    def __init__(self, row):
        self._row = row

    def fetchone(self):
        return self._row


class _FakeCursor:
    def __init__(self, batches, cols=("id",)):
        self._batches = list(batches)
        self.description = [type("Col", (), {"name": c})() for c in cols]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, _sql):
        return None

    def fetchmany(self, _size):
        return self._batches.pop(0) if self._batches else []


class _FakeConn:
    def __init__(self, fetch_rows, batches=None):
        self._rows = list(fetch_rows)
        self._batches = batches if batches is not None else [[(1,), (2,)], []]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def transaction(self):
        return self

    def execute(self, sql, _params=None):
        if sql.startswith(("SET ", "SELECT set_config", "EXPLAIN ")):
            return _FakeResult(None)
        return _FakeResult(self._rows.pop(0))

    def cursor(self, name=None):
        assert name == "model_a_readonly"
        return _FakeCursor(self._batches)


def test_verify_readonly_and_execute_readonly_cover_privileges_truncation_and_errors():
    ok_rows = [(True, False, False, False, False, False), None, None, None, None, {"ok": True}, (True,)]
    assert vd.verify_readonly(_FakeConn(ok_rows), _SCHEMA) is True

    with pytest.raises(ValueError, match="superuser"):
        vd.verify_readonly(_FakeConn([(True, True, False, False, False, False)]), _SCHEMA)
    with pytest.raises(ValueError, match="quyen ghi"):
        vd.verify_readonly(_FakeConn([(True, False, False, False, False, False), ("public", "employees"), None]), _SCHEMA)
    with pytest.raises(ValueError, match="shadow builtin"):
        vd.verify_readonly(_FakeConn([(True, False, False, False, False, False), None, None, ("count",), None]), _SCHEMA)
    with pytest.raises(ValueError, match="Thieu SELECT"):
        vd.verify_readonly(_FakeConn([(True, False, False, False, False, False), None, None, None, None, (False,)]), _SCHEMA)

    assert vd.execute_readonly("SELECT 1", {}, _SCHEMA)["status"] == "not_run"
    cfg = {"user": "ro_user", "connection": {}, "timeout_ms": 1500, "max_rows": 2}

    with patch.object(vd.psycopg, "connect", return_value=_FakeConn(list(ok_rows), [[(1,), (2,)], []])):
        res = vd.execute_readonly("SELECT 1", cfg, _SCHEMA)
        assert res["status"] == "executed_with_rows" and res["row_count"] == 2

    with patch.object(vd.psycopg, "connect", return_value=_FakeConn(list(ok_rows), [[(1,), (2,), (3,)]])):
        trunc = vd.execute_readonly("SELECT 1", cfg, _SCHEMA)
        assert trunc["result_truncated"] is True

    with patch.object(vd.psycopg, "connect", return_value=_FakeConn([(False, False, False, False, False, False)])):
        denied = vd.execute_readonly("SELECT 1", cfg, _SCHEMA)
        assert denied["status"] == "not_run"

    for exc, expected_status in (
        (psycopg.errors.QueryCanceled("canceled"), "timeout"),
        (psycopg.OperationalError("conn down"), "not_run"),
        (psycopg.DataError("div zero"), "execution_error"),
    ):
        with patch.object(vd.psycopg, "connect", side_effect=exc):
            assert vd.execute_readonly("SELECT 1", cfg, _SCHEMA)["status"] == expected_status


@pytest.mark.parametrize(
    "cand_override,req_override,err_sub",
    [
        ({"title": ""}, {}, "json:"),
        ({"skills": []}, {}, "json:"),
        ({"skills": ["S1", "S1"]}, {}, "json:"),
        ({"logic_signature": {}}, {}, "json:"),
        ({"required_columns": []}, {}, "json:"),
        ({"reference_sql": "DELETE FROM employees"}, {}, "sql_safety:"),
        ({"tables_used": ["ghost"], "required_columns": {"ghost": ["id"]}}, {}, "schema:"),
        ({"required_columns": {}}, {}, "schema:"),
        ({"required_columns": {"employees": ["ghost"]}}, {}, "schema:"),
        ({"tables_used": ["employees", "departments"], "required_columns": {"employees": ["employee_id", "full_name", "status"], "departments": ["department_id"]}}, {}, "tables_used lech SQL"),
        ({"required_columns": {"employees": ["employee_id"]}}, {}, "required_columns thieu cot SQL"),
        ({"difficulty": "hard"}, {}, "Khong duoc doi difficulty"),
        ({"business_domain": "Finance"}, {}, "Sai vung nghiep vu"),
        ({"business_domain": "Unknown"}, {"domain": None}, "Business domain khong co"),
        ({"skills": ["S2"]}, {}, "skills phai chua"),
        ({"source_question_ids": ["Q1"]}, {}, "source_question_ids"),
        ({"reference_sql": "SELECT COUNT(*) AS cnt FROM employees", "required_columns": {"employees": []}}, {}, "S1 khong phai"),
        ({}, {"skill": "S2", "difficulty": "medium"}, "S2 thieu"),
        ({}, {"skill": "S3", "difficulty": "medium"}, "S3 thieu"),
        ({}, {"skill": "S4", "difficulty": "medium"}, "S4 thieu"),
        ({}, {"skill": "S5", "difficulty": "medium"}, "S5 thieu"),
        ({}, {"skill": "S6", "difficulty": "hard"}, "S6 can"),
        (
            {
                "primary_skill_group": "S4",
                "skills": ["S4"],
                "reference_sql": "SELECT employee_id AS id FROM employees WHERE department_id IN (SELECT department_id FROM departments)",
                "tables_used": ["employees", "departments"],
                "required_columns": {"employees": ["employee_id", "department_id"], "departments": ["department_id"]},
            },
            {"skill": "S4", "difficulty": "easy"},
            "Easy khong nen",
        ),
    ],
)
def test_validate_catches_json_schema_and_skill_contract_violations(cand_override: dict, req_override: dict, err_sub: str):
    cand = _base_candidate(cand_override)
    if "skill" in req_override and "primary_skill_group" not in cand_override:
        cand["primary_skill_group"] = req_override["skill"]
        cand["skills"] = [req_override["skill"]]
    if "difficulty" in req_override and "difficulty" not in cand_override:
        cand["difficulty"] = req_override["difficulty"]
    rep = vd.validate(cand, _base_request(req_override), _SCHEMA, _REFS, [], {}, executor=lambda *_a: {"status": "not_run"})
    assert rep["passed_basic"] is False and any(err_sub in e for e in rep["errors"])


def test_validate_handles_non_dict_duplicates_and_execution_outcomes():
    req = _base_request()
    assert vd.validate([], req, _SCHEMA, _REFS, [], {})["passed_basic"] is False

    cand = _base_candidate()
    dup_rep = vd.validate(cand, req, _SCHEMA, _REFS, [{"id": "X1", "question": cand["question"]}], {})
    assert dup_rep["passed_basic"] is False and any("duplicate:" in e for e in dup_rep["errors"])

    near_corpus = [{"id": "X2", "question": cand["question"] + " tại chi nhánh chính"}]
    warn_rep = vd.validate(cand, req, _SCHEMA, _REFS, near_corpus, {}, high=0.99, review=0.20, executor=lambda *_a: {"status": "not_run"})
    assert warn_rep["passed_basic"] is True and any("suspected_duplicate" in w for w in warn_rep["warnings"])

    err_rep = vd.validate(cand, req, _SCHEMA, _REFS, [], {}, executor=lambda *_a: {"status": "timeout", "error": "tle"})
    assert err_rep["passed_basic"] is False and any("execution:" in e for e in err_rep["errors"])

    ok_rep = vd.validate(cand, req, _SCHEMA, _REFS, [], {}, executor=lambda *_a: {"status": "executed_with_rows", "row_count": 3})
    assert ok_rep["passed_basic"] is True
