"""Kiểm thử chức năng toàn trình theo đúng 15 kịch bản trong Bảng 2.11 (Báo cáo Đồ án Tốt nghiệp PTIT)."""
from __future__ import annotations

from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.pipeline import engine as eng
from conftest import make_question, set_week_target
from fakes import FakeOllama, GOOD_SQL


def _publish_real_employee_question(client, admin_h) -> int:
    set_week_target(client, admin_h, 1, 0, 0)
    eng.set_transport(FakeOllama())
    r = client.post(
        "/api/v1/admin/generation-jobs",
        json={
            "difficulty": 1,
            "skill_quantities": [{"skill_id": 1, "quantity": 1}],
            "topic": "Human Resources",
            "auto_run": False,
            "sync_run": True,
        },
        headers=admin_h,
    )
    assert r.status_code == 202, r.text
    drafts = client.get("/api/v1/admin/drafts", headers=admin_h).json()["items"]
    assert drafts, "Expected generated draft"
    d = drafts[0]
    if d["status"] != "approved":
        app_res = client.post(f"/api/v1/admin/drafts/{d['draft_id']}/approve", json={"note": "duyệt cho bảng 2.11"}, headers=admin_h)
        assert app_res.status_code == 200, app_res.text
        qid = app_res.json()["question_id"]
    else:
        qrows = client.get("/api/v1/admin/questions?status=ready", headers=admin_h).json()["items"]
        qid = qrows[0]["question_id"]

    grp = client.post(
        "/api/v1/admin/question-groups",
        json={"name": "Bộ đề Bảng 2.11", "description": "Kiểm thử toàn trình", "question_ids": [qid]},
        headers=admin_h,
    )
    assert grp.status_code == 201, grp.text
    gid = grp.json()["group_id"]
    pub = client.post(
        f"/api/v1/admin/question-groups/{gid}/publish",
        json={"mode": "new_weekly_set", "set_title": "Tuần Kiểm Thử 2.11"},
        headers=admin_h,
    )
    assert pub.status_code == 200, pub.text
    return qid


def test_table_2_11_rows_01_to_03_auth_login_and_rbac():
    """Hàng 1, 2, 3: Đăng ký tài khoản, Đăng nhập (Learner/Admin) & Phân quyền RBAC."""
    with patch("app.services.jobs.start_background_worker_loop"):
        with TestClient(app) as c:
            # 1. Đăng ký tài khoản hợp lệ & kiểm tra trùng lặp / mật khẩu ngắn / username ngắn / email lỗi
            assert c.post("/api/v1/auth/register", json={"email": "a@ptit.edu.vn", "username": "ab", "password": "Password123!"}).status_code in (400, 422)
            assert c.post("/api/v1/auth/register", json={"email": "invalid-email", "username": "sv01", "password": "Password123!"}).status_code in (400, 422)
            assert c.post("/api/v1/auth/register", json={"email": "a@ptit.edu.vn", "username": "sv01", "password": "123"}).status_code in (400, 422)

            reg = c.post(
                "/api/v1/auth/register",
                json={"email": "sv_211@ptit.edu.vn", "username": "sv_211", "password": "Password123!", "display_name": "Sinh Viên PTIT"},
            )
            assert reg.status_code == 201, reg.text
            learner_tok = reg.json()["access_token"]
            learner_uid = reg.json()["user"]["user_id"]
            assert reg.json()["user"]["role"] == "learner"

            assert c.post("/api/v1/auth/register", json={"email": "sv_211@ptit.edu.vn", "username": "sv_other", "password": "Password123!"}).status_code == 409
            assert c.post("/api/v1/auth/register", json={"email": "other@ptit.edu.vn", "username": "sv_211", "password": "Password123!"}).status_code == 409

            # 2. Đăng nhập thành công + sai mật khẩu + cập nhật hồ sơ + đổi mật khẩu
            assert c.post("/api/v1/auth/login", json={"identifier": "sv_211", "password": "WrongPassword!"}).status_code == 401
            login_ok = c.post("/api/v1/auth/login", json={"identifier": "sv_211@ptit.edu.vn", "password": "Password123!"})
            assert login_ok.status_code == 200 and login_ok.json()["user"]["username"] == "sv_211"
            lh = {"Authorization": f"Bearer {learner_tok}"}

            prof = c.put("/api/v1/auth/me", json={"display_name": "SV PTIT Updated", "bio": "SQL Capstone", "avatar_url": "https://ptit.edu.vn/a.png"}, headers=lh)
            assert prof.status_code == 200 and prof.json()["display_name"] == "SV PTIT Updated"

            assert c.post("/api/v1/auth/change-password", json={"current_password": "wrong", "new_password": "NewPassword456!"}, headers=lh).status_code == 400
            pw_change = c.post("/api/v1/auth/change-password", json={"current_password": "Password123!", "new_password": "NewPassword456!"}, headers=lh)
            assert pw_change.status_code == 200 and pw_change.json()["updated"] is True

            # 3. Phân quyền: Learner bị chặn truy cập /api/v1/admin/* (403)
            assert c.get("/api/v1/admin/drafts", headers=lh).status_code == 403
            assert c.get("/api/v1/admin/users", headers=lh).status_code == 403

            # Admin quản lý danh sách người dùng, phân quyền, khóa & mở khóa tài khoản
            from app.security import make_token
            with db.begin() as conn:
                aid = db.q1(conn, "SELECT user_id FROM live.users WHERE email='admin@test.io'")["user_id"]
            ah = {"Authorization": f"Bearer {make_token(aid)}"}

            users_res = c.get("/api/v1/admin/users?q=sv_211&role=learner&status=active", headers=ah)
            assert users_res.status_code == 200 and users_res.json()["total"] >= 1
            assert c.get(f"/api/v1/admin/users/{learner_uid}", headers=ah).status_code == 200
            assert c.get("/api/v1/admin/users/999999", headers=ah).status_code == 404
            assert c.patch("/api/v1/admin/users/999999", json={"status": "locked"}, headers=ah).status_code == 404

            # Không cho admin tự hạ quyền hoặc tự khóa chính mình
            assert c.patch(f"/api/v1/admin/users/{aid}", json={"role": "learner"}, headers=ah).status_code == 400
            assert c.patch(f"/api/v1/admin/users/{aid}", json={"status": "locked"}, headers=ah).status_code == 400

            # Nâng/hạ quyền hợp lệ + khóa learner -> đăng nhập bị từ chối 403 -> mở khóa lại
            assert c.patch(f"/api/v1/admin/users/{learner_uid}", json={"role": "admin"}, headers=ah).json()["role"] == "admin"
            assert c.patch(f"/api/v1/admin/users/{learner_uid}", json={"role": "learner", "status": "locked"}, headers=ah).status_code == 200
            assert c.post("/api/v1/auth/login", json={"identifier": "sv_211", "password": "NewPassword456!"}).status_code == 403
            assert c.patch(f"/api/v1/admin/users/{learner_uid}", json={"status": "active"}, headers=ah).status_code == 200


def test_table_2_11_rows_04_to_10_learner_sql_grading_progress_and_leaderboard(client, admin_h, learner_h, skill_id):
    """Hàng 4..10: Danh sách câu hỏi, Chạy thử SQL, Chặn SQL nguy hiểm, Nộp đúng/sai, Tiến độ & Bảng xếp hạng."""
    qid = _publish_real_employee_question(client, admin_h)
    s1 = skill_id("S1")

    # 4. Xem danh sách câu hỏi & lọc theo chủ đề / độ khó / kỹ năng / lịch sử tuần / schema
    cur = client.get("/api/v1/weekly/current", headers=learner_h)
    assert cur.status_code == 200 and cur.json()["set_id"] >= 1
    qlist = client.get(f"/api/v1/weekly/current/questions?difficulty=1&skill_id={s1}&q=Nhân viên", headers=learner_h)
    assert qlist.status_code == 200 and qlist.json()["total"] == 1
    assert client.get("/api/v1/weekly/history", headers=learner_h).status_code == 200
    assert client.get("/api/v1/dataset/schema", headers=learner_h).status_code == 200

    # 5. Chạy thử SQL hợp lệ (SELECT / WITH + comment SQL) + Explain Plan + AI Coach 4 chế độ
    sql_with_comments = "-- comment đầu dòng\n/* block comment */ WITH active_emp AS (SELECT employee_id, 'O''Reilly' AS tag, \"full_name\" FROM employees) SELECT * FROM active_emp LIMIT 3;"
    run_ok = client.post("/api/v1/sql/run", json={"question_id": "SQL01", "sql": sql_with_comments}, headers=learner_h)
    assert run_ok.status_code == 200 and run_ok.json()["passed_policy"] is True and run_ok.json()["saved"] is False

    exp_ok = client.post("/api/v1/sql/explain", json={"question_id": qid, "sql": "SELECT employee_id, full_name FROM employees WHERE status = 'active'"}, headers=learner_h)
    assert exp_ok.status_code == 200 and len(exp_ok.json()["plan_nodes"]) >= 1

    for mode in ("review", "autofix", "nl2sql", "interview"):
        coach = client.post(
            "/api/v1/sql/ai-coach",
            json={"question_id": qid, "sql": "SELECT employee_id FROM departments", "mode": mode, "prompt": "Lọc nhân sự active", "error_context": "Sai cột"},
            headers=learner_h,
        )
        assert coach.status_code == 200 and coach.json()["mode"] == mode

    # 6. Chặn truy vấn nguy hiểm (INSERT, UPDATE, DELETE, DROP, rỗng, comment chưa đóng, đa câu lệnh)
    for bad_sql in (
        "   ",
        "SELECT 1 /* unclosed comment",
        "DELETE FROM employees",
        "UPDATE employees SET status='inactive'",
        "INSERT INTO employees(employee_id) VALUES (99999)",
        "DROP TABLE employees",
        "SELECT 1; DROP TABLE employees",
    ):
        assert client.post("/api/v1/sql/run", json={"question_id": qid, "sql": bad_sql}, headers=learner_h).status_code == 400
        assert client.post("/api/v1/submissions", json={"question_id": qid, "sql": bad_sql}, headers=learner_h).status_code == 400
        assert client.post("/api/v1/sql/explain", json={"question_id": qid, "sql": bad_sql}, headers=learner_h).status_code == 400

    # 8. Nộp bài sai (sai cột -> sai số dòng -> sai thứ tự)
    sub_col_err = client.post("/api/v1/submissions", json={"question_id": qid, "sql": "SELECT employee_id FROM employees LIMIT 1"}, headers=learner_h)
    assert sub_col_err.status_code == 200 and sub_col_err.json()["submission_status"] == "failed"

    sub_row_err = client.post(
        "/api/v1/submissions",
        json={"question_id": qid, "sql": "SELECT employee_id, full_name, job_title, hire_date FROM employees WHERE 1=0"},
        headers=learner_h,
    )
    assert sub_row_err.status_code == 200 and sub_row_err.json()["submission_status"] == "failed"

    sub_order_err = client.post(
        "/api/v1/submissions",
        json={"question_id": qid, "sql": "SELECT employee_id, full_name, job_title, hire_date FROM employees WHERE status = 'active' AND hire_date >= DATE '2024-01-01' ORDER BY hire_date ASC, employee_id DESC"},
        headers=learner_h,
    )
    assert sub_order_err.status_code == 200 and sub_order_err.json()["submission_status"] == "failed"

    # 7. Nộp bài đúng (khớp 100% đáp án chuẩn trên toàn bộ test case)
    sub_pass = client.post("/api/v1/submissions", json={"question_id": qid, "sql": GOOD_SQL}, headers=learner_h)
    assert sub_pass.status_code == 200
    assert sub_pass.json()["submission_status"] == "passed" and sub_pass.json()["score"] == 100

    hist = client.get(f"/api/v1/questions/{qid}/submissions", headers=learner_h)
    assert hist.status_code == 200 and len(hist.json()["items"]) >= 4

    # 9. Xem tiến độ cá nhân (tổng bài giải, tỷ lệ chính xác, kỹ năng)
    prog = client.get("/api/v1/progress", headers=learner_h)
    assert prog.status_code == 200
    assert prog.json()["summary"]["solved_questions"] == 1
    assert prog.json()["summary"]["total_submissions"] == 4
    assert prog.json()["summary"]["accuracy_percent"] == 25

    # 10. Bảng xếp hạng tuần và tháng
    lb_w = client.get("/api/v1/leaderboard/weekly", headers=learner_h)
    assert lb_w.status_code == 200 and lb_w.json()["items"][0]["correct_count"] == 1

    today = date.today()
    lb_m = client.get(f"/api/v1/leaderboard/monthly?year={today.year}&month={today.month}", headers=learner_h)
    assert lb_m.status_code == 200 and lb_m.json()["items"][0]["correct_count"] == 1
    assert client.get("/api/v1/leaderboard/monthly?year=2026&month=13", headers=learner_h).status_code in (400, 422)


def test_table_2_11_rows_11_to_15_ai_generation_review_feedback_comments_and_weekly_management(client, admin_h, learner_h):
    """Hàng 11..15: Sinh đề AI, Kiểm duyệt đề, Báo lỗi câu hỏi (3 hướng), Bình luận 1 cấp & Quản lý bộ đề tuần."""
    eng.set_transport(FakeOllama())

    # 11. Sinh đề AI + theo dõi danh sách Job, Skills & LLM telemetry
    assert client.get("/api/v1/admin/skills", headers=admin_h).status_code == 200
    job_res = client.post(
        "/api/v1/admin/generation-jobs",
        json={
            "difficulty": 1,
            "skill_quantities": [{"skill_id": 1, "quantity": 1}],
            "topic": "Human Resources",
            "auto_run": False,
            "sync_run": True,
        },
        headers={**admin_h, "Idempotency-Key": "idem-2-11-job"},
    )
    assert job_res.status_code == 202
    jid = job_res.json()["job_id"]
    replay = client.post(
        "/api/v1/admin/generation-jobs",
        json={
            "difficulty": 1,
            "skill_quantities": [{"skill_id": 1, "quantity": 1}],
            "topic": "Human Resources",
            "auto_run": False,
            "sync_run": True,
        },
        headers={**admin_h, "Idempotency-Key": "idem-2-11-job"},
    )
    assert replay.status_code == 200
    assert client.get("/api/v1/admin/generation-jobs", headers=admin_h).json()["total"] >= 1
    assert client.get(f"/api/v1/admin/generation-jobs/{jid}", headers=admin_h).status_code == 200
    assert client.get("/api/v1/admin/generation-jobs/999999", headers=admin_h).status_code == 404
    assert client.get("/api/v1/admin/llm-usage", headers=admin_h).status_code == 200

    # 12. Kiểm duyệt đề: trả về needs_human -> sửa nháp -> run-worker -> bulk-approve
    draft_id = client.get("/api/v1/admin/drafts", headers=admin_h).json()["items"][0]["draft_id"]
    ret_nh = client.post(f"/api/v1/admin/drafts/{draft_id}/return-needs-human", json={"note": "rà soát lại câu chữ"}, headers=admin_h)
    assert ret_nh.status_code == 200 and ret_nh.json()["status"] == "needs_human"

    ed = client.patch(
        f"/api/v1/admin/drafts/{draft_id}",
        json={"title": "Nhân viên chính thức từ năm 2024", "note": "chuẩn hóa tiêu đề"},
        headers=admin_h,
    )
    assert ed.status_code == 200
    assert client.post("/api/v1/admin/generation-jobs/run-worker", headers=admin_h).status_code == 200
    assert client.post("/api/v1/admin/drafts/bulk-approve", json={"draft_ids": [draft_id, 999999], "note": "duyệt lô"}, headers=admin_h).status_code == 200

    # Tạo thêm 1 câu hỏi thủ công trên bảng employees
    manual = client.post(
        "/api/v1/admin/questions/manual",
        json={
            "title": "Danh sách mã nhân sự đang làm việc",
            "question": "Liệt kê employee_id, full_name từ bảng employees có status='active' sắp xếp theo employee_id tăng dần.",
            "reference_sql": "SELECT employee_id, full_name FROM employees WHERE status = 'active' ORDER BY employee_id ASC",
            "difficulty": 1,
            "skill_ids": [1],
            "compare_mode": "ordered",
        },
        headers=admin_h,
    )
    assert manual.status_code == 201, manual.text
    q_manual = manual.json()["question_id"]
    assert client.patch(f"/api/v1/admin/questions/{q_manual}/source", json={"is_source": True}, headers=admin_h).status_code == 200
    q_extra = make_question(1, title="Câu phụ trợ nhóm")

    # 15. Quản lý Nhóm câu hỏi & Bộ đề tuần (CRUD nhóm + publish)
    grp_tmp = client.post("/api/v1/admin/question-groups", json={"name": "Nhóm nháp tạm", "question_ids": [q_extra]}, headers=admin_h).json()
    gid_tmp = grp_tmp["group_id"]
    assert client.get(f"/api/v1/admin/question-groups/{gid_tmp}", headers=admin_h).status_code == 200
    assert client.patch(f"/api/v1/admin/question-groups/{gid_tmp}", json={"name": "Nhóm nháp đổi tên", "description": "Mô tả mới"}, headers=admin_h).status_code == 200
    assert client.put(f"/api/v1/admin/question-groups/{gid_tmp}/items", json={"question_ids": [q_extra, q_manual]}, headers=admin_h).status_code == 200
    assert client.delete(f"/api/v1/admin/question-groups/{gid_tmp}", headers=admin_h).status_code == 200

    grp_live = client.post(
        "/api/v1/admin/question-groups",
        json={"name": "Bộ đề Tuần Thực Chiến", "question_ids": [q_manual], "draft_ids": [draft_id]},
        headers=admin_h,
    ).json()
    gid_live = grp_live["group_id"]
    assert client.post(f"/api/v1/admin/question-groups/{gid_live}/add-items", json={"question_ids": [q_extra]}, headers=admin_h).status_code == 200
    pub_res = client.post(f"/api/v1/admin/question-groups/{gid_live}/publish", json={"mode": "new_weekly_set", "set_title": "Tuần Lễ Đồ Án"}, headers=admin_h)
    assert pub_res.status_code == 200
    assert client.get("/api/v1/admin/question-groups", headers=admin_h).json()["total"] >= 1

    # 14. Bình luận câu hỏi: khóa trước khi nộp bài -> mở khóa sau khi nộp -> trả lời 1 cấp -> xóa
    assert client.post(f"/api/v1/questions/{q_manual}/comments", json={"content": "Thử bình luận sớm"}, headers=learner_h).status_code in (403, 409)

    sub_m = client.post(
        "/api/v1/submissions",
        json={"question_id": q_manual, "sql": "SELECT employee_id, full_name FROM employees WHERE status = 'active' ORDER BY employee_id ASC"},
        headers=learner_h,
    )
    assert sub_m.status_code == 200 and sub_m.json()["submission_status"] == "passed"

    root_cmt = client.post(f"/api/v1/questions/{q_manual}/comments", json={"content": "Bài này dùng ORDER BY employee_id rất rõ ràng!"}, headers=learner_h)
    assert root_cmt.status_code == 201
    cid = root_cmt.json()["comment_id"]

    reply_cmt = client.post(
        f"/api/v1/questions/{q_manual}/comments",
        json={"content": "Chuẩn rồi bạn nhé, nhớ giữ ASC tường minh.", "parent_comment_id": cid},
        headers=admin_h,
    )
    assert reply_cmt.status_code == 201
    rid = reply_cmt.json()["comment_id"]
    assert len(client.get(f"/api/v1/questions/{q_manual}/comments", headers=learner_h).json()["items"][0]["replies"]) == 1
    assert client.delete(f"/api/v1/questions/{q_manual}/comments/{rid}", headers=admin_h).status_code == 200

    # 13. Báo lỗi câu hỏi + Vote hữu ích + Loại bỏ (Retire) gỡ ngay khỏi Làm bài & đẩy về Từ chối
    assert client.post("/api/v1/submissions", json={"question_id": q_extra, "sql": "SELECT 1 AS x"}, headers=learner_h).status_code == 200
    assert client.post(f"/api/v1/questions/{q_extra}/vote", json={"vote": 1}, headers=learner_h).status_code == 200
    rep = client.post(
        f"/api/v1/questions/{q_extra}/reports",
        json={"reason_type": "ambiguous_prompt", "comment": "Câu phụ trợ mô tả chưa rõ cột cần lấy"},
        headers=learner_h,
    )
    assert rep.status_code == 201
    rep_id = rep.json()["report_id"]

    fb_list = client.get(f"/api/v1/admin/questions/feedback?status=open&question_id={q_extra}", headers=admin_h)
    assert fb_list.status_code == 200 and fb_list.json()["total"] == 1

    resolve_retire = client.post(
        f"/api/v1/admin/reports/{rep_id}/resolve",
        json={"action": "retire", "admin_note": "Loại bỏ câu phụ trợ lỗi"},
        headers=admin_h,
    )
    assert resolve_retire.status_code == 200
    live_ids = [item["question_id"] for item in client.get("/api/v1/weekly/current/questions", headers=learner_h).json()["items"]]
    assert q_extra not in live_ids
    rejected_titles = [d["title"] for d in client.get("/api/v1/admin/drafts?status=rejected", headers=admin_h).json()["items"]]
    assert "Câu phụ trợ nhóm" in rejected_titles
