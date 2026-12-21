"""SQLAlchemy 2.x engine + helper truy vấn (SQL tường minh, trả về dict)."""
from contextlib import contextmanager
from functools import lru_cache
from typing import Any, Iterator

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.engine import Engine

from .config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True, pool_size=10, max_overflow=10, future=True)


def reset_engine() -> None:
    get_engine.cache_clear()


@contextmanager
def begin() -> Iterator[Connection]:
    """Transaction ngắn: commit khi thoát bình thường, rollback khi lỗi."""
    with get_engine().begin() as conn:
        yield conn


def get_conn() -> Iterator[Connection]:
    """FastAPI dependency: một transaction cho mỗi request."""
    with get_engine().begin() as conn:
        yield conn


def q(conn: Connection, sql: str, /, **params: Any) -> list[dict]:
    return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]


def q1(conn: Connection, sql: str, /, **params: Any) -> dict | None:
    row = conn.execute(text(sql), params).mappings().first()
    return dict(row) if row else None


def ex(conn: Connection, sql: str, /, **params: Any) -> int:
    return conn.execute(text(sql), params).rowcount


def table_exists(conn: Connection, qualified: str) -> bool:
    return bool(conn.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": qualified}).scalar())


FEEDBACK_SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS live.question_votes (
  question_id int         NOT NULL REFERENCES live.questions (question_id) ON DELETE CASCADE,
  user_id     int         NOT NULL REFERENCES live.users (user_id) ON DELETE CASCADE,
  vote        smallint    NOT NULL CHECK (vote IN (1, -1)),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (question_id, user_id)
);
CREATE TABLE IF NOT EXISTS live.question_reports (
  report_id   serial      PRIMARY KEY,
  question_id int         NOT NULL REFERENCES live.questions (question_id) ON DELETE CASCADE,
  user_id     int         NOT NULL REFERENCES live.users (user_id) ON DELETE CASCADE,
  reason_type varchar(40) NOT NULL CHECK (reason_type IN (
    'ambiguous_prompt', 'wrong_difficulty', 'wrong_answer_or_testcase', 'typo_or_column_name', 'other'
  )),
  comment     text        NOT NULL,
  status      varchar(20) NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
  admin_note  text,
  resolved_by int         REFERENCES live.users (user_id) ON DELETE SET NULL,
  resolved_at timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_question_reports_one_open_per_user
  ON live.question_reports (question_id, user_id) WHERE status = 'open';
CREATE INDEX IF NOT EXISTS idx_question_reports_question_status
  ON live.question_reports (question_id, status);
"""

COMMENTS_SCHEMA_DDL = """
CREATE TABLE IF NOT EXISTS live.question_comments (
  comment_id        serial      PRIMARY KEY,
  question_id       int         NOT NULL REFERENCES live.questions (question_id) ON DELETE CASCADE,
  user_id           int         NOT NULL REFERENCES live.users (user_id) ON DELETE CASCADE,
  parent_comment_id int         REFERENCES live.question_comments (comment_id) ON DELETE CASCADE,
  content           text        NOT NULL CHECK (char_length(btrim(content)) BETWEEN 2 AND 2000),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_question_comments_question_created
  ON live.question_comments (question_id, created_at);
CREATE INDEX IF NOT EXISTS idx_question_comments_parent
  ON live.question_comments (parent_comment_id);
"""


def ensure_runtime_schema() -> None:
    """Đảm bảo các bảng & ràng buộc mới (0004_question_groups, 0005_admin_override) luôn tồn tại kể cả khi dev chạy uvicorn trực tiếp chưa qua alembic."""
    with begin() as conn:
        if not table_exists(conn, "live.weekly_sets") or not table_exists(conn, "live.questions"):
            return
        if not table_exists(conn, "live.question_groups"):
            conn.exec_driver_sql(
                """
                CREATE TABLE IF NOT EXISTS live.question_groups (
                  group_id         serial PRIMARY KEY,
                  name             varchar(120) NOT NULL,
                  description      text,
                  status           varchar(20)  NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'archived')),
                  published_set_id int          REFERENCES live.weekly_sets (set_id) ON DELETE SET NULL,
                  created_by       int          REFERENCES live.users (user_id) ON DELETE SET NULL,
                  created_at       timestamptz  NOT NULL DEFAULT now(),
                  published_at     timestamptz
                );
                """
            )
        if not table_exists(conn, "live.question_group_items"):
            conn.exec_driver_sql(
                """
                CREATE TABLE IF NOT EXISTS live.question_group_items (
                  group_id    int      NOT NULL REFERENCES live.question_groups (group_id) ON DELETE CASCADE,
                  question_id int      NOT NULL REFERENCES live.questions (question_id) ON DELETE CASCADE,
                  position    smallint NOT NULL,
                  PRIMARY KEY (group_id, question_id),
                  UNIQUE (group_id, position)
                );
                """
            )
        conn.exec_driver_sql(FEEDBACK_SCHEMA_DDL)
        conn.exec_driver_sql(COMMENTS_SCHEMA_DDL)
        # Cho phép mở đồng thời nhiều bộ đề tuần (Admin tùy chọn mở/đóng từng bộ hoặc tất cả)
        conn.exec_driver_sql("DROP INDEX IF EXISTS live.weekly_sets_one_published_idx")
        # Tự động đồng bộ các câu còn 'archived' thuộc bộ đề đang 'published' về 'ready' để số lượng Admin & Học viên luôn khớp 100%
        conn.exec_driver_sql(
            """UPDATE live.questions SET status = 'ready', archived_at = NULL
               WHERE status = 'archived'
                 AND question_id IN (
                   SELECT wsi.question_id
                   FROM live.weekly_set_items wsi
                   JOIN live.weekly_sets ws USING (set_id)
                   WHERE ws.status = 'published' AND NOT wsi.is_voided
                 )"""
        )
        # Tự động dọn các câu đã retired/voided còn sót trên kệ Làm bài và đồng bộ trạng thái rejected tại Duyệt đề
        stale_sets = [
            r["set_id"]
            for r in q(
                conn,
                """SELECT DISTINCT wsi.set_id
                   FROM live.weekly_set_items wsi
                   JOIN live.weekly_sets ws USING (set_id)
                   JOIN live.questions qq USING (question_id)
                   WHERE ws.status IN ('draft', 'published') AND (wsi.is_voided OR qq.status = 'retired')""",
            )
        ]
        if stale_sets:
            ex(
                conn,
                """INSERT INTO live.audit_logs (actor_id, action, entity_type, entity_id, detail)
                   SELECT NULL, 'question.retire', 'question', wsi.question_id::text,
                          jsonb_build_object('weekly_effect', 'removed_from_published_set', 'via', 'startup_self_heal')
                   FROM live.weekly_set_items wsi
                   JOIN live.weekly_sets ws USING (set_id)
                   JOIN live.questions qq USING (question_id)
                   WHERE ws.status = 'published' AND (wsi.is_voided OR qq.status = 'retired')""",
            )
            ex(
                conn,
                """DELETE FROM live.weekly_set_items wsi
                   USING live.weekly_sets ws, live.questions qq
                   WHERE wsi.set_id = ws.set_id AND wsi.question_id = qq.question_id
                     AND ws.status IN ('draft', 'published') AND (wsi.is_voided OR qq.status = 'retired')""",
            )
            for sid in stale_sets:
                ex(conn, "UPDATE live.weekly_set_items SET position = position + 1000 WHERE set_id = :s", s=sid)
                ex(
                    conn,
                    """UPDATE live.weekly_set_items i SET position = n.rn
                       FROM (SELECT question_id, row_number() OVER (ORDER BY position) AS rn FROM live.weekly_set_items WHERE set_id = :s) n
                       WHERE i.set_id = :s AND i.question_id = n.question_id""",
                    s=sid,
                )
        if table_exists(conn, "draft.question_drafts"):
            ex(
                conn,
                """UPDATE draft.question_drafts d
                   SET status = 'rejected',
                       status_reason = COALESCE(qq.retire_reason, 'Đã loại bỏ khỏi ngân hàng đề'),
                       locked_by = NULL,
                       review_lease_expires_at = NULL,
                       updated_at = now()
                   FROM live.questions qq
                   WHERE qq.source_draft_id = d.draft_id
                     AND qq.status = 'retired'
                     AND d.status = 'approved'""",
            )
        if table_exists(conn, "core.system_settings"):
            from .services import settings_registry

            settings_registry.ensure_defaults(conn)
        if table_exists(conn, "live.admin_overrides"):
            has_return = conn.execute(
                text(
                    """SELECT 1 FROM pg_constraint
                       WHERE conname = 'admin_overrides_action_check'
                         AND pg_get_constraintdef(oid) LIKE '%return_needs_human%'"""
                )
            ).scalar()
            if not has_return:
                conn.exec_driver_sql("ALTER TABLE live.admin_overrides DROP CONSTRAINT IF EXISTS admin_overrides_action_check")
                conn.exec_driver_sql(
                    """ALTER TABLE live.admin_overrides
                       ADD CONSTRAINT admin_overrides_action_check
                       CHECK (action IN ('approve', 'reject', 'retire', 'restore', 'return_needs_human'))"""
                )
        # Đồng bộ idempotent yêu cầu sắp xếp (ORDER BY) cho các câu hỏi hiện có trong DB
        from .services.order_spec import sync_question_order_contract

        q_rows = q(
            conn,
            """SELECT qq.question_id, qq.question, qq.reference_sql, qq.compare_mode,
                      (SELECT tc.expected_result->'columns'
                       FROM live.test_cases tc
                       WHERE tc.question_id = qq.question_id
                       ORDER BY tc.test_id ASC LIMIT 1) AS cols
               FROM live.questions qq
               WHERE qq.reference_sql IS NOT NULL""",
        )
        for qr in q_rows:
            out_cols = list(qr["cols"]) if isinstance(qr.get("cols"), list) else []
            new_q, new_mode = sync_question_order_contract(
                qr["question"] or "",
                qr["reference_sql"],
                qr["compare_mode"],
                out_cols,
            )
            if new_q != qr["question"] or new_mode != qr["compare_mode"]:
                ex(
                    conn,
                    "UPDATE live.questions SET question=:qt, compare_mode=:cm WHERE question_id=:qid",
                    qt=new_q,
                    cm=new_mode,
                    qid=qr["question_id"],
                )
                ex(
                    conn,
                    """UPDATE live.test_cases
                       SET expected_result = jsonb_set(expected_result, '{compare_mode}', to_jsonb(CAST(:cm AS text)), true)
                       WHERE question_id=:qid""",
                    cm=new_mode,
                    qid=qr["question_id"],
                )
        if table_exists(conn, "draft.question_drafts"):
            d_rows = q(
                conn,
                """SELECT draft_id, question, reference_sql, compare_mode
                   FROM draft.question_drafts
                   WHERE reference_sql IS NOT NULL AND status <> 'reviewing'""",
            )
            for dr in d_rows:
                new_dq, new_dmode = sync_question_order_contract(
                    dr["question"] or "",
                    dr["reference_sql"],
                    dr["compare_mode"],
                )
                if new_dq != dr["question"] or new_dmode != dr["compare_mode"]:
                    ex(
                        conn,
                        "UPDATE draft.question_drafts SET question=:qt, compare_mode=:cm WHERE draft_id=:did AND status <> 'reviewing'",
                        qt=new_dq,
                        cm=new_dmode,
                        did=dr["draft_id"],
                    )
