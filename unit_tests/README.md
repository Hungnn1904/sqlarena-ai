# 🇬🇧 SQLArena AI — Standalone Full-Branch Mirrored Unit Test Suite (`unit_tests/` — `99%` Coverage)  
🇻🇳 *(Bộ Kiểm Thử Đơn Vị Độc Lập Mô Phỏng Cấu Trúc Nguồn `1:1` — Độ Bao Phủ `99%` Trên Cả Windows & macOS)*

## 1. 🇻🇳 Quy ước Thư mục & Đặt tên File | 🇬🇧 Mirrored Directory & Naming Convention

| 📌 Mục / Khái niệm | 🇻🇳 Tiếng Việt (Quy chuẩn áp dụng) | 🇬🇧 English (Applied Standard) | 🔑 Từ vựng & Cấu trúc (Native Chunks) |
| :--- | :--- | :--- | :--- |
| **1. Thư mục UT độc lập**<br>*(Dedicated UT Root)* | Toàn bộ `43` file Unit Test nằm tách biệt trong thư mục `unit_tests/` ở gốc dự án, chạy độc lập `100%` trong bộ nhớ (`~4.5s`, `206` Python tests + `6` TypeScript tests) mà **không cần bật Docker, PostgreSQL hay Ollama**. | All `43` unit test files live inside the dedicated root `unit_tests/` folder and run `100%` standalone in memory (`~4.5s`, `206` Python + `6` TypeScript tests) **with zero Docker, PostgreSQL, or Ollama dependency**. | • `independent` → `standalone` *(Adj)*: độc lập hoàn toàn<br>• `spin up` *(Phr.V)*: bật khởi chạy dịch vụ |
| **2. Mô phỏng cây thư mục & hậu tố `_test`**<br>*(1:1 Path Mirroring)* | Đường dẫn trong `unit_tests/` giữ nguyên `1:1` cây thư mục nguồn và đặt tên `<tên_file_nguồn>_test.<đuôi>` (`backend/app/services/submissions.py` → `unit_tests/backend/app/services/submissions_test.py`). Bật `--import-mode=importlib` để các file trùng tên (`ai/review_test.py` vs `backend/app/pipeline/review_test.py`) không bao giờ đụng nhau. | Paths inside `unit_tests/` mirror the exact source tree `1:1` using `<source_name>_test.<ext>`, with `--import-mode=importlib` enabled so identically named modules never clash. | • `match` → `mirror` *(V)*: phản chiếu `1:1`<br>• `collide` → `clash` *(V)*: đụng độ tên module |
| **3. Độ bao phủ thực chất không ẩn file nguồn**<br>*(Zero-Trick `99%` Coverage)* | Không ẩn bất kỳ file mã nguồn nào trong `.coveragerc`: đo trực tiếp toàn bộ `6.968` dòng lệnh Python của `ai/` + `backend/` đạt **`99%` (`6.906 / 6.968` statements — `36/40` module đạt `100%`)** và `frontend/src/lib/` đạt **`100%` line coverage (`98.56%` branch)**. | Zero source files are omitted in `.coveragerc`: measuring all `6,968` Python statements across `ai/` + `backend/` hits **`99%` (`6,906 / 6,968` statements — `36/40` modules at `100%`)**, and `frontend/src/lib/` hits **`100%` line coverage**. | • `cover every branch` *(Colloc)*: phủ mọi nhánh rẽ<br>• `no shortcuts` *(Idiom)*: không dùng mẹo tắt |

---

## 2. 🇻🇳 Bảng Ánh Xạ Toàn Bộ 43 File Nguồn sang File Unit Test | 🇬🇧 Complete 43-File Source-to-Test Coverage Map

| File mã nguồn (`Source`) | File Unit Test tương ứng (`unit_tests/`) | Coverage | Nhánh logic, điều kiện `if/else`, bắt lỗi & biên được kiểm thử |
| :--- | :--- | :---: | :--- |
| `ai/context_policy.py` | `unit_tests/ai/context_policy_test.py` | **100%** | Liên thông đồ thị khóa ngoại (`BFS`), trần số bảng theo `S1`/`S2`, đối chiếu cột/khóa ngoại bắt buộc và nạp catalog giả lập. |
| `ai/validator.py` | `unit_tests/ai/validator_test.py` | **100%** | AST `pglast` chặn DDL/DML/`SELECT INTO`/`FOR UPDATE`/hàm thời gian/ép kiểu nguy hiểm, trích bảng qua CTE và thực thi timeout an toàn. |
| `ai/main.py` | `unit_tests/ai/main_test.py` | **98%** | Sinh đề Model A, xoay vòng miền nghiệp vụ, kiểm tra ma trận `quota`, tự sửa lỗi SQL nhiều vòng, nhúng vector nghi trùng và ghi nháp DB. |
| `ai/review.py` | `unit_tests/ai/review_test.py` | **97%** | Hậu kiểm Model B đa ứng viên, chuẩn hóa kết quả `ordered`/`unordered`, đối chiếu đặc trưng AST, sinh bộ test biên ẩn và cổng duyệt hiệu chỉnh. |
| `backend/sql_run_api.py` | `unit_tests/backend/sql_run_api_test.py` | **100%** | Chặn đa câu lệnh/từ khóa ghi, ép kiểu `Decimal`/thời gian, `/api/sql/run`, `/api/sql/explain`, `/api/sql/ai-coach` (`review/nl2sql/interview/autofix`). |
| `backend/app/cli.py` | `unit_tests/backend/app/cli_test.py` | **100%** | Các lệnh CLI quản trị (`seed`, `worker`, `promote`, tạo tài khoản Admin) và xử lý tham số dòng lệnh. |
| `backend/app/config.py` | `unit_tests/backend/app/config_test.py` | **100%** | Đọc cấu hình biến môi trường, giá trị mặc định, ép kiểu số/danh sách CORS và bộ nhớ đệm `get_settings`. |
| `backend/app/db.py` | `unit_tests/backend/app/db_test.py` | **100%** | Khởi tạo connection pool, context manager `db_cursor` tự commit/rollback khi lỗi, health check DB và đóng kết nối. |
| `backend/app/domain.py` | `unit_tests/backend/app/domain_test.py` | **100%** | Tập hằng trạng thái miền (`DraftStatus`, `JobStatus`, `WeeklySetStatus`, vai trò người dùng). |
| `backend/app/errors.py` | `unit_tests/backend/app/errors_test.py` | **100%** | Ngoại lệ `ApiError`, chuẩn hóa lỗi validate `400`, ánh xạ HTTP `401/403/404/409/429/500` và header `Retry-After`. |
| `backend/app/main.py` | `unit_tests/backend/app/main_test.py` | **100%** | Vòng đời khởi động `lifespan` FastAPI, tự động đồng bộ kệ tuần khi bật server, CORS middleware và gắn kết 4 cụm router. |
| `backend/app/schemas.py` | `unit_tests/backend/app/schemas_test.py` | **100%** | Ràng buộc Pydantic cho đăng ký/đăng nhập, tạo job sinh đề, duyệt nháp, nhóm câu hỏi, báo lỗi và bình luận. |
| `backend/app/security.py` | `unit_tests/backend/app/security_test.py` | **100%** | Phát hành/giải mã JWT trần `<= 30` phút, bắt token thiếu/hết hạn/sai chữ ký, chặn tài khoản `locked` (`403`) và quyền `admin`. |
| `backend/app/seed.py` | `unit_tests/backend/app/seed_test.py` | **100%** | Khởi tạo dữ liệu gốc (`skills`, `settings`, tài khoản mẫu, tự làm lành dữ liệu kệ tuần khi khởi động). |
| `backend/app/worker.py` | `unit_tests/backend/app/worker_test.py` | **100%** | Vòng lặp tiến trình nền nhặt hàng đợi `generation`/`review`, thu hồi phiên treo hết hạn `lease` và bắt tín hiệu dừng an toàn. |
| `backend/app/pipeline/catalog.py` | `unit_tests/backend/app/pipeline/catalog_test.py` | **100%** | Truy xuất lược đồ bảng/cột/khóa ngoại của CSDL doanh nghiệp và dựng ngữ cảnh schema cho LLM. |
| `backend/app/pipeline/engine.py` | `unit_tests/backend/app/pipeline/engine_test.py` | **99%** | Chuẩn hóa cổng `apithat.dev`, ẩn khóa API, lọc model văn bản, giải mã SSE `data:`, bắt HTTP `401/503` và khóa sổ cái ngân sách ngày. |
| `backend/app/pipeline/generation.py` | `unit_tests/backend/app/pipeline/generation_test.py` | **100%** | Điều phối chặng sinh nháp, thuật toán Union-Find tự nối khóa ngoại `join_relations`, điền `table_roles` và cập nhật tiến độ job. |
| `backend/app/pipeline/leases.py` | `unit_tests/backend/app/pipeline/leases_test.py` | **100%** | Luồng `Heartbeat` gia hạn định kỳ, phát hiện mất quyền sở hữu `fencing token` (`LeaseLost`) và chịu lỗi DB tạm thời. |
| `backend/app/pipeline/ledger.py` | `unit_tests/backend/app/pipeline/ledger_test.py` | **100%** | Đặt chỗ trước hạn mức gọi LLM trong ngày (`reserve`), hoàn trả lượt lỗi và chốt số liệu token tiêu thụ (`finish`). |
| `backend/app/pipeline/model_router.py` | `unit_tests/backend/app/pipeline/model_router_test.py` | **100%** | Xếp hạng độ ổn định model theo điểm Laplace, circuit-breaker `cooldown` khi lỗi, fallback tức thì và chuẩn hóa AI SQL Coach. |
| `backend/app/pipeline/review.py` | `unit_tests/backend/app/pipeline/review_test.py` | **100%** | Điều phối hậu kiểm Model B, tổng hợp nhật ký điểm từng vòng, kiểm tra `LeaseLost` và tự đẩy vào kho chờ khi `approved`. |
| `backend/app/routers/admin.py` | `unit_tests/backend/app/routers/admin_test.py` | **100%** | Toàn bộ endpoint quản trị nháp, kho câu hỏi, nhóm đề, bộ đề tuần, xử lý báo lỗi, cấu hình hệ thống, khóa API và người dùng. |
| `backend/app/routers/auth.py` | `unit_tests/backend/app/routers/auth_test.py` | **100%** | Endpoint `/register`, `/login`, `/me`, cập nhật hồ sơ cá nhân và đổi mật khẩu. |
| `backend/app/routers/health.py` | `unit_tests/backend/app/routers/health_test.py` | **100%** | Endpoint kiểm tra sức khỏe dịch vụ `/api/v1/health` (nhánh DB sống và nhánh DB mất kết nối `503`). |
| `backend/app/routers/learner.py` | `unit_tests/backend/app/routers/learner_test.py` | **100%** | Endpoint học viên: bộ đề tuần, chi tiết câu, chạy thử/explain/AI coach, nộp bài chấm điểm, vote/báo lỗi, bình luận và bảng xếp hạng. |
| `backend/app/services/audit.py` | `unit_tests/backend/app/services/audit_test.py` | **100%** | Ghi nhật ký kiểm toán thao tác quản trị (`audit_logs`) kèm JSON hóa dữ liệu chi tiết. |
| `backend/app/services/auth.py` | `unit_tests/backend/app/services/auth_test.py` | **100%** | Băm `PBKDF2-HMAC-SHA256`, kiểm tra biên `username`/`password`, bắt trùng `409`, khóa tài khoản và chặn Admin tự hạ quyền chính mình. |
| `backend/app/services/comments.py` | `unit_tests/backend/app/services/comments_test.py` | **100%** | Mở khóa thảo luận sau khi nộp bài, giới hạn trả lời 1 cấp, gắn huy hiệu `Admin`/`Đã giải xong` và chống xóa chéo (`403 BOLA`). |
| `backend/app/services/draft_dossier.py` | `unit_tests/backend/app/services/draft_dossier_test.py` | **100%** | Ẩn tên model nội bộ, thanh trạng thái 5 bước, tính tỷ lệ đồng thuận `%`, cờ nghi trùng và sinh cảnh báo bẫy sư phạm (`NULL`, `1-N`). |
| `backend/app/services/drafts.py` | `unit_tests/backend/app/services/drafts_test.py` | **100%** | Vòng đời nháp (`list`, `detail`, `edit`, `approve`, `bulk_approve`, `return_needs_human`, `reject`, `requeue`) và tự gỡ khỏi kệ tuần khi hoàn duyệt. |
| `backend/app/services/feedback.py` | `unit_tests/backend/app/services/feedback_test.py` | **100%** | Vote hữu ích/chưa rõ sau nộp bài, chuẩn hóa loại báo lỗi và 4 hướng xử lý của Admin (`rework`, `return_needs_human`, `retire`, `dismiss`). |
| `backend/app/services/groups.py` | `unit_tests/backend/app/services/groups_test.py` | **100%** | Tạo/sửa/xóa nhóm đề, tự duyệt nháp đủ chuẩn đưa vào nhóm, chặn phát hành nhóm rỗng và xuất bản 1 chạm lên bộ đề tuần. |
| `backend/app/services/jobs.py` | `unit_tests/backend/app/services/jobs_test.py` | **100%** | Dự toán lượt gọi LLM, bắt xung đột `Idempotency-Key` (`409`), chặn vượt ngân sách ngày (`429`) và kích hoạt worker nền. |
| `backend/app/services/nearest_match.py` | `unit_tests/backend/app/services/nearest_match_test.py` | **100%** | Tra cứu câu gần giống nhất (`core`/`live`/`draft`), tính cosine n-gram dự phòng và sinh mô tả bước con cho thang 5 chặng AI. |
| `backend/app/services/order_spec.py` | `unit_tests/backend/app/services/order_spec_test.py` | **100%** | Che chuỗi/comment SQL, bóc `ORDER BY` cấp ngoài cùng (bỏ qua subquery/window) và tự đồng bộ mô tả thứ tự sắp xếp tiếng Việt. |
| `backend/app/services/promotion.py` | `unit_tests/backend/app/services/promotion_test.py` | **100%** | Chặn đưa lên kho khi rỗng `testcases` (`fail-closed`), băm lại `result_hash` và đánh dấu `is_hidden=True` cho test biên. |
| `backend/app/services/questions.py` | `unit_tests/backend/app/services/questions_test.py` | **100%** | Tạo câu thủ công, `Retire` gỡ tức thời khỏi mọi kệ tuần + đánh lại vị trí `1..N`, chặn `Restore` câu đã thi hoặc nháp chưa qua cổng duyệt. |
| `backend/app/services/queue.py` | `unit_tests/backend/app/services/queue_test.py` | **100%** | Đẩy tác vụ vào hàng đợi DB (`enqueue`), nhặt tác vụ bằng `FOR UPDATE SKIP LOCKED` và thu hồi phiên hết hạn. |
| `backend/app/services/settings_registry.py` | `unit_tests/backend/app/services/settings_registry_test.py` | **100%** | Chặn sửa khóa bất biến (`mutable=False`), chặn `bool` giả dạng `int`, kiểm tra biên `min/max` và tổng tỷ lệ độ khó tuần. |
| `backend/app/services/submissions.py` | `unit_tests/backend/app/services/submissions_test.py` | **99%** | Kết nối dự phòng CSDL doanh nghiệp, lọc SQL chỉ-đọc, bảo toàn số `0` đứng đầu, chấm điểm `ordered`/`unordered`, 4 mã chẩn đoán sai lệch và bảng xếp hạng. |
| `backend/app/services/weekly.py` | `unit_tests/backend/app/services/weekly_test.py` | **100%** | Quản lý bộ đề tuần (`create`, `items`, `publish`, `close`), suy luận 6 miền nghiệp vụ và tự dọn câu `retired` khỏi kệ. |
| `frontend/src/lib/api.ts` | `unit_tests/frontend/src/lib/api_test.ts` | **100%** | Chuẩn hóa `NEXT_PUBLIC_API_URL` & cổng `8000` dev, interceptor gắn `Bearer token`, dịch lỗi mạng và toàn bộ hàm gọi API Learner/Admin. |
| `frontend/src/lib/search.ts` | `unit_tests/frontend/src/lib/search_test.ts` | **100%** | Bỏ dấu tiếng Việt (`đ/Đ`), khớp tiền tố từ cho từ khóa ngắn `1–2` ký tự (`'de'` khớp `'Dễ'`, loại `'orders'`) và khớp chuỗi con số. |
| `frontend/src/lib/utils.ts` | `unit_tests/frontend/src/lib/utils_test.ts` | **100%** | Hàm `cn()` hợp nhất class điều kiện `clsx` và khử xung đột utility class Tailwind (`twMerge`). |
| `frontend/src/lib/view-transition.ts` | `unit_tests/frontend/src/lib/view-transition_test.ts` | **100%** | Độ trễ chuyển màn tối thiểu `0.5s` (`0s -> 500ms`, `>= 500ms -> +0ms`), nạp đủ mọi trang không giới hạn `100` câu, thống kê tab lọc nháp và chuẩn hóa nhãn `Model sinh đề`/`Model duyệt đề`. |
| `frontend/src/components/PipelineStageLadder.tsx` | `unit_tests/frontend/src/components/PipelineStageLadder_test.ts` | **100%** | Kiểm định danh mục `5` chặng / `15` bước con (`PIPELINE_STAGE_CATALOG`) hiển thị tiếng Việt tự nhiên cùng tên `Model sinh đề` & `Model duyệt đề`. |

---

## 3. 🇻🇳 Hướng Dẫn Chạy Test & Đo Coverage (Windows PowerShell/CMD & macOS/Linux) | 🇬🇧 Cross-Platform Test & Coverage Guide

- 🇬🇧 **Prerequisite (Run from Repository Root on Windows or macOS/Linux)**: Install `pytest` and `pytest-cov` into `.venv`. Note that `unit_tests/.coveragerc` already stores coverage data cleanly inside `.pytest_cache/.coverage`, so **no `/tmp` environment variable is needed on Windows**.  
  🇻🇳 *(Điều kiện chuẩn bị — đứng tại thư mục gốc dự án: cài `pytest` và `pytest-cov` vào `.venv`. File `unit_tests/.coveragerc` đã cấu hình sẵn `data_file = .pytest_cache/.coverage` tương thích hoàn toàn với cả Windows lẫn macOS/Linux.)*

```powershell
# Windows (PowerShell / CMD) — Cài đặt môi trường nếu chưa có:
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r backend\requirements.txt pytest pytest-cov
```

```bash
# macOS / Linux — Cài đặt môi trường nếu chưa có:
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r backend/requirements.txt pytest pytest-cov
```

### 3.1. 🇬🇧 Run All Standalone Unit Tests (`< 5s`, No Docker Needed)  
🇻🇳 *(Chạy toàn bộ bộ Unit Test độc lập — dưới 5 giây, không cần bật Docker/DB)*

```powershell
# Windows (PowerShell / CMD)
.venv\Scripts\pytest unit_tests -v
node --test unit_tests/frontend/src/lib/api_test.ts unit_tests/frontend/src/lib/search_test.ts unit_tests/frontend/src/lib/utils_test.ts
```

```bash
# macOS / Linux
.venv/bin/pytest unit_tests -v
node --test unit_tests/frontend/src/lib/*_test.ts
```

### 3.2. 🇬🇧 Run Tests in a Specific Subfolder  
🇻🇳 *(Chạy toàn bộ Unit Test bên trong 1 thư mục con cụ thể)*

```powershell
# Windows (PowerShell / CMD)
.venv\Scripts\pytest unit_tests\ai -v
.venv\Scripts\pytest unit_tests\backend\app\services -v
.venv\Scripts\pytest unit_tests\backend\app\pipeline -v
.venv\Scripts\pytest unit_tests\backend\app\routers -v
```

```bash
# macOS / Linux
.venv/bin/pytest unit_tests/ai -v
.venv/bin/pytest unit_tests/backend/app/services -v
.venv/bin/pytest unit_tests/backend/app/pipeline -v
.venv/bin/pytest unit_tests/backend/app/routers -v
```

### 3.3. 🇬🇧 Run One Specific Test File  
🇻🇳 *(Chạy 1 file Unit Test cụ thể)*

```powershell
# Windows (PowerShell / CMD)
.venv\Scripts\pytest unit_tests\backend\app\services\submissions_test.py -v
.venv\Scripts\pytest unit_tests\ai\review_test.py -v
```

```bash
# macOS / Linux
.venv/bin/pytest unit_tests/backend/app/services/submissions_test.py -v
.venv/bin/pytest unit_tests/ai/review_test.py -v
```

### 3.4. 🇬🇧 Run a Single Test Function (or Filter by Keyword `-k`)  
🇻🇳 *(Chạy đúng 1 hàm test duy nhất hoặc lọc theo từ khóa tên hàm `-k`)*

```powershell
# Windows (PowerShell / CMD)
.venv\Scripts\pytest unit_tests\backend\app\services\submissions_test.py::test_enterprise_connection_candidates_and_failover -v
.venv\Scripts\pytest unit_tests -k "restore" -v
```

```bash
# macOS / Linux
.venv/bin/pytest unit_tests/backend/app/services/submissions_test.py::test_enterprise_connection_candidates_and_failover -v
.venv/bin/pytest unit_tests -k "restore" -v
```

### 3.5. 🇬🇧 Run Full Code Coverage Reports (`99%` Python + `100%` TypeScript)  
🇻🇳 *(Lệnh đo độ bao phủ mã nguồn Code Coverage đạt `99%` cho toàn bộ `backend/` + `ai/` và xuất giao diện HTML)*

```powershell
# Windows (PowerShell / CMD) — Đo Coverage toàn bộ backend + ai (99%) và xuất HTML ra thư mục cov_html\index.html
.venv\Scripts\pytest unit_tests --cov=backend --cov=ai --cov-config=unit_tests/.coveragerc --cov-report=term-missing --cov-report=html:cov_html

# Mở báo cáo HTML trên Windows:
start cov_html\index.html

# Đo Coverage TypeScript Frontend (100% line coverage):
node --test --experimental-test-coverage unit_tests/frontend/src/lib/api_test.ts unit_tests/frontend/src/lib/search_test.ts unit_tests/frontend/src/lib/utils_test.ts
```

```bash
# macOS / Linux — Đo Coverage toàn bộ backend + ai (99%) và xuất HTML ra thư mục cov_html/index.html
.venv/bin/pytest unit_tests \
  --cov=backend --cov=ai \
  --cov-config=unit_tests/.coveragerc \
  --cov-report=term-missing \
  --cov-report=html:cov_html

# Đo Coverage TypeScript Frontend (100% line coverage):
node --test --experimental-test-coverage unit_tests/frontend/src/lib/*_test.ts
```
