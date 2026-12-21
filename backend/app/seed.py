"""Nạp dữ liệu khởi tạo thực tế (world Enterprise, 6 kỹ năng S1–S6, 50 đề nguồn & dữ liệu vận hành thực thi trực tiếp trên PostgreSQL 17)."""
import hashlib
import json
import os
from datetime import date, timedelta

from sqlalchemy import Connection

from .config import get_settings
from .db import ex, q, q1
from .domain import DIFF_NUM
from .services import settings_registry


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False)


def seed_core(conn: Connection) -> dict:
    data = json.loads(get_settings().seed_path.read_text(encoding="utf-8"))
    w = data["worlds"][0]
    ex(conn, """INSERT INTO core.worlds (name, display_name, schema_description, fk_relations, business_rules, planted_traps,
                allowed_sql_features, dataset_ref, variant_count, dataset_version)
                VALUES (:n, :d, CAST(:sd AS jsonb), CAST(:fk AS jsonb), CAST(:br AS jsonb), CAST(:pt AS jsonb), CAST(:al AS jsonb),
                        'enterprise', 0, 1) ON CONFLICT (name) DO NOTHING""",
       n=w["world_id"], d=w["name"], sd=_j(w["schema_description"]), fk=_j(w["fk_relations"]),
       br=_j(w["business_rules"]), pt=_j(w["planted_traps"]), al=_j(w["allowed_sql_features"]))
    world_pk = q1(conn, "SELECT world_id FROM core.worlds WHERE name=:n", n=w["world_id"])["world_id"]
    for s in data["skills"]:
        ex(conn, """INSERT INTO core.skills (code, name, category, base_difficulty) VALUES (:c, :n, :cat, :bd)
                    ON CONFLICT (code) DO NOTHING""", c=s["skill_id"], n=s["name"], cat=s["category"], bd=DIFF_NUM[s["base_difficulty"]])
    skill_pk = {r["code"]: r["skill_id"] for r in conn.exec_driver_sql("SELECT code, skill_id FROM core.skills").mappings()}
    inserted = 0
    for s in data["source_questions"]:
        inserted += ex(conn, """INSERT INTO core.source_questions (code, world_id, title, question_text, reference_sql, difficulty,
                    primary_skill_id, primary_business_domain, skills, depth, metadata, validation)
                    VALUES (:c, :w, :t, :qt, :rsql, :d, :sk, :dom, CAST(:skills AS jsonb), :depth, CAST(:m AS jsonb), CAST(:v AS jsonb))
                    ON CONFLICT (code) DO NOTHING""",
                       c=s["question_id"], w=world_pk, t=s["title"], qt=s["question_text"], rsql=s["reference_sql"],
                       d=DIFF_NUM[s["difficulty"]], sk=skill_pk[s["primary_skill_group"]], dom=s["primary_business_domain"],
                       skills=_j(s["skills"]), depth=s["depth"], m=_j(s["metadata"]), v=_j(s["validation"]))
    settings_registry.ensure_defaults(conn)
    return {"world_id": world_pk, "skills": len(skill_pk), "source_questions_inserted": inserted}


def seed_demo_live(conn: Connection) -> dict:
    """Khởi tạo dữ liệu thực tế cho môi trường mới git clone (mọi truy vấn & test case đều thực thi thật trên enterprise_db)."""
    from .services import auth, promotion, submissions

    core_info = seed_core(conn)
    world_pk = core_info["world_id"]
    admin_role = q1(conn, "SELECT role_id FROM live.roles WHERE name='admin'")["role_id"]
    learner_role = q1(conn, "SELECT role_id FROM live.roles WHERE name='learner'")["role_id"]

    admin_uname = os.environ.get("SEED_ADMIN_USERNAME", "admin").strip() or "admin"
    admin_pwd = os.environ.get("SEED_ADMIN_PASSWORD", "admin123")
    admin_email = os.environ.get("SEED_ADMIN_EMAIL", "admin@ptit.edu.vn").strip()
    learner_uname = os.environ.get("SEED_LEARNER_USERNAME", "hocvien").strip() or "hocvien"
    learner_pwd = os.environ.get("SEED_LEARNER_PASSWORD", "hocvien123")
    learner_email = os.environ.get("SEED_LEARNER_EMAIL", "hocvien@stu.ptit.edu.vn").strip()

    seed_accounts = [
        (admin_role, admin_email, admin_uname, admin_pwd, "Quản trị viên Hệ thống (PTIT)", "Giảng viên phụ trách & Kiểm duyệt Ngân hàng đề SQL"),
        (learner_role, learner_email, learner_uname, learner_pwd, "Nguyễn Minh Khôi", "Sinh viên CNTT PTIT — Thực hành Cơ sở dữ liệu"),
        (learner_role, "nguyen.b22@stu.ptit.edu.vn", "nguyen_b22", "ptit2026", "Trần Bình Nguyên", "Sinh viên B22DCCN — Kỹ thuật Phần mềm"),
        (learner_role, "tuan.b22@stu.ptit.edu.vn", "tuan_b22", "ptit2026", "Lê Minh Tuấn", "Sinh viên B22DCCN — Hệ thống Thông tin"),
        (learner_role, "ha.b22@stu.ptit.edu.vn", "ha_b22", "ptit2026", "Nguyễn Thu Hà", "Sinh viên B22DCAT — An toàn Thông tin"),
    ]
    user_ids: dict[str, int] = {}
    for rid, email, uname, pwd, dname, bio in seed_accounts:
        found = q1(
            conn,
            "SELECT user_id, password_hash FROM live.users WHERE lower(email)=lower(:e) OR lower(username)=lower(:u) ORDER BY (lower(username)=lower(:u)) DESC LIMIT 1",
            e=email,
            u=uname,
        )
        if found:
            user_ids[uname] = found["user_id"]
            if not str(found.get("password_hash") or "").startswith("pbkdf2_sha256$"):
                ex(conn, "UPDATE live.users SET password_hash=:p WHERE user_id=:id", p=auth.hash_password(pwd), id=found["user_id"])
        else:
            r = q1(
                conn,
                """INSERT INTO live.users (role_id, email, username, password_hash, display_name, bio, status)
                   VALUES (:r, :e, :u, :p, :d, :b, 'active')
                   RETURNING user_id""",
                r=rid,
                e=email,
                u=uname,
                p=auth.hash_password(pwd),
                d=dname,
                b=bio,
            )
            user_ids[uname] = r["user_id"]

    # Thực thi thật 50 đề nguồn trên enterprise_db để tạo live.questions + live.test_cases chuẩn xác 100%
    existing_q = q1(conn, "SELECT count(*) AS n FROM live.questions")["n"]
    if existing_q == 0:
        srcs = conn.exec_driver_sql("SELECT * FROM core.source_questions ORDER BY source_id").mappings().all()
        for sq in srcs:
            meta = sq["metadata"] or {}
            tables = meta.get("tables_used") or []
            mode = "ordered" if meta.get("ordering_required", True) else "unordered"
            schema_txt = f"-- Bảng sử dụng: {', '.join(tables)}\n-- Mục tiêu: {meta.get('business_goal', '')}"
            res = submissions.execute_sandbox_sql(sq["reference_sql"])
            qrow = q1(
                conn,
                """INSERT INTO live.questions
                   (world_id, title, question, reference_sql, compare_mode, difficulty, skill_ids, tables_used, schema_text, status, is_source, pass_rate)
                   VALUES (:w, :t, :q, :sql, :m, :d, :sk, :tu, :st, 'ready', true, 0.0)
                   RETURNING question_id""",
                w=world_pk,
                t=sq["title"],
                q=sq["question_text"],
                sql=sq["reference_sql"],
                m=mode,
                d=sq["difficulty"],
                sk=[sq["primary_skill_id"]],
                tu=tables,
                st=schema_txt,
            )
            qid = qrow["question_id"]
            exp = {
                "columns": res.get("columns", []),
                "rows": res.get("rows", []),
                "row_count": res.get("row_count", 0),
                "compare_mode": mode,
            }
            ex(
                conn,
                """INSERT INTO live.test_cases (question_id, dataset_ref, dataset_version, type, expected_result, is_hidden)
                   VALUES (:q, 'enterprise/base', 1, 'standard', CAST(:e AS jsonb), false) ON CONFLICT DO NOTHING""",
                q=qid,
                e=_j(exp),
            )

    # Tạo bộ đề tuần đang mở từ ngân hàng câu hỏi thực tế nếu chưa có
    pub = q1(conn, "SELECT set_id FROM live.weekly_sets WHERE status='published'")
    if not pub:
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        ws = q1(
            conn,
            """INSERT INTO live.weekly_sets (title, week_start, status, published_at)
               VALUES ('Bộ đề Thực hành SQL Doanh nghiệp (PostgreSQL 17)', :ws, 'published', now())
               ON CONFLICT (week_start) DO UPDATE SET status='published', published_at=now()
               RETURNING set_id""",
            ws=monday,
        )
        set_id = ws["set_id"]
        q_easy = [r["question_id"] for r in conn.exec_driver_sql("SELECT question_id FROM live.questions WHERE difficulty=1 AND status='ready' ORDER BY question_id LIMIT 5").mappings()]
        q_med = [r["question_id"] for r in conn.exec_driver_sql("SELECT question_id FROM live.questions WHERE difficulty=2 AND status='ready' ORDER BY question_id LIMIT 10").mappings()]
        q_hard = [r["question_id"] for r in conn.exec_driver_sql("SELECT question_id FROM live.questions WHERE difficulty=3 AND status='ready' ORDER BY question_id LIMIT 5").mappings()]
        for pos, qid in enumerate(q_easy + q_med + q_hard, start=1):
            ex(
                conn,
                """INSERT INTO live.weekly_set_items (set_id, question_id, position, is_voided)
                   VALUES (:s, :q, :p, false) ON CONFLICT DO NOTHING""",
                s=set_id,
                q=qid,
                p=pos,
            )

    # Không tự seed sẵn generation_jobs hay question_drafts mẫu để đợt sinh đề & bản nháp đầu tiên luôn bắt đầu từ #1.

    # Khởi tạo lịch sử nộp bài bằng cách chấm thực thi thật trên enterprise_db (đo runtime_ms thực tế)
    if q1(conn, "SELECT count(*) AS n FROM live.submissions")["n"] == 0:
        pub_set = q1(conn, "SELECT set_id FROM live.weekly_sets WHERE status='published'")
        sid = pub_set["set_id"] if pub_set else None
        if sid:
            qs = q(
                conn,
                """SELECT q.question_id, q.reference_sql
                   FROM live.weekly_set_items wsi
                   JOIN live.questions q USING (question_id)
                   WHERE wsi.set_id = :s
                   ORDER BY wsi.position
                   LIMIT 8""",
                s=sid,
            )
            learner_progress_plan = [
                (user_ids["tuan_b22"], 7),
                (user_ids["nguyen_b22"], 5),
                (user_ids["ha_b22"], 4),
                (user_ids[learner_uname], 2),
            ]
            for uid, solved_n in learner_progress_plan:
                for qrow in qs[:solved_n]:
                    exec_sub = submissions.execute_sandbox_sql(qrow["reference_sql"])
                    measured_ms = max(1, int(round(float(exec_sub.get("runtime_ms") or 3))))
                    ex(
                        conn,
                        """INSERT INTO live.submissions (user_id, question_id, set_id, submitted_sql, submission_status, execution_status, score, runtime_ms)
                           VALUES (:u, :q, :s, :sql, 'passed', 'passed', 100.0, :ms)""",
                        u=uid,
                        q=qrow["question_id"],
                        s=sid,
                        sql=qrow["reference_sql"],
                        ms=measured_ms,
                    )
            ex(
                conn,
                """UPDATE live.questions q
                   SET pass_rate = sub_stats.rate
                   FROM (
                     SELECT question_id,
                            ROUND(100.0 * SUM(CASE WHEN submission_status = 'passed' THEN 1 ELSE 0 END) / GREATEST(COUNT(*), 1), 1) AS rate
                     FROM live.submissions
                     GROUP BY question_id
                   ) sub_stats
                   WHERE q.question_id = sub_stats.question_id""",
            )

    # Không tự tạo sẵn nhóm đề nháp mặc định — để Quản trị viên chủ động chọn câu và tạo nhóm trên giao diện.
    return {"users": len(user_ids), "questions": q1(conn, "SELECT count(*) AS n FROM live.questions")["n"]}
