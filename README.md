# SQLArena AI — Hệ Thống Tự Động Sinh Đề, Kiểm Định Kép & Chấm Thi SQL Trên PostgreSQL 17

> **Đồ Án Học Viện Công Nghệ Bưu Chính Viễn Thông (PTIT)**  
> Kiến trúc **1 Cổng Đăng Nhập Thống Nhất · Phân Quyền Đường Dẫn `RBAC` (5 Routes)**, tích hợp **Adaptive Model Stability Router (`https://apithat.dev/v1`)**, **Live AI SQL Coach**, **Human-in-the-Loop Feedback/Discussion** và dữ liệu thực thi 100% trên **PostgreSQL 17**.

![Kiến trúc tổng thể SQLArena AI](docs/diagrams/system-architecture.svg)

---

## 1. Bản Đồ Chức Năng Thực Tế Theo Vai Trò (`RBAC` — 5 Đường Dẫn)

Mọi người dùng đăng nhập hoặc đăng ký tại **1 màn hình duy nhất** (`http://localhost:3000/`), xác thực bằng băm **`PBKDF2-HMAC-SHA256`** và phiên **JWT trượt 30 ngày** (`/api/v1/auth/refresh`, hỗ trợ khóa tài khoản tức thời):

| Vai trò (`live.roles`) | Đường dẫn được cấp quyền | Chức năng chi tiết đang hoạt động |
| :--- | :--- | :--- |
| **`learner`** *(Học viên)* | `/` · `/progress` · `/leaderboard` | • **`/` (`Làm bài`)**: Danh sách bài tập bộ đề tuần (`SQL1..SQLN`), tìm kiếm chính xác mã bài (`SQL1` chỉ khớp `SQL1`) & đa từ khóa bỏ dấu tiếng Việt, bộ lọc mở rộng (độ khó, kỹ năng `S1–S6`, trạng thái), trình soạn thảo **Monaco SQL Editor**, lưu nháp theo bài, xem lược đồ bảng (`PK`/`FK`, `Xem 5 dòng mẫu`) & `output_columns`, **Chạy thử** (`READ ONLY`), **Nộp bài** chấm đa test case (`3+` test cases, chuẩn hóa kiểu `INT`/`FLOAT`/`INTERVAL`/`bytes`), **Vote + Báo lỗi đề**, **Thảo luận 1 cấp** (mở khóa sau khi nộp bài, huy hiệu `Đã giải xong` / `Admin`). *(REST API còn hỗ trợ `/api/v1/sql/explain` & `/api/v1/sql/ai-coach` qua `apithat.dev`)*.<br>• **`/progress` (`Tiến độ`)**: 4 thẻ KPI tổng quan, ma trận thành thạo **6 nhóm kỹ năng SQL (`S1–S6`)**, bảng lịch sử nộp bài (`Làm được` / `Chưa làm được` / `RTE`).<br>• **`/leaderboard` (`Xếp hạng`)**: Chuyển đổi bộ đề tuần, tab **Xếp hạng Tuần** & **Xếp hạng Tháng**, bục Top 3 (`#1` giữa, `#2` trái, `#3` phải) và bảng xếp hạng chi tiết.<br>• Tự động chuyển hướng khỏi `/admin` và `/settings` (API chặn `403`). |
| **`admin`** *(Quản trị viên)* | `/` · `/progress` · `/leaderboard` · **`/admin`** · **`/settings`** | • Giữ **đầy đủ** toàn bộ 3 trang của Học viên, **cộng thêm**:<br>• **`/admin` (`Quản trị` — 5 tab)**:<br>&nbsp;&nbsp;1. **Người dùng**: Danh sách, tìm kiếm, modal **Chi tiết** (hồ sơ, thống kê, bài nộp gần đây), đổi vai trò động, khóa/mở khóa tài khoản.<br>&nbsp;&nbsp;2. **Sinh đề AI**: Chọn định lượng riêng từng kỹ năng (`S1–S6`, AI tự xoay vòng miền nghiệp vụ), **Thang tải 5 chặng / 15 bước con** tiếng Việt tự nhiên (`Model sinh đề` / `Model duyệt đề`), danh sách nháp không giới hạn trần `100`, bộ định tuyến model thích ứng (**Adaptive Model Stability Router**), quản lý khóa **`apithat.dev` Secret-Blind**, và tab phụ **Soạn đề thủ công** (kiểm chứng trực tiếp trên `enterprise_db`).<br>&nbsp;&nbsp;3. **Duyệt đề**: **Hồ sơ nghiệm thu 5 khối** (kết luận, độ mới & **xem trước câu gần giống nhất**, đồng thuận, checklist, bẫy sư phạm), `Phê duyệt`, `Duyệt hàng loạt`, sửa `custom_sql`, đảo chiều `Chuyển về Cần duyệt` / `Từ chối` (tự gỡ khỏi kệ học viên).<br>&nbsp;&nbsp;4. **Bộ đề tuần**: Kho câu hỏi `Approved` chưa lên kệ, gom **Nhóm đề (`Question Groups`)** kéo thả / tick chọn & phát hành 1 chạm (`append_active` / `new_weekly_set`), gỡ/sắp xếp câu, mở/đóng bộ đề.<br>&nbsp;&nbsp;5. **Ngân hàng đề**: Danh sách kho đề (`Retire` tự gỡ khỏi kệ tuần & đồng bộ nháp / `Restore`), bộ lọc **Có báo lỗi** và hộp thoại **Xem góp ý** xử lý 4 hướng (`rework`, `return_needs_human`, `retire`, `dismiss`).<br>• **`/settings` (`Cấu hình` — góc phải thanh điều hướng)**: 11 tham số hệ thống (9 tham số chỉnh sửa được + 2 hằng khóa an toàn `solve.consensus`, `review.checklist_enabled`). |

![Quy trình Kiểm định Kép & Xuất bản Linh hoạt](docs/diagrams/dual-model-pipeline.svg)

---

## 2. Cấu Trúc Thư Mục Dự Án

```text
sqlarena-ai/
├── AGENTS.md / CLAUDE.md          # Sổ tay vận hành chung cho AI Agents (<100 dòng)
├── CHANGELOG.md                   # Lịch sử phiên bản chi tiết (v1.0.0 -> v2.7.0)
├── Dockerfile                     # Python 3.12 non-root runtime (UID 10001)
├── docker-compose.yml             # 4 containers: postgres (PG17), backend, worker, frontend (Nginx)
├── start.sh                       # Khởi chạy nhanh (--local / --docker / --vps)
├── scripts/
│   ├── deploy-vps.sh              # Triển khai Docker 1 lệnh (Local/VPS) + Rollback LKG
│   └── set-apithat-key.sh         # Nạp khóa https://apithat.dev/keys bảo mật Secret-Blind
├── backend/                       # FastAPI + SQLAlchemy 2.x Core + Alembic (0001..0007) + 88 Pytest
├── ai/                            # Model A, Model B, AST Validator (pglast) + 104 Unittests
├── frontend/                      # Next.js 16 App Router (5 routes) + DESIGN.md + Nginx reverse proxy
├── unit_tests/                    # 47 file UT mô phỏng 1:1 (42 Py + 5 TS, 210+12 tests, 99% cov, không cần Docker)
├── postgre/                       # Khởi tạo PostgreSQL 17 (sqlarena_app, enterprise_db 16 bảng, sqlarena_db)
├── question_create/               # Quy tắc 6 nhóm kỹ năng S1–S6 & 5 miền nghiệp vụ
└── docs/                          # LAW.md, ARCHITECTURE.md, WBS.md, DECISIONS.md, REVIEW.md, api/OPENAPI_V1.md
```

---

## 3. Hướng Dẫn Khởi Chạy Nhanh (`Docker Compose`)

### Bước 1: Cấu hình khóa `https://apithat.dev/keys` *(tùy chọn — cần khi chạy Sinh đề AI & Live AI SQL Coach)*
```bash
./scripts/set-apithat-key.sh
```
*(Hoặc đăng nhập quyền Admin và nhập khóa ẩn trực tiếp tại `/admin` -> tab **Sinh đề AI**).*

### Bước 2: Khởi chạy toàn bộ 4 container bằng Docker
```bash
./scripts/deploy-vps.sh
```
- **Lưu ý xung đột cổng `8000`**: Nếu cổng `8000` trên máy đang bận bởi dịch vụ khác, chạy:
  ```bash
  DOCKER_BUILDKIT=0 COMPOSE_DOCKER_CLI_BUILD=0 BACKEND_HOST_PORT=8001 docker compose up --build -d
  ```
- **Truy cập ứng dụng**:
  - Cổng Web thống nhất: **`http://127.0.0.1:3000`** *(Nginx reverse proxy `/api/v1/*` cùng nguồn tới `backend:8000`; cổng `:4000` là alias tương đương)*.
  - Tài liệu Swagger API: **`http://127.0.0.1:8000/api/docs`** *(hoặc `:8001/api/docs` nếu đổi `BACKEND_HOST_PORT`)*.
- **Tài khoản khởi tạo mẫu từ `seed-demo`** *(có thể tự đăng ký tài khoản Học viên mới ngay tại tab **Đăng ký**)*:
  - Quản trị viên (`role = admin`): `admin` / `admin123`
  - Học viên mẫu (`role = learner`): `hocvien` / `hocvien123`

---

## 4. Bộ Kiểm Chứng Tự Động (Đã Xác Minh `Exit 0`)

- **Standalone Mirrored Unit Tests (`210` Py + `12` TS — `99%` Py / `100%` TS coverage, không cần Docker)**:
  ```bash
  .venv/bin/pytest unit_tests -q
  node --test unit_tests/frontend/src/lib/*_test.ts unit_tests/frontend/src/components/*_test.ts
  ```
- **Backend Integration Pytest (`88` tests trên PostgreSQL 17 thật)**:
  ```bash
  (cd backend && TEST_ENTERPRISE_PASSWORD=sqlarena_ro ../.venv/bin/pytest -q)
  ```
- **AI Engine Unittests (`104` tests trên PostgreSQL 17 thật)**:
  ```bash
  (cd ai && AI_PROVIDER=ollama ARENA_DB_PASSWORD=postgres CATALOG_DB_PASSWORD=postgres ENTERPRISE_DB_PASSWORD=sqlarena_ro ../.venv/bin/python -m unittest discover -s . -p "test_*.py" -q)
  ```
- **Frontend Static Export Build (`8/8` static routes)**:
  ```bash
  (cd frontend && npm run build)
  ```
- **Hồ sơ kiểm toán chi tiết**: Xem [`docs/WBS.md`](docs/WBS.md), [`docs/REVIEW.md`](docs/REVIEW.md) và [`unit_tests/README.md`](unit_tests/README.md).
