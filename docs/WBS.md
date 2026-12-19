# Work Breakdown Structure, Scope & Verification Gates (`docs/WBS.md`)

> Chuẩn hóa toàn bộ phạm vi bàn giao `WBS-01..WBS-10` của **SQLArena AI** theo trạng thái mã nguồn thực tế (`HEAD 8a7ea05`).

## 1. Scope Boundary (`Phạm Vi Thực Hiện`)
- **In-Scope (Đã triển khai & kiểm chứng):**
  1. **Unified RBAC & 5-Route Architecture**: 1 màn hình Đăng nhập/Đăng ký duy nhất (`PBKDF2-HMAC-SHA256` + sliding 30-day JWT `/auth/refresh`), 5 đường dẫn (`/`, `/progress`, `/leaderboard`, `/admin`, `/settings`).
  2. **Dual-Model Synthesis, Calibrated Verification & Adaptive Router**: Sinh đề theo từng kỹ năng `S1–S6` (`skill_quantities`), tự xoay vòng miền nghiệp vụ, `model_router.py` (Laplace stability + circuit-breaker + fallback), thang tiến độ 5 chặng/15 bước con tiếng Việt, hồ sơ nghiệm thu 5 khối + xem trước câu gần giống nhất.
  3. **Question Groups, Unassigned Staging Pool & Reversible Lifecycle**: Tách kho `Approved` chưa lên kệ khỏi bộ đề đang mở, gom nhóm phát hành 1 chạm (`append_active` / `new_weekly_set`), đảo chiều duyệt & `Retire` đồng bộ gỡ kệ + đánh lại `1..N`.
  4. **Learner Workbench, Canonical Multi-Case Grading & Live AI SQL Coach**: Monaco Editor, `Chạy thử`, `EXPLAIN`, Live `apithat.dev` AI SQL Coach (`review`/`nl2sql`/`interview`/`autofix`), chấm đa test case chuẩn hóa kiểu dữ liệu (`COUNT`/`INT`/`FLOAT`/`INTERVAL`/`bytes`), tìm kiếm đa từ khóa bỏ dấu tiếng Việt & mã bài chính xác.
  5. **Human-in-the-Loop Feedback & 1-Level Discussion (`0006`, `0007`)**: Vote, Báo lỗi, xử lý 4 hướng cho Admin (`rework`, `return_needs_human`, `retire`, `dismiss`) và bình luận thảo luận 1 cấp mở khóa sau nộp bài kèm huy hiệu `Admin` / `Đã giải xong`.
  6. **Mirrored Standalone Unit Tests (`99%` Coverage) & Docker VPS Packaging**: `unit_tests/` (`47` files: `42` Python + `5` TS, `210` Python + `12` TS tests chạy `<5s` không cần Docker), `88` backend integration tests, `104` AI unittests, Nginx reverse proxy `:3000`/`:4000` & `scripts/deploy-vps.sh`.
- **Out-of-Scope (Ngoài phạm vi):**
  - Cấu hình tên miền riêng / SSL Let's Encrypt hoặc triển khai Kubernetes đa cụm.
  - Thay đổi lược đồ 16 bảng gốc `enterprise_db` hoặc chỉnh sửa 50 câu nguồn `ENT-001..ENT-050`.

## 2. Phased Work Breakdown (`Master WBS`)

| ID | Hạng mục bàn giao | Thư mục đích | Owner Agent | Bound Skills (`SKILL.md`) | Gate kiểm chứng (`Exit 0`) | Trạng thái |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: |
| **WBS-01** | Khung tài liệu chuẩn, Spec, Law, Architecture & Design System | `AGENTS.md`, `docs/`, `frontend/DESIGN.md` | `planner` + `speckit-constraint-gatekeeper` | `project-bootstrap`, `spec-discovery`, `fable-idea-rigor` | `spec-gate.mjs . --strict` | `[x]` |
| **WBS-02** | Migration `0004`–`0005`, Question Groups, Batch Publish, Bulk Approve & Manual Authoring | `backend/db/`, `backend/app/` | `backend-architect` | `backend-clean-arch`, `tdd-red-green`, `db-sql-tuning` | `pytest -q` & `clean-arch-gate.cjs .` | `[x]` |
| **WBS-03** | Kiểm duyệt hiệu chỉnh `calibrated`, `ORDER BY` sync & chuẩn hóa kiểu dữ liệu chấm điểm | `ai/`, `backend/app/pipeline/`, `backend/app/services/` | `backend-architect` | `tdd-red-green`, `debug-root-cause` | `pytest -q` & `ai unittest` | `[x]` |
| **WBS-04** | Giao diện Editorial Sage & Warm Paper, Unified Login, 5 Routes & View Transition 0.5s | `frontend/src/`, `frontend/DESIGN.md` | `frontend-developer` + `ui-finish-gate-reviewer` | `fe-design-system`, `fe-anti-slop` | `npm run build` + Live Browser QA | `[x]` |
| **WBS-05** | Docker Compose 4 container, Nginx `/api/` Proxy (`:3000`/`:4000`) & `deploy-vps.sh` | `Dockerfile`, `docker-compose.yml`, `frontend/nginx.conf`, `scripts/` | `devops-automator` | `devops-deploy`, `verification-gate` | `docker compose up -d` + `devops-gate.mjs` | `[x]` |
| **WBS-06** | Đại tu UX/Grading v2.4 (Modal User, Unassigned Pool, Multi-Case Grading, Search tiếng Việt) | `backend/app/`, `frontend/src/` | `backend-architect` + `frontend-developer` | `tdd-red-green`, `verification-gate` | `pytest -q` + `npm run build` | `[x]` |
| **WBS-07** | Thang tiến độ 5 chặng / 15 bước tiếng Việt, Hồ sơ nghiệm thu 5 khối & Xem trước câu gần nhất | `backend/app/services/draft_dossier.py`, `nearest_match.py`, `frontend/src/components/` | `backend-architect` + `frontend-developer` | `tdd-red-green`, `fe-design-system` | `pytest -q` + `node --test` | `[x]` |
| **WBS-08** | Migration `0006`–`0007`: Vote/Báo lỗi 4 hướng & Thảo luận 1 cấp theo bài (`comments.py`) | `backend/db/`, `backend/app/services/{feedback,comments}.py`, `frontend/src/components/` | `backend-architect` + `frontend-developer` | `security-owasp-defense`, `tdd-red-green` | `pytest -q` | `[x]` |
| **WBS-09** | Đồng bộ `Retire` gỡ kệ + Bộ `unit_tests/` độc lập `47` file (`99%` Py / `100%` TS coverage) | `backend/app/services/questions.py`, `unit_tests/` | `tester` + `backend-architect` | `tdd-red-green`, `code-review-eval` | `.venv/bin/pytest unit_tests -q` + `node --test` | `[x]` |
| **WBS-10** | Trang `/settings` góc phải, Uncapped Drafts, Sliding 30d JWT, Adaptive Model Router & Live AI Coach | `backend/app/pipeline/model_router.py`, `backend/app/security.py`, `frontend/src/` | `ai-engineer` + `frontend-developer` | `backend-clean-arch`, `verification-gate` | `pytest -q` + `unit_tests` + Live Browser QA | `[x]` |

## 3. Acceptance Criteria (`Tiêu Chí Nghiệm Thu — Done Means`)
- [x] Toàn bộ 5 route (`/`, `/progress`, `/leaderboard`, `/admin`, `/settings`) hoạt động ổn định trên Docker Compose (`http://127.0.0.1:3000`) với `0` console error và phân quyền RBAC nghiêm ngặt.
- [x] Bộ `unit_tests/` độc lập chạy `< 5s` không cần Docker đạt `210/210` Python + `12/12` TypeScript (`99%` Python / `100%` TS line coverage).
- [x] Bộ kiểm thử tích hợp trên PostgreSQL 17 thật đạt `88/88` Backend Pytest và `104/104` AI Engine Unittests.
- [x] Adaptive Model Stability Router tự xoay vòng & fallback tức thì trên `apithat.dev` cho cả pipeline sinh/duyệt đề lẫn Live AI SQL Coach.
- [x] Toàn bộ tài liệu `.md` (`AGENTS.md`, `README.md`, `CHANGELOG.md`, `docs/*`, `frontend/DESIGN.md`, `unit_tests/README.md`) khớp 100% với mã nguồn hiện tại và vượt `spec-gate.mjs . --strict`.

## 4. Verification Commands (`Lệnh Kiểm Chứng Bắt Buộc`)
```bash
.venv/bin/pytest unit_tests -q
node --test unit_tests/frontend/src/lib/*_test.ts unit_tests/frontend/src/components/*_test.ts
(cd backend && TEST_ENTERPRISE_PASSWORD=sqlarena_ro ../.venv/bin/pytest -q)
(cd ai && AI_PROVIDER=ollama ARENA_DB_PASSWORD=postgres CATALOG_DB_PASSWORD=postgres ENTERPRISE_DB_PASSWORD=sqlarena_ro ../.venv/bin/python -m unittest discover -s . -p "test_*.py" -q)
(cd frontend && npm run build)
node "$HOME/.gemini/config/skills/spec-discovery/scripts/spec-gate.mjs" . --strict
node "$HOME/.gemini/config/skills/tdd-red-green/scripts/test-driven-development-verify.cjs" .
node "$HOME/.gemini/config/skills/backend-clean-arch/scripts/clean-arch-gate.cjs" .
node "$HOME/.gemini/config/skills/devops-deploy/scripts/devops-gate.mjs"
```
