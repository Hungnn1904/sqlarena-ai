"""Unit tests cho `ai/main.py` (cấu hình, đọc Rules, kiểm định DB, chọn ngữ cảnh, gọi Ollama, lưu Draft & phiên sinh đề)."""
from __future__ import annotations

import io
import json
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch
import psycopg
import pytest

import main as arena

_VALID_ENV = {
    "AI_PROVIDER": "ollama", "MODEL_NAME": "llama3", "OLLAMA_HOST": "http://localhost:11434",
    "MAX_RETRIES": "1", "STATEMENT_TIMEOUT_MS": "2000", "MAX_RESULT_ROWS": "1000",
    "OLLAMA_TIMEOUT_SECONDS": "30", "OLLAMA_CONTEXT_SIZE": "4096",
    "DUPLICATE_REVIEW": "0.65", "DUPLICATE_HIGH": "0.85",
    "WORLD_ID": "enterprise_v1", "RULES_PATH": "rules.md",
    "ARENA_DB_HOST": "localhost", "ARENA_DB_PORT": "5432", "ARENA_DB_NAME": "arena", "ARENA_DB_USER": "u",
    "CATALOG_DB_HOST": "localhost", "CATALOG_DB_PORT": "5432", "CATALOG_DB_NAME": "ent_db", "CATALOG_DB_USER": "u",
    "ENTERPRISE_DB_NAME": "ent_db",
}

_RULES_MD = """# Rules
## 1. Phạm vi
Giới hạn sinh đề.

## 2. Phân loại độ khó
**Easy:** Lọc trực tiếp một bảng.

**Medium:** Kết hợp 2-3 bước suy luận.

**Hard:** Chuỗi biến đổi nhiều tầng.

**Độ khó được đánh giá theo lời giải đơn giản hợp lý nhất.**

## 3. Ma trận kỹ năng
| Mã | Tên | Easy | Medium | Hard |
| --- | --- | --- | --- | --- |
| S1 | Basic Select | 5 | 0 | 0 |
| S2 | Joins | 2 | 4 | 0 |
| S3 | Aggregation | 0 | 4 | 2 |
| S4 | Subquery | 0 | 3 | 2 |
| S5 | Window & CTE | 0 | 2 | 3 |
| S6 | Recursive | 0 | 0 | 3 |

**Quy tắc phân loại:**
- S1: Chọn lọc cơ bản.
- S2: Kết nối bảng.

## 5. Quy tắc chất lượng
### 5.1. Rõ ràng
Đề bài phải tường minh cột đầu ra.
"""

_FKS = [{"table_name": "employees", "columns": ["department_id"], "referenced_table": "departments", "referenced_columns": ["department_id"]}]
_WORLD = {
    "world_id": "enterprise_v1", "dialect": "postgresql", "database_name": "ent_db",
    "fk_relations": _FKS, "allowed_sql_features": ["CTE", "WINDOW"],
    "business_rules": {
        "precedence": "doc", "alignment_notes": "ok",
        "rules": [{"code": "BR1", "title_from_document": "Quy tắc nhân sự", "dataset_v1_validator_excerpt": "Bảng employees gắn với departments."}],
    },
    "schema_description": {"tables": [
        {
            "table": "employees", "primary_key": ["employee_id"], "constraints": [{"kind": "c", "definition": "CHECK (employee_id > 0)"}],
            "columns": [
                {"name": "employee_id", "postgres_type": "integer", "nullable": False},
                {"name": "department_id", "postgres_type": "integer", "nullable": True},
                {"name": "full_name", "postgres_type": "text", "nullable": False},
            ],
        },
        {
            "table": "departments", "primary_key": ["department_id"], "constraints": [],
            "columns": [
                {"name": "department_id", "postgres_type": "integer", "nullable": False},
                {"name": "department_name", "postgres_type": "text", "nullable": False},
            ],
        },
    ]},
}
_SKILLS = [{"skill_id": f"S{i}", "name": f"Skill {i}"} for i in range(1, 7)]
_SOURCES = [
    {
        "question_id": f"ENT-{i:03d}", "difficulty": "easy", "primary_skill_group": "S1" if i < 4 else "S2",
        "primary_business_domain": "Human Resources", "title": f"Câu nguồn {i}",
        "question": f"Nội dung câu nguồn số {i} khác biệt hoàn toàn",
        "metadata": (
            {"tables_used": ["employees"], "business_goal": "mục tiêu trùng" if i in (1, 2) else f"mục tiêu {i}",
             "output_grain": "employee", "logic_signature": {"transformation": "filter", "extra": "ignored"}}
            if i < 5 else {}
        ),
    }
    for i in range(1, 7)
]


def _cfg(overrides: dict | None = None) -> dict:
    with patch.object(arena, "dotenv_values", return_value={}), patch.dict(arena.os.environ, {**_VALID_ENV, **(overrides or {})}, clear=True):
        return arena.load_config()


def _draft_columns(bad_jsonb: bool = False, extra_notnull: bool = False) -> list[dict]:
    json_fields = {"skills", "traps", "parent_ids", "schema_context", "validation_report"}
    cols = [
        {
            "column_name": name,
            "udt_name": ("text" if bad_jsonb else "jsonb") if name in json_fields else ("int4" if bad_jsonb and name == "schema_text" else "text"),
            "is_nullable": "YES",
            "column_default": None,
            "is_identity": "NO",
        }
        for name in arena.DRAFT_FIELDS
    ]
    if extra_notnull:
        cols.append({"column_name": "must_fill", "udt_name": "text", "is_nullable": "NO", "column_default": None, "is_identity": "NO"})
    return cols


class _QueueConn:
    def __init__(self, responses: list): self._responses = list(responses)
    def __enter__(self): return self
    def __exit__(self, *exc): return False
    def execute(self, _sql, _params=None):
        val = self._responses.pop(0)
        res = MagicMock()
        res.fetchone.return_value = val
        res.fetchall.return_value = val
        return res


def test_load_config_connect_and_read_rules_validations(tmp_path: Path):
    cfg = _cfg()
    assert cfg["DUPLICATE_REVIEW"] == 0.65

    for bad_env, match in (
        ({"AI_PROVIDER": "openai"}, "AI_PROVIDER"),
        ({"STATEMENT_TIMEOUT_MS": "0"}, "STATEMENT_TIMEOUT_MS"),
        ({"DUPLICATE_REVIEW": "0.9", "DUPLICATE_HIGH": "0.7"}, "Nguong duplicate"),
        ({"OLLAMA_HOST": "ftp://bad"}, "MODEL_NAME/OLLAMA_HOST"),
    ):
        with pytest.raises(ValueError, match=match):
            _cfg(bad_env)

    with patch.object(arena.psycopg, "connect", return_value="conn") as mock_pg:
        assert arena.connect(cfg, "ARENA", readonly=True) == "conn"
        assert "default_transaction_read_only=on" in mock_pg.call_args.kwargs["options"]
        arena.connect(cfg, "ARENA", readonly=False)
        assert "default_transaction_read_only=on" not in mock_pg.call_args.kwargs["options"]

    with patch.object(arena, "ROOT", tmp_path):
        with pytest.raises(ValueError, match="Khong tim thay Rules"):
            arena.read_rules(cfg)
        rules_file = tmp_path / "rules.md"
        rules_file.write_text(_RULES_MD, encoding="utf-8")
        rules = arena.read_rules(cfg)
        assert len(rules["skills"]) == 6 and len(rules["quota_matrix"]) == 6

        for target, replacement, err in (
            ("**Easy:**", "Easy:", "thieu dinh nghia Easy"),
            ("| S6 | Recursive | 0 | 0 | 3 |", "", "ma tran ky nang"),
            ("## 5. Quy tắc chất lượng", "## 9. Khác", "S1-S6 hoac quy tac chat luong"),
            ("**Độ khó được đánh giá", "Độ khó", "loi giai don gian"),
        ):
            rules_file.write_text(_RULES_MD.replace(target, replacement), encoding="utf-8")
            with pytest.raises(ValueError, match=err):
                arena.read_rules(cfg)


def test_inspect_database_detects_schema_mismatches_and_draft_blockers(tmp_path: Path):
    (tmp_path / "rules.md").write_text(_RULES_MD, encoding="utf-8")
    with patch.object(arena, "ROOT", tmp_path):
        cfg = _cfg()
        rules = arena.read_rules(cfg)

    live_cols = [
        {"relname": "departments", "attname": "department_id", "type": "integer"},
        {"relname": "departments", "attname": "department_name", "type": "text"},
        {"relname": "employees", "attname": "employee_id", "type": "integer"},
        {"relname": "employees", "attname": "department_id", "type": "integer"},
        {"relname": "employees", "attname": "full_name", "type": "text"},
    ]
    arena_ok = [_WORLD, _SKILLS, _SOURCES, _draft_columns(), [], [], [{"draft_id": 1, "question": "Q", "validation_report": None}]]
    with patch.object(arena, "connect", side_effect=[_QueueConn(arena_ok), _QueueConn([live_cols])]):
        data = arena.inspect_database(cfg, rules)
        assert data["blockers"] == [] and len(arena.corpus_from(data)) == 7

    # Kiểm tra toàn bộ nhánh gom blockers (thiếu cột, sai kiểu, CHECK compare_mode lạ, trigger bật)
    blocker_arena = [
        _WORLD,
        _SKILLS,
        _SOURCES,
        _draft_columns(bad_jsonb=True, extra_notnull=True)[1:],
        [{"definition": "CHECK (compare_mode = 'strict')"}],
        [{"tgname": "trg_audit"}],
        [],
    ]
    with patch.object(arena, "connect", side_effect=[_QueueConn(blocker_arena), _QueueConn([live_cols])]):
        blocked = arena.inspect_database(cfg, rules)
        assert len(blocked["blockers"]) >= 5

    # Các lỗi fail-fast trong inspect_database
    for seq, cfg_override, err in (
        ([[None]], {}, "Core world"),
        ([[_WORLD, []]], {}, "Core skills"),
        ([[_WORLD, _SKILLS, []]], {}, "cau nguon"),
        ([[_WORLD, _SKILLS, _SOURCES, _draft_columns(), [], [], []]], {"ENTERPRISE_DB_NAME": "other"}, "database_name"),
        ([[_WORLD, _SKILLS, _SOURCES, _draft_columns(), [], [], []], [[]]], {}, "Schema Enterprise thuc te lech"),
    ):
        conns = [_QueueConn(r) for r in seq]
        with patch.object(arena, "connect", side_effect=conns):
            with pytest.raises(ValueError, match=err):
                arena.inspect_database({**cfg, **cfg_override}, rules)


def test_prompt_input_context_prompt_normalization_and_feedback(tmp_path: Path):
    (tmp_path / "rules.md").write_text(_RULES_MD, encoding="utf-8")
    with patch.object(arena, "ROOT", tmp_path):
        rules = arena.read_rules(_cfg())

    schema = {
        "employees": {"employee_id": "integer", "department_id": "integer", "full_name": "text"},
        "departments": {"department_id": "integer", "department_name": "text"},
    }
    data = {"world": _WORLD, "skills": _SKILLS, "sources": _SOURCES, "drafts": [], "schema": schema}

    # Nhập sai rồi nhập đúng + ẩn kỹ năng không khả thi + xác nhận Y / hủy N
    answers = iter(["abc", "0", "1", "9", "1", "1", "1", "ghost_tbl", "employees", "ưu tiên NULL", "y"])
    req = arena.prompt_input(data, input_fn=lambda _p: next(answers), print_fn=lambda _m: None, feasible=arena.feasible_pairs(rules))
    assert req is not None and req["preferred_tables"] == ["employees"]

    cancel_ans = iter(["1", "1", "1", "1", "", "", "n"])
    assert arena.prompt_input(data, input_fn=lambda _p: next(cancel_ans), print_fn=lambda _m: None) is None

    no_skill_ans = iter(["1", "1"])
    with pytest.raises(ValueError, match="Khong co ky nang hop le"):
        arena.prompt_input(data, input_fn=lambda _p: next(no_skill_ans), print_fn=lambda _m: None, feasible={"S1": set()})

    assert arena.select_tables(data, req, 0) == ["departments", "employees"]
    with pytest.raises(ValueError, match="can it nhat 5"):
        arena.select_references({**data, "sources": _SOURCES[:2]}, req, ["employees"], 0)

    ctx, tables, refs = arena.build_context(data, rules, req, 0)
    assert len(refs) == 5 and ctx["metadata_limitations"]
    prompt_text = arena.build_prompt(ctx, ["Lỗi thử nghiệm"])
    assert "PREVIOUS ATTEMPT FAILED" in prompt_text and "S1 uses only one physical table" in prompt_text

    # normalize_candidate tự động chèn cột FK còn thiếu vào required_columns
    non_dict, meta0 = arena.normalize_candidate("bad", schema, refs, tables, _FKS)
    assert non_dict == "bad" and meta0 == {}
    raw_cand = {
        "tables_used": ["employees", "departments"],
        "required_columns": {"employees": ["full_name"], "departments": ["department_name"]},
        "join_relations": [_FKS[0], {"table_name": "ghost"}],
    }
    norm_cand, note = arena.normalize_candidate(raw_cand, schema, refs, tables, _FKS)
    assert "department_id" in norm_cand["required_columns"]["employees"]
    assert "required_columns_join_keys" in note["set_by_code"]

    assert arena.focus_columns({}, 0) == []
    fb = arena.build_feedback(["err"], {**req, "context_tables": tables, "context_group": ctx["world_schema"]["context_group"]}, ctx, ["goal1"], 1)
    assert any("Suggested new focus columns" in line for line in fb)


def test_ollama_request_generate_and_check_ollama_error_paths():
    cfg = _cfg()

    class _FakeHTTPResp:
        def __init__(self, text: str):
            self._buf = io.BytesIO(text.encode("utf-8"))

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self, *args):
            return self._buf.read(*args)

    with patch.object(arena.urllib.request, "urlopen", return_value=_FakeHTTPResp('{"ok": true}')):
        assert arena.ollama_request(cfg, "/api/tags", {"a": 1}) == {"ok": True}

    http_err = urllib.error.HTTPError("http://localhost/api", 500, "err", None, io.BytesIO(b"boom"))
    try:
        with patch.object(arena.urllib.request, "urlopen", side_effect=http_err):
            with pytest.raises(ValueError, match="Ollama HTTP 500"):
                arena.ollama_request(cfg, "/api/tags")
    finally:
        http_err.close()

    with patch.object(arena.urllib.request, "urlopen", side_effect=TimeoutError("tle")):
        with pytest.raises(ValueError, match="timeout"):
            arena.ollama_request(cfg, "/api/tags")

    with patch.object(arena.urllib.request, "urlopen", return_value=_FakeHTTPResp("not-json")):
        with pytest.raises(ValueError, match="JSON khong hop le"):
            arena.ollama_request(cfg, "/api/tags")

    with patch.object(arena.urllib.request, "urlopen", return_value=_FakeHTTPResp('{"error": "bad model"}')):
        with pytest.raises(ValueError, match="Loi Ollama"):
            arena.ollama_request(cfg, "/api/tags")

    for bad_res, match in (
        ({"done": False, "response": "{}"}, "gioi han token"),
        ({"done": True, "prompt_eval_count": 4000, "response": "{}"}, "cua so model"),
        ({"done": True, "response": "{bad"}, "JSON hop le"),
        ({"done": True, "response": "[1, 2]"}, "JSON object"),
    ):
        with patch.object(arena, "ollama_request", return_value=bad_res):
            with pytest.raises(ValueError, match=match):
                arena.generate(cfg, "prompt")

    with patch.object(arena, "ollama_request", return_value={"done": True, "response": '{"a": 1}', "eval_count": 12}):
        gen_out = arena.generate(cfg, "prompt", smoke=False)
        assert gen_out["a"] == 1 and gen_out["_generation_metrics"]["eval_count"] == 12

    with patch.object(arena, "ollama_request", side_effect=[{"models": [{"name": "llama3:latest"}]}, {"done": True, "response": '{"ok": false}'}]):
        with pytest.raises(ValueError, match="smoke khong dat"):
            arena.check_ollama(cfg)

    with patch.object(arena, "ollama_request", side_effect=[{"models": [{"name": "llama3:latest"}]}, {"done": True, "response": '{"ok": true}'}]):
        assert arena.check_ollama(cfg)["available"] is True


def test_fingerprint_insert_output_run_session_and_cli_main(tmp_path: Path):
    (tmp_path / "rules.md").write_text(_RULES_MD, encoding="utf-8")
    cfg = _cfg()
    with patch.object(arena, "ROOT", tmp_path):
        rules = arena.read_rules(cfg)

    schema = {"employees": {"employee_id": "integer", "department_id": "integer", "full_name": "text"}, "departments": {"department_id": "integer", "department_name": "text"}}
    data = {"world": _WORLD, "skills": _SKILLS, "sources": _SOURCES, "drafts": [], "schema": schema, "blockers": []}

    arena_fp = _QueueConn([{"count": 1, "hash": "h"}] * 4)
    cat_fp = _QueueConn([{"count": 2, "hash": "h1"}, {"count": 3, "hash": "h2"}, [{"relname": "employees"}], []])
    with patch.object(arena, "connect", side_effect=[arena_fp, cat_fp]):
        fp = arena.fingerprint(cfg, data)
        assert fp["enterprise_catalog"] and len(fp["core"]) == 4

    with patch.object(arena, "HERE", tmp_path):
        out1 = arena.create_output()
        out2 = arena.create_output()
        assert out1 != out2
        arena.checkpoint(out1, {"ok": 1})
        assert json.loads(out1.read_text(encoding="utf-8")) == {"ok": 1}
        with patch.object(Path, "open", side_effect=FileExistsError):
            with pytest.raises(ValueError, match="ten output rieng"):
                arena.create_output()

    req = {"count": 1, "difficulty": "easy", "skill": "S1", "domain": "Human Resources", "preferred_tables": [], "extra": "", "allowed_domains": ["Human Resources"], "allowed_skills": [s["skill_id"] for s in _SKILLS]}
    valid_cand = {
        "title": "Danh sách nhân viên", "question": "Liệt kê họ tên nhân viên theo mã tăng dần.",
        "difficulty": "easy", "primary_skill_group": "S1", "skills": ["S1"],
        "business_domain": "Human Resources", "business_goal": "Xem danh sách nhân sự", "difficulty_reason": "Một bảng",
        "tables_used": ["employees"], "required_columns": {"employees": ["employee_id", "full_name"]},
        "table_roles": {"employees": "Bảng nhân sự"}, "join_relations": [], "output_columns": ["employee_id", "full_name"],
        "logic_signature": {"output_grain": "emp", "analysis_goal": "list", "filter_pattern": "none", "aggregation_pattern": "none"},
    }
    bad_cand = {**valid_cand, "difficulty": "hard", "business_goal": "Mục tiêu sai"}

    # 1) Lần đầu fail basic, lần retry pass và lưu Draft thành công
    insert_conn = _QueueConn([{"draft_id": 42}])
    with patch.object(arena, "fingerprint", return_value={"v": 1}), \
         patch.object(arena, "generate", side_effect=[bad_cand, valid_cand]), \
         patch.object(arena, "inspect_database", return_value=data), \
         patch.object(arena, "connect", return_value=insert_conn), \
         patch("builtins.print"):
        sess_ok = arena.run_session(cfg, data, rules, req, out1, dry_run=False)
        assert sess_ok["status"] == "completed" and sess_ok["saved_count"] == 1

    # 1b) Lỗi generate ValueError rồi retry gặp lỗi INSERT psycopg.Error -> dừng an toàn (partial)
    with patch.object(arena, "fingerprint", return_value={"v": 1}), \
         patch.object(arena, "generate", side_effect=[ValueError("bad json"), valid_cand]), \
         patch.object(arena, "inspect_database", return_value=data), \
         patch.object(arena, "insert_draft", side_effect=psycopg.OperationalError("conn drop")), \
         patch("builtins.print"):
        sess_part = arena.run_session(cfg, data, rules, req, out1, dry_run=False)
        assert sess_part["status"] == "partial" and len(sess_part["failures"]) == 1

    # 2) Nhánh KeyboardInterrupt + lệch fingerprint sau phiên chạy
    with patch.object(arena, "fingerprint", side_effect=[{"v": 1}, {"v": 2}]), \
         patch.object(arena, "generate", side_effect=KeyboardInterrupt), \
         patch("builtins.print"):
        sess_int = arena.run_session(cfg, data, rules, req, out1, dry_run=True)
        assert sess_int["status"] == "protected_data_changed_requires_investigation"

    # 3) Nhánh lỗi không mong đợi + lỗi chụp fingerprint lúc kết thúc
    with patch.object(arena, "fingerprint", side_effect=[{"v": 1}, psycopg.OperationalError("db down")]), \
         patch.object(arena, "generate", side_effect=RuntimeError("boom")), \
         patch("builtins.print"):
        sess_err = arena.run_session(cfg, data, rules, req, out1, dry_run=True)
        assert sess_err["status"] == "error" and "fingerprint_error" in sess_err

    # 4) Kiểm tra CLI main() với --check, blockers, hủy nhập liệu, --dry-run và KeyboardInterrupt
    with patch.object(arena, "load_config", return_value=cfg), \
         patch.object(arena, "read_rules", return_value=rules), \
         patch.object(arena, "check_ollama", return_value={"available": True}), \
         patch.object(arena, "HERE", tmp_path), \
         patch("builtins.print"):
        with patch.object(arena, "inspect_database", return_value=data):
            assert arena.main(["--check"]) == 0
            with patch.object(arena, "prompt_input", return_value=None):
                assert arena.main([]) == 0
            with patch.object(arena, "prompt_input", return_value=req), \
                 patch.object(arena, "run_session", return_value={"status": "completed"}):
                assert arena.main(["--dry-run"]) == 0
            with patch.object(arena, "prompt_input", side_effect=KeyboardInterrupt):
                assert arena.main([]) == 1
        with patch.object(arena, "inspect_database", return_value={**data, "blockers": ["thiếu cột"]}):
            assert arena.main([]) == 1
        with patch.object(arena, "inspect_database", return_value={**data, "sources": _SOURCES[:2]}), \
             patch.object(arena, "prompt_input", return_value=req):
            assert arena.main([]) == 1
