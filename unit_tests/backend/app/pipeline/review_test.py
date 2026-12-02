"""Unit tests cho `backend/app/pipeline/review.py` (chuyển đổi dòng engine, tạo log kiểm định & commit theo fencing token)."""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.pipeline import review as pr
from app.pipeline.leases import LeaseLost


@contextmanager
def _fake_begin():
    yield object()


def test_engine_row_and_log_rows_map_skills_and_stage_scores():
    draft = {
        "draft_id": 12,
        "question": "Liệt kê nhân viên",
        "difficulty": 2,
        "skill_ids": [1, 3, 999],
        "blueprint": {"source_question_ids": [5]},
        "schema_context": {"tables": []},
        "validation_report": {},
        "schema_text": "employees(...)",
    }
    row = pr.engine_row(draft, {"skill_code": {1: "S1", 3: "S3"}})
    assert row["difficulty"] == "medium"
    assert row["skills"] == ["S1", "S3"]
    assert row["parent_ids"] == [5]

    result = {
        "status": "needs_human",
        "mode": "unordered",
        "reasons": ["consensus_disagreement"],
        "notes": [],
        "testcases": [],
        "stages": {
            "pre": {"passed": True, "reasons": []},
            "solve": {"passed": False, "k": 3, "valid": 2},
            "repair": {"attempted": 1, "approved_after_repair": False},
        },
    }
    logs = pr.log_rows({"REVIEW_MODELS": ["gpt-5.6-sol"]}, result, [SimpleNamespace(ref="enterprise/base", version="1")], [])
    stages = [lg[0] for lg in logs]
    assert stages == ["code_check", "solve", "code_check", "decision"]
    solve_score = logs[1][2]
    assert solve_score == 66.67


def test_commit_result_enforces_fencing_token_and_promotes_only_when_approved():
    draft = {"draft_id": 21, "locked_by": "w-1", "review_lease_version": 4}
    cfg = {"REVIEW_MODELS": ["gpt-5.6-sol"]}

    # Mất lease (UPDATE trả về 0 dòng) -> ném LeaseLost ngay, không ghi review_logs hay promote
    res_nh = {"status": "needs_human", "reasons": ["low_consensus"], "mode": "unordered", "testcases": []}
    with patch.object(pr, "begin", _fake_begin), patch.object(pr, "ex", return_value=0):
        with pytest.raises(LeaseLost, match="draft 21"):
            pr.commit_result(draft, cfg, res_nh, [], 1, "w-1")

    # Trạng thái needs_human -> commit thành công nhưng KHÔNG gọi promotion.promote
    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "ex", return_value=1),
        patch.object(pr, "q1", return_value={"r": 1}),
        patch.object(pr, "write_review_records"),
        patch.object(pr.promotion, "promote") as mock_promote,
    ):
        out_nh = pr.commit_result(draft, cfg, res_nh, [], 1, "w-1")
        assert out_nh == {"status": "needs_human", "question_id": None}
        mock_promote.assert_not_called()

    # Trạng thái approved -> gọi promotion.promote trong cùng transaction
    res_app = {
        "status": "approved",
        "reasons": [],
        "mode": "ordered",
        "reference_sql": "SELECT employee_id FROM employees ORDER BY employee_id",
        "testcases": [{"dataset_ref": "enterprise/base"}],
    }
    with (
        patch.object(pr, "begin", _fake_begin),
        patch.object(pr, "ex", return_value=1),
        patch.object(pr, "q1", return_value={"r": 1}),
        patch.object(pr, "write_review_records"),
        patch.object(pr.promotion, "promote", return_value=305) as mock_promote,
    ):
        out_app = pr.commit_result(draft, cfg, res_app, [], 1, "w-1")
        assert out_app == {"status": "approved", "question_id": 305}
        mock_promote.assert_called_once()
