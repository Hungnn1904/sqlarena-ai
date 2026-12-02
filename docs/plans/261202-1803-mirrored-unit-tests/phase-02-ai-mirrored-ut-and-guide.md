# 🇬🇧 Phase 02 — Mirrored `unit_tests/ai/` & `frontend/` Suite + CLI Runner Guide  
🇻🇳 *(Giai đoạn 02 — Bộ Unit Test mô phỏng `ai/` & `frontend/` kèm Tài liệu Hướng dẫn Chạy Test & Coverage)*

- 🇬🇧 **Status**: `Completed` (`2026-12-02 18:17`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-02 18:17`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Create mirrored `*_test.py` unit test files for `ai/context_policy.py`, `ai/validator.py`, `ai/review.py`, `ai/main.py`, plus `unit_tests/frontend/src/lib/search_test.ts` for `frontend/src/lib/search.ts`.  
    🇻🇳 *(Viết các file `*_test.py` mô phỏng thư mục `ai/` và `search_test.ts` mô phỏng `frontend/src/lib/search.ts`.)*

  - [x] 🇬🇧 Write `unit_tests/README.md` with the AI-assisted logic audit table (tested vs. skipped files) and copy-paste commands for running 1 test, 1 file, 1 folder, all tests, and coverage reports; verify with `code-reviewer`, commit, and sync `main` + `production`.  
    🇻🇳 *(Soạn `unit_tests/README.md` liệt kê bảng phân tích file cần test và trọn bộ lệnh chạy 1 test, 1 file, 1 thư mục, toàn bộ test, đo coverage; kiểm toán qua `code-reviewer`, commit và đồng bộ `main` + `production`.)*

- 🇬🇧 **Verify**: `.venv/bin/pytest -c unit_tests/pytest.ini unit_tests -q`  
  🇻🇳 *(Lệnh kiểm chứng: chạy toàn bộ `unit_tests` đạt `exit 0`.)*

- 🇬🇧 **Resume From Here**: Start right after Phase 01 exits `0`.  
  🇻🇳 *(Điểm tiếp nối: Bắt đầu ngay sau khi Phase 01 xanh.)*
