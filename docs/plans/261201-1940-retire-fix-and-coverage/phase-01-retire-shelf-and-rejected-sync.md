# 🇬🇧 Phase 01 — Fix `Retire` Shelf Removal & `rejected` Draft Transition  
🇻🇳 *(Giai đoạn 01 — Sửa luồng Loại bỏ câu hỏi khỏi Làm bài & Chuyển sang Từ chối ở Duyệt đề)*

- 🇬🇧 **Status**: `Completed` (`2026-12-01 19:47`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-01 19:47`.)*

- 🇬🇧 **Evaluator**: `pytest` on PostgreSQL 17 + `npm run build` + `fe-gate.mjs`  
  🇻🇳 *(Bộ kiểm định: `pytest` trên PostgreSQL 17, `npm run build` và `fe-gate.mjs`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Write failing TDD test verifying that retiring a published question (via report resolution `action='retire'` or `/admin/questions/{id}/retire`) removes it from `GET /api/v1/weekly/current/questions` (`Làm bài`) and transitions its `draft.question_drafts` record to `status='rejected'` in `GET /api/v1/admin/drafts?status=rejected`.  
    🇻🇳 *(Viết test TDD kiểm chứng khi loại bỏ câu hỏi đang mở trên kệ sẽ biến mất ngay khỏi danh sách `Làm bài` và xuất hiện ở trạng thái `rejected` trong tab `Duyệt đề`.)*

  - [x] 🇬🇧 Update `questions.retire`, `weekly.on_question_retired`, `weekly.learner_*`, `feedback.resolve_report`, `db.ensure_runtime_schema`, `AdminQuestionFeedbackModal.tsx` (`#id &` spacing), and `LearnerWorkbench.tsx` (`404` auto-exit to list).  
    🇻🇳 *(Cập nhật các dịch vụ backend, cơ chế tự làm sạch khi khởi động và giao diện frontend để đồng bộ hoàn toàn trạng thái xóa trên kệ và từ chối ở Duyệt đề.)*

- 🇬🇧 **Verify**: `(cd backend && ../.venv/bin/pytest -q)`  
  🇻🇳 *(Lệnh kiểm chứng: chạy toàn bộ `pytest` trên PostgreSQL 17.)*

- 🇬🇧 **Resume From Here**: Implement TDD Red -> Green on `test_question_feedback.py` and `test_weekly_sets.py`.  
  🇻🇳 *(Điểm tiếp nối: Thực thi TDD Đỏ -> Xanh trên `test_question_feedback.py` và `test_weekly_sets.py`.)*
