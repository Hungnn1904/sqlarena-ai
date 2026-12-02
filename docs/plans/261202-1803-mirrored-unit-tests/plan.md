# 🇬🇧 Plan: Standalone Mirrored Unit Test Folder (`unit_tests/`) & Execution Guide (`261202-1803`)  
🇻🇳 *(Kế hoạch: Xây dựng thư mục Unit Test độc lập mô phỏng cấu trúc nguồn kèm hậu tố `_test` & Tài liệu hướng dẫn chạy test)*

## 1. 🇬🇧 Scope & Acceptance Criteria  
*(🇻🇳 1. Phạm vi & Tiêu chí Nghiệm thu)*

- 🇬🇧 **Mirrored Directory & `<module>_test` Naming**: Create a dedicated `unit_tests/` folder mirroring the source directory layout (`backend/app/.../*_test.py`, `backend/sql_run_api_test.py`, `ai/*_test.py`, `frontend/src/lib/search_test.ts`) with `--import-mode=importlib` so duplicate module basenames (`review_test.py`, `auth_test.py`) never collide.  
  🇻🇳 *(Mô phỏng 1:1 cấu trúc thư mục mã nguồn trong `unit_tests/` với hậu tố `_test` và cấu hình `--import-mode=importlib` chống đụng tên module.)*

- 🇬🇧 **Logic-First Selection (Zero Trivial Boilerplate)**: Audit all source modules and write focused unit tests covering real conditional branches (`if/else`), SQL safety guards, AST parsing, consensus/normalization, token/password validation, error handling, and boundary cases—skipping zero-logic declaration files (`__init__.py`, `domain.py`, `schemas.py`, thin 1-line FastAPI route wrappers) with documented rationale.  
  🇻🇳 *(Tập trung kiểm thử các hàm xử lý logic, rẽ nhánh `if/else`, bắt lỗi và biên dữ liệu thực tế; chủ động lược bỏ các file khai báo tĩnh không có logic để tránh test vô nghĩa.)*

- 🇬🇧 **Complete CLI Test & Coverage Guide (`unit_tests/README.md`)**: Document exact commands to run 1 single test function, 1 test file, 1 target subfolder, the entire UT suite (zero Docker required), the PostgreSQL integration suite, and `pytest --cov` HTML/terminal coverage reports.  
  🇻🇳 *(Tài liệu hóa đầy đủ lệnh chạy 1 hàm test lẻ, 1 file test, 1 thư mục con, toàn bộ bộ UT độc lập không cần Docker, bộ Integration DB và lệnh đo Coverage.)*

---

## 2. 🇬🇧 Phases  
*(🇻🇳 2. Các giai đoạn thực thi)*

- [x] 🇬🇧 **Phase 01 — Mirrored `unit_tests/backend/` Suite (`phase-01-backend-mirrored-ut.md`)** (`2026-12-02 18:11`)  
  🇻🇳 *(Giai đoạn 01 — Xây dựng bộ Unit Test mô phỏng thư mục `backend/` với hậu tố `_test.py`)*

- [x] 🇬🇧 **Phase 02 — Mirrored `unit_tests/ai/` + `frontend/` Suite, Guide & Verification (`phase-02-ai-mirrored-ut-and-guide.md`)** (`2026-12-02 18:17`)  
  🇻🇳 *(Giai đoạn 02 — Xây dựng bộ Unit Test cho `ai/` + `frontend/`, viết hướng dẫn chạy test/coverage & kiểm chứng toàn trình)*

---

## 3. 🇬🇧 Resume From Here  
*(🇻🇳 3. Điểm tiếp tục công việc)*

- 🇬🇧 Active Phase: `Completed` (`2026-12-02 18:17` — `89 passed` Python UT + `2 passed` TS UT, `unit_tests/README.md` complete).  
  🇻🇳 *(Giai đoạn đang chạy: `Đã hoàn tất` lúc `2026-12-02 18:17` — `89 passed` UT Python + `2 passed` UT TypeScript, đã hoàn thiện `unit_tests/README.md`.)*
