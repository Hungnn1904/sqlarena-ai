# Kiến Trúc Hệ Thống, Đăng Nhập Tập Trung `RBAC` & Adaptive AI Router (`docs/ARCHITECTURE.md`)

> Kết hợp sơ đồ vector SVG (`docs/diagrams/*.svg`) và sơ đồ Mermaid an toàn tuyệt đối trên Dark Mode (`0` khối nền sáng `rect rgb(2xx,...)`).

## 1. Kiến Trúc Cổng Web Thống Nhất (5 Routes), Phân Quyền `RBAC` & Adaptive Gateway

![Sơ đồ kiến trúc SQLArena AI](diagrams/system-architecture.svg)

```mermaid
flowchart TD
    Browser["Trình duyệt Người dùng (Single Login + 0.5s View Transition)<br/>http://HOST:3000 (/, /progress, /leaderboard, /admin, /settings)"]
    Nginx["Container sqlarena-frontend<br/>Nginx Reverse Proxy (:3000 & :4000) + Next.js 16 Static SPA"]
    FastAPI["Container sqlarena-backend<br/>FastAPI :8000 (PBKDF2 + Sliding 30d JWT RBAC)"]
    Worker["Container sqlarena-worker<br/>Fenced Lease Daemon (SKIP LOCKED + Heartbeat)"]
    Router["Adaptive Model Stability Router<br/>Laplace Ranking + Cooldown Circuit-Breaker + Fallback"]
    PG["Container sqlarena-postgres<br/>PostgreSQL 17 (sqlarena_app 0001..0007 + enterprise_db + sqlarena_db)"]
    Gateway["API Thật Gateway (https://apithat.dev/v1)<br/>Model sinh đề (A) + Model duyệt đề (B, k=3) + Live AI SQL Coach"]

    Browser -->|"SPA Routes (/, /progress, /leaderboard, /admin, /settings)"| Nginx
    Nginx -->|"Same-Origin proxy_pass http://backend:8000/api/v1/*"| FastAPI
    FastAPI -->|"SQLAlchemy Core (core, draft, live)"| PG
    FastAPI -->|"Read-Only Sandbox (sqlarena_ai_ro -> enterprise_db)"| PG
    FastAPI -->|"Live AI SQL Coach & Key Probe"| Router
    Worker -->|"Per-Skill Claim & Lease Fencing"| PG
    Worker -->|"5-Stage / 15-Substep Synthesis & Calibrated Review"| Router
    Router -->|"SSE JSON Schema + Instant Fallback"| Gateway
```

### Giải thích Đời thực → Vận hành Kỹ thuật (`Real-Life Analogy -> Tech Operation`)
- **Một Sảnh Lễ Tân Duy Nhất, Phân Tầng Bằng Thẻ Từ (`Unified Login + 5-Route RBAC`)**: Sinh viên và Giảng viên đều đăng nhập tại 1 sảnh duy nhất (`http://<HOST>:3000/`). Hệ thống kiểm tra băm `PBKDF2-HMAC-SHA256`, cấp thẻ JWT trượt 30 ngày (`/auth/refresh`): thẻ Học viên (`learner`) mở `/`, `/progress`, `/leaderboard` (chặn `/admin`, `/settings`); thẻ Quản trị viên (`admin`) mở toàn bộ 3 tầng học viên **cộng thêm** `/admin` và góc phải `/settings`.
- **Kho Chờ Lên Kệ & Công Tắc Thu Hồi Nguyên Tử (`Ready Pool <-> Published Shelf`)**: Đề đạt `approved` vào kho `Chưa có trên kệ` (`live.questions status='ready'`). Admin chủ động gom nhóm (`Question Groups`) và bấm `Đăng` trong `Bộ đề tuần`. Khi bấm `Chuyển về Cần duyệt`, `Từ chối` hoặc `Retire`, hệ thống gỡ khỏi kệ Học viên và đánh lại số thứ tự `1..N` trong cùng 1 transaction.
- **Bộ Điều Phối Tuyến Bay Thích Ứng (`Adaptive Model Stability Router`)**: Thay vì khóa cứng 1 model dễ nghẽn `429`/`503`, `model_router.py` chấm điểm độ ổn định Laplace từng model trên `apithat.dev`, tự bật `cooldown` với model vừa lỗi và chuyển mạch tức thì sang model khỏe nhất cho cả Sinh đề/Duyệt đề lẫn Live AI SQL Coach.

---

## 2. Quy Trình Sinh Đề Theo Kỹ Năng, Kiểm Định Kép & Phát Hành

![Quy trình Kiểm định Kép & Phát hành](diagrams/dual-model-pipeline.svg)

- **Thang tiến độ 5 chặng / 15 bước con (`PipelineStageLadder`)**: Hiển thị trạng thái trực tiếp bằng tiếng Việt tự nhiên (`Model sinh đề` / `Model duyệt đề`), không lộ tên model nội bộ hay thuật ngữ kỹ thuật thô.
- **Hồ sơ nghiệm thu 5 khối (`draft_dossier.py` & `nearest_match.py`)**: Kết luận tổng thể, Độ mới & xem trước câu gần giống nhất (`core`/`live`/`draft`), Đồng thuận Model duyệt đề (`%`), Checklist tiêu chuẩn, và Cảnh báo bẫy sư phạm (`NULL`, `1-N`).

---

## 3. Ma Trận Đa Luồng & Tình Huống Biên Thực Chiến (`Multi-Flow & Production Scars`)

| Nhóm tình huống | Kịch bản lỗi / Race Condition thực tế | Cơ chế phòng vệ trong Codebase |
| :--- | :--- | :--- |
| **1. Per-Skill Quota & Auto Domain Rotation** | Admin đặt đồng thời nhiều kỹ năng `S1–S6` trong 1 lượt sinh đề không chỉ định chủ đề. | `POST /admin/generation-jobs` khóa `pg_advisory_xact_lock` kiểm trần ngân sách ngày, tách job theo `skill_quantities` và tự xoay vòng 5 miền nghiệp vụ (`enterprise_db`). |
| **2. Reversible Approval & Retire Sync** | Đề đang mở trên kệ bị Admin bấm `Chuyển về Cần duyệt`, `Từ chối` hoặc `Retire`, sau đó duyệt lại. | `return-needs-human`, `reject`, `retire` xóa khỏi `live.weekly_set_items`, đánh lại `position = 1..N` liên tục và đồng bộ trạng thái `draft`/`live`; duyệt lại dùng `ON CONFLICT (source_draft_id)` khôi phục an toàn. |
| **3. Concurrency Race & Lease Loss** | 2 worker bốc trùng job hoặc worker chậm quá hạn lease rồi cố ghi đè kết quả cũ. | Hàng đợi `FOR UPDATE SKIP LOCKED` + luồng `Heartbeat` gia hạn định kỳ + fencing token `lease_version` (`LeaseLost` hủy ghi đè). |
| **4. Gateway 429/503 & Transient Syntax** | Model trên `apithat.dev` quá tải, trả JSON cụt hoặc 1/3 mẫu giải lỗi cú pháp thoáng qua. | `model_router.py` xoay vòng nhóm `gpt-6` theo điểm Laplace + `cooldown` + fallback tức thì; `REVIEW_REPAIR_ROUNDS=1`; chế độ `calibrated` duyệt khi `>=2/3` mẫu hợp lệ đồng thuận 100% (`0` mẫu đối kháng). |
| **5. Grading Type Drift & SQL Injection** | Kết quả `COUNT`/`INT`/`FLOAT`/`INTERVAL`/`bytes` lệch kiểu chuỗi JSON, hoặc học viên chèn DDL/DML/comment `--`. | `_canonical_cell()` chuẩn hóa mọi kiểu số/thời gian nhưng giữ nguyên chuỗi mã số `0` đầu (`"00123"`); `_strip_sql_comments()` + `pglast` + `READ ONLY` chặn mọi thao tác ghi. |
| **6. Feedback Spam, BOLA & Uncapped Lists** | Học viên chưa làm bài đã vote/comment, xóa bình luận người khác, hoặc Admin có `>100` bản nháp bị cắt mất. | Bắt buộc `>= 1` submission (`409 SUBMISSION_REQUIRED`); xóa comment kiểm chủ sở hữu/Admin (`403`); `drainPaginatedItems()` nạp đủ mọi trang nháp không bị kẹt trần `100`. |
| **7. VPS Unicode Path & Port Collision** | Đường dẫn máy có dấu tiếng Việt gây lỗi Docker BuildKit; cổng `8000`/`5432`/`3000` đang bận. | `start.sh` & `deploy-vps.sh` tự bật `DOCKER_BUILDKIT=0` khi đường dẫn chứa non-ASCII, hỗ trợ ghi đè `BACKEND_HOST_PORT` / `POSTGRES_HOST_PORT` / `FRONTEND_HOST_PORT` và khóa PG vào `127.0.0.1`. |
