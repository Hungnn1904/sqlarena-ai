# Hồ Sơ Kiểm Chứng Độc Lập & Kiểm Toán Thực Chiến (`docs/REVIEW.md`)

> Cập nhật ngày `2026-12-18` trên `HEAD 8a7ea05` — ghi nhận kết quả thực thi thật 100% (`OBSERVED`), không che giấu cảnh báo hay giới hạn còn tồn tại.

## 1. Kết Quả Bộ Kiểm Thử & Build Thực Tế (`2026-12-18`)

| Hạng mục kiểm chứng | Phạm vi | Lệnh thực thi | Kết quả thực tế |
| :--- | :--- | :--- | :---: |
| **Standalone Python Unit Tests** | `unit_tests/` (`42` Python test files, `99%` cov) | `.venv/bin/pytest unit_tests -q` | **PASS (`210 passed`, 2.56s)** |
| **Standalone TypeScript Unit Tests** | `unit_tests/frontend/` (`5` TS test files, `100%` line cov) | `node --test unit_tests/frontend/src/lib/*_test.ts unit_tests/frontend/src/components/*_test.ts` | **PASS (`12 passed`, 0.22s)** |
| **Backend Integration Pytest** | `backend/tests/` trên PostgreSQL 17 thật | `(cd backend && TEST_ENTERPRISE_PASSWORD=sqlarena_ro ../.venv/bin/pytest -q)` | **PASS (`88 passed`, 26.54s)** |
| **AI Dual-Model & AST Unittest** | `ai/test_*.py` trên PostgreSQL 17 thật | `(cd ai && AI_PROVIDER=ollama ARENA_DB_PASSWORD=postgres CATALOG_DB_PASSWORD=postgres ENTERPRISE_DB_PASSWORD=sqlarena_ro ../.venv/bin/python -m unittest discover -s . -p "test_*.py" -q)` | **PASS (`104 tests OK`, 1 skipped, 0.21s)** |
| **Frontend Static Export Build** | Next.js 16.2.5 Turbopack (`8/8` static routes) | `(cd frontend && npm run build)` | **PASS (`exit 0`, 11s)** |
| **Docker Compose Full Stack** | 4 containers (`postgres`, `backend`, `worker`, `frontend`) | `DOCKER_BUILDKIT=0 COMPOSE_DOCKER_CLI_BUILD=0 BACKEND_HOST_PORT=8001 docker compose up --build -d` | **PASS (`4/4` Up & Healthy)** |
| **Live Browser Smoke QA** | `http://127.0.0.1:3000` (5 routes + mobile `375px`) | Real browser subagent (`admin` / `admin123`) | **PASS (`0` console errors)** |

---

## 2. Kết Quả Các Cổng Kiểm Định Tự Động (`MyKit Gates`)

| Cổng kiểm chứng | Lệnh thực thi | Kết quả & Ghi chú thực tế |
| :--- | :--- | :--- |
| **Spec & Repo Hygiene** | `node ~/.gemini/config/skills/spec-discovery/scripts/spec-gate.mjs . --strict` | **PASS (`0 FAIL`)** |
| **TDD Discipline** | `node ~/.gemini/config/skills/tdd-red-green/scripts/test-driven-development-verify.cjs .` | **Audited `61` test files (`0 WARN`)**; root `python3 -m unittest discover` trả `exit 5` (`Ran 0 tests`) vì `ai/` không có `__init__.py` ở root — chạy trực tiếp `pytest unit_tests`, `backend pytest` và `cd ai && unittest` đều **PASS 100%**. |
| **Clean Architecture** | `node ~/.gemini/config/skills/backend-clean-arch/scripts/clean-arch-gate.cjs .` | **PASS (`exit 0`)** |
| **DevOps & Docker Audit** | `node ~/.gemini/config/skills/devops-deploy/scripts/devops-gate.mjs` | **PASS (`exit 0`, 1 INFO on `frontend/Dockerfile`)** |
| **FE Anti-Slop 4-Linter** | `node ~/.gemini/config/skills/fe-anti-slop/scripts/fe-gate.mjs frontend/src --app` | **impeccable / taste-lint / hallmark: `0 FAIL`** (12 taste WARN, 9 hallmark WARN). Regex `<div>` check trong `verification-before-completion-verify.cjs` báo giả trên thẻ JSX tự đóng/nhiều dòng trong `ui/card.tsx`, `DraftTelemetryViews.tsx`, `PipelineStageLadder.tsx` (TypeScript `next build` biên dịch `0` lỗi). |

---

## 3. Sổ Kiểm Tra Trực Tiếp Trên Trình Duyệt (`http://127.0.0.1:3000`)

| Đường dẫn | Chức năng đã xác minh trực tiếp | Ghi chú UI nhỏ (Non-blocking) |
| :--- | :--- | :--- |
| **`/` (`Làm bài`)** | Khung Đăng nhập/Đăng ký thống nhất; sau khi đăng nhập hiển thị 25 bài (`SQL1..SQL25`), tìm kiếm `SQL1` khớp chính xác 1 bài duy nhất, 0.5s view transition overlay (`Đang mở Làm bài…`). | **Đã sửa & xác minh vòng 2**: thanh nav mobile `375px` xuống dòng gọn gàng (`0` cắt chữ, `0` tràn ngang). |
| **`/progress` (`Tiến độ`)** | 4 thẻ KPI, lưới 6 nhóm kỹ năng `S1–S6`, bảng lịch sử nộp bài (`Làm được` / `Chưa làm được` / `RTE`). | Hoạt động sạch, `0` console error. |
| **`/leaderboard` (`Xếp hạng`)** | Dropdown chọn bộ đề tuần, 2 tab `Xếp hạng Tuần` / `Xếp hạng Tháng`, bục Top 3 (`#1`–`#3`), bảng xếp hạng. | Hoạt động sạch, `0` console error. |
| **`/admin` (`Quản trị`)** | Đủ 5 tab (`Người dùng`, `Sinh đề AI` + `Soạn đề thủ công`, `Duyệt đề`, `Bộ đề tuần`, `Ngân hàng đề`), danh sách 9/9 tài khoản với `Chi tiết` / `Đổi vai trò` / `Khóa tài khoản`. | **Đã sửa & xác minh vòng 2**: nhãn bảng động `Sơ đồ 16 bảng dữ liệu`, `aria-label` nút đóng góp ý, pill `whitespace-nowrap`. |
| **`/settings` (`Cấu hình`)** | 11 tham số hệ thống hiển thị (trong 12 tham số API, ẩn `review.approval_mode`; 9 chỉnh sửa + `Lưu`, 2 khóa cố định `solve.consensus`, `review.checklist_enabled`). | **Đã sửa & xác minh vòng 2**: căn hàng desktop + co giãn input mobile `375px` không cắt nút `Lưu`. |
