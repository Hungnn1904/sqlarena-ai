# 🇬🇧 SQLArena AI — Standalone Mirrored Unit Test Suite (`unit_tests/`)  
🇻🇳 *(Bộ Kiểm Thử Đơn Vị Độc Lập Mô Phỏng Cấu Trúc Thư Mục Nguồn — `unit_tests/`)*

## 1. 🇻🇳 Quy ước Thư mục & Đặt tên File | 🇬🇧 Mirrored Directory & Naming Convention

| 📌 Mục / Khái niệm | 🇻🇳 Tiếng Việt (Quy chuẩn áp dụng) | 🇬🇧 English (Applied Standard) | 🔑 Từ vựng & Cấu trúc (Native Chunks) |
| :--- | :--- | :--- | :--- |
| **1. Thư mục UT độc lập**<br>*(Dedicated UT Root)* | Toàn bộ Unit Test được đặt tách biệt trong thư mục `unit_tests/` ở gốc dự án, chạy độc lập trong bộ nhớ (`~1.5s`) mà **không cần bật Docker hay PostgreSQL**. | All unit tests live inside the dedicated root `unit_tests/` folder and run standalone in memory (`~1.5s`) **with zero Docker or PostgreSQL dependency**. | • `independent` → `standalone` *(Adj)*: độc lập hoàn toàn<br>• `spin up` *(Phr.V)*: bật khởi chạy dịch vụ |
| **2. Mô phỏng cây thư mục & hậu tố `_test`**<br>*(1:1 Path Mirroring)* | Đường dẫn bên trong `unit_tests/` giữ nguyên cấu trúc thư mục của mã nguồn gốc và đặt tên theo mẫu `<tên_file_nguồn>_test.<đuôi>` (ví dụ: `backend/app/services/submissions.py` → `unit_tests/backend/app/services/submissions_test.py`), bật `--import-mode=importlib` để các file trùng tên cơ sở như `ai/review_test.py` và `backend/app/pipeline/review_test.py` không bao giờ đụng nhau. | Paths inside `unit_tests/` mirror the exact source tree 1:1 using `<source_name>_test.<ext>`, with `--import-mode=importlib` enabled so identically named modules like `ai/review_test.py` and `backend/app/pipeline/review_test.py` never collide. | • `match` → `mirror` *(V)*: phản chiếu 1:1<br>• `collide` → `clash` *(V)*: đụng độ tên module |

---

## 2. 🇻🇳 Bảng Ánh Xạ 26 File Nguồn sang File Unit Test & Phân Loại Logic | 🇬🇧 26-File Source-to-Test Mapping & Logic Audit

| File mã nguồn (`Source`) | File Unit Test tương ứng (`unit_tests/`) | Nhánh logic, điều kiện `if/else`, bắt lỗi & biên được kiểm thử |
| :--- | :--- | :--- |
| `backend/sql_run_api.py` | `unit_tests/backend/sql_run_api_test.py` | Chặn comment SQL, đa câu lệnh `;`, từ khóa ghi/xóa (`INSERT/UPDATE/DELETE/DROP`), ép kiểu `Decimal`/ngày giờ và bắt `TypeError`. |
| `backend/app/errors.py` | `unit_tests/backend/app/errors_test.py` | Ánh xạ ngoại lệ `ApiError`, lỗi validate `400`, mã HTTP `401/403/404/418` và lỗi hệ thống `500` kèm header `Retry-After`. |
| `backend/app/security.py` | `unit_tests/backend/app/security_test.py` | Trần thời hạn JWT `<= 30` phút, bắt token thiếu/hết hạn/sai chữ ký, kiểm tra tài khoản `locked` (`403`) và quyền `admin` (`RBAC`). |
| `backend/app/pipeline/engine.py` | `unit_tests/backend/app/pipeline/engine_test.py` | Chuẩn hóa URL `apithat.dev`, ẩn khóa API, lọc model phi văn bản, đọc luồng SSE `data:`, bắt HTTP `401/503` và sổ cái `llm_context` (`fail-closed`). |
| `backend/app/pipeline/generation.py` | `unit_tests/backend/app/pipeline/generation_test.py` | Thuật toán Union-Find tự bù kết nối khóa ngoại `join_relations`, điền `table_roles` mặc định và bù cột FK vào `required_columns`. |
| `backend/app/pipeline/leases.py` | `unit_tests/backend/app/pipeline/leases_test.py` | Luồng `Heartbeat` gia hạn định kỳ, phát hiện mất quyền sở hữu `fencing token` (`LeaseLost`) và chịu lỗi DB tạm thời. |
| `backend/app/pipeline/review.py` | `unit_tests/backend/app/pipeline/review_test.py` | Chuyển đổi dòng dữ liệu sang engine Model B, tổng hợp điểm từng chặng `review_logs`, kiểm tra `LeaseLost` và chỉ `promote` khi `approved`. |
| `backend/app/services/auth.py` | `unit_tests/backend/app/services/auth_test.py` | Băm/kiểm chứng `PBKDF2-HMAC-SHA256`, biên độ dài `username`/`password`, trùng `email`/`username` (`409`), chặn Admin tự khóa/hạ quyền chính mình. |
| `backend/app/services/order_spec.py` | `unit_tests/backend/app/services/order_spec_test.py` | Ẩn chuỗi nháy đơn/kép/dollar-quote & comment, tách `ORDER BY` cấp ngoài cùng (bỏ qua subquery/window) và đồng bộ câu mô tả sắp xếp tiếng Việt. |
| `backend/app/services/promotion.py` | `unit_tests/backend/app/services/promotion_test.py` | Chặn `promote` khi rỗng `testcases` (`fail-closed`), tính lại `result_hash` khi đổi `compare_mode` và gắn `is_hidden=True` cho bộ test biên. |
| `backend/app/services/submissions.py` | `unit_tests/backend/app/services/submissions_test.py` | Lọc comment SQL an toàn, bảo toàn mã có số `0` đứng đầu (`'00125'`), đối chiếu `ordered`/`unordered` và 4 mã chẩn đoán (`COLUMN/ROW/ORDER/VALUE_MISMATCH`). |
| `backend/app/services/settings_registry.py` | `unit_tests/backend/app/services/settings_registry_test.py` | Chặn sửa khóa bất biến (`mutable=False`), chặn `bool` giả dạng `int`, biên `min/max`/`hard_max` và phân bổ độ khó bộ đề tuần. |
| `backend/app/services/draft_dossier.py` | `unit_tests/backend/app/services/draft_dossier_test.py` | Ẩn tên model nội bộ, máy trạng thái tiến trình 5 bước, tính tỷ lệ đồng thuận `%`, cờ nghi trùng và sinh cảnh báo bẫy sư phạm (`NULL`, `1-N`). |
| `backend/app/services/drafts.py` | `unit_tests/backend/app/services/drafts_test.py` | Chuyển trạng thái kiểm duyệt (`edit`, `requeue`, `return_needs_human`, `reject`) và phân loại lý do bỏ qua khi duyệt hàng loạt (`bulk_approve`). |
| `backend/app/services/weekly.py` | `unit_tests/backend/app/services/weekly_test.py` | Suy luận tự động 6 miền nghiệp vụ doanh nghiệp và gỡ câu hỏi khỏi kệ `published`/`draft` kèm đánh lại thứ tự `1..N` khi `Retire`. |
| `backend/app/services/feedback.py` | `unit_tests/backend/app/services/feedback_test.py` | Ánh xạ nhãn báo lỗi tiếng Việt -> mã chuẩn, chặn vote khi chưa nộp bài (`409`) và chặn SQL sửa lại trả về `0` dòng. |
| `backend/app/services/comments.py` | `unit_tests/backend/app/services/comments_test.py` | Mở khóa bình luận sau nộp bài (Admin được miễn), giới hạn trả lời 1 cấp, gán huy hiệu và chống xóa chéo bình luận người khác (`403 BOLA`). |
| `backend/app/services/jobs.py` | `unit_tests/backend/app/services/jobs_test.py` | Công thức dự toán lượt gọi LLM, phát hiện xung đột `Idempotency-Key` (`409`) và chặn vượt trần ngân sách ngày (`429 Retry-After`). |
| `backend/app/services/questions.py` | `unit_tests/backend/app/services/questions_test.py` | Chặn khôi phục câu hỏi đã từng phát hành (`409 QUESTION_ALREADY_USED`) và chặn vượt cổng kiểm duyệt khi nháp đang ở `needs_human`. |
| `backend/app/services/groups.py` | `unit_tests/backend/app/services/groups_test.py` | Tách câu hỏi thiếu vs. chưa `ready`, chặn xóa nhóm đã mở và chặn phát hành nhóm rỗng (`EMPTY_GROUP`) hoặc câu thuộc tuần đã đóng. |
| `ai/context_policy.py` | `unit_tests/ai/context_policy_test.py` | Kiểm tra liên thông đồ thị khóa ngoại (`BFS`), giới hạn số bảng theo kỹ năng `S1`/`S2` và phát hiện thiếu cột/khóa ngoại trong câu hỏi sinh ra. |
| `ai/validator.py` | `unit_tests/ai/validator_test.py` | Phân tích AST `pglast` chặn `DELETE`, `SELECT INTO`, `FOR UPDATE`, `CURRENT_DATE`, `now()`, `pg_sleep`, ép kiểu `::regclass` và trích xuất bảng/cột qua CTE. |
| `ai/review.py` | `unit_tests/ai/review_test.py` | Chuẩn hóa số/thời gian/byte, so sánh tập kết quả `ordered` vs. `unordered`, trích xuất đặc trưng AST (`JOIN`, `CTE`, `OVER`) và kiểm tra biên cấu hình. |
| `ai/main.py` | `unit_tests/ai/main_test.py` | Ràng buộc ma trận kỹ năng × độ khó (`quota > 0`) và kiểm tra thứ tự ngưỡng trùng lặp `0 <= review <= high <= 1`. |
| `frontend/src/lib/search.ts` | `unit_tests/frontend/src/lib/search_test.ts` | Bỏ dấu tiếng Việt (`đ/Đ`), quy tắc khớp tiền tố từ cho từ khóa ngắn `1–2` ký tự (`'de'` khớp `'Dễ'`, không khớp nhầm `'orders'`) và khớp chuỗi con số. |
| `frontend/src/lib/api.ts` | `unit_tests/frontend/src/lib/api_test.ts` | Chuẩn hóa `NEXT_PUBLIC_API_URL` (cắt dấu `/` thừa), trích xuất thông báo lỗi lồng nhau từ Backend và dịch lỗi mất kết nối mạng (`ERR_NETWORK`). |

- 🇬🇧 **Intentionally Skipped Pure Infrastructure / Declarative Wrapper Files (Covered by PostgreSQL Integration Suite `backend/tests/`)**: `__init__.py`, `backend/app/{config,domain,schemas,main,db,seed,cli,worker}.py`, `backend/app/routers/*.py` (1-line FastAPI route wrappers), `backend/app/pipeline/{catalog,ledger}.py`, `backend/app/services/{audit,queue}.py` (pure SQL query wrappers), and `frontend/src/lib/{hooks,utils}.ts` (React hook / Tailwind `clsx` glue).  
  🇻🇳 *(Các file chủ động không viết UT giả lập vì chỉ chứa khai báo tĩnh, hằng số, wrapper route 1 dòng hoặc truy vấn SQL thuần không có nhánh rẽ nghiệp vụ — toàn bộ nhóm này đã được kiểm thử thực tế trên PostgreSQL 17 tại `backend/tests/`.)*

---

## 3. 🇻🇳 Hướng Dẫn Chạy Test & Đo Coverage (Đầy Đủ Các Lệnh) | 🇬🇧 Complete Test & Coverage Command Guide

- 🇬🇧 **Prerequisite (Run from Repository Root)**: Ensure `.venv` has `pytest` and `pytest-cov` installed (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r backend/requirements.txt pytest pytest-cov`).  
  🇻🇳 *(Điều kiện chuẩn bị — đứng tại thư mục gốc dự án: đảm bảo môi trường ảo `.venv` đã cài đặt `pytest` và `pytest-cov`.)*

### 3.1. 🇬🇧 Run All Standalone Unit Tests (`< 2s`, No Docker Needed)  
🇻🇳 *(Chạy toàn bộ bộ Unit Test độc lập — dưới 2 giây, không cần bật Docker/DB)*

```bash
# Python Unit Tests (Backend + AI Engine)
.venv/bin/pytest unit_tests -v

# Frontend TypeScript Unit Tests (Node.js native test runner)
node --test unit_tests/frontend/src/lib/*_test.ts
```

### 3.2. 🇬🇧 Run Tests in a Specific Subfolder  
🇻🇳 *(Chạy toàn bộ Unit Test bên trong 1 thư mục con cụ thể)*

```bash
# Chỉ chạy UT của tầng Backend Services
.venv/bin/pytest unit_tests/backend/app/services -v

# Chỉ chạy UT của tầng Backend Pipeline (Engine, Generation, Leases, Review)
.venv/bin/pytest unit_tests/backend/app/pipeline -v

# Chỉ chạy UT của khối AI Engine (Model A / Validator / Model B)
.venv/bin/pytest unit_tests/ai -v

# Chỉ chạy UT của khối Frontend Lib
node --test unit_tests/frontend/src/lib/*_test.ts
```

### 3.3. 🇬🇧 Run One Specific Test File  
🇻🇳 *(Chạy 1 file Unit Test cụ thể)*

```bash
.venv/bin/pytest unit_tests/backend/app/services/submissions_test.py -v
.venv/bin/pytest unit_tests/ai/validator_test.py -v
node --test unit_tests/frontend/src/lib/search_test.ts
```

### 3.4. 🇬🇧 Run a Single Test Function (or Filter by Keyword `-k`)  
🇻🇳 *(Chạy đúng 1 hàm test duy nhất hoặc lọc theo từ khóa tên hàm `-k`)*

```bash
# Cách 1: Chỉ định chính xác đường_dẫn_file::tên_hàm_test
.venv/bin/pytest unit_tests/backend/app/services/submissions_test.py::test_compare_result_and_diagnose_mismatch_cover_all_four_failure_modes -v

# Cách 2: Lọc nhanh mọi bài test có chứa từ khóa (ví dụ "restore" hoặc "bola")
.venv/bin/pytest unit_tests -k "restore" -v
```

### 3.5. 🇬🇧 Run Code Coverage Reports (Python + TypeScript + Full PostgreSQL Suite)  
🇻🇳 *(Lệnh chạy đo độ bao phủ mã nguồn Code Coverage — Bản nhanh không cần DB, Bản TypeScript & Bản toàn trình trên PostgreSQL 17)*

```bash
# 1) Đo Coverage nhanh từ bộ Python Unit Test độc lập (bao gồm cả backend/app, backend/sql_run_api.py và ai/)
COVERAGE_FILE=/tmp/.coverage_ut .venv/bin/pytest unit_tests \
  --cov=backend --cov=ai \
  --cov-config=unit_tests/.coveragerc \
  --cov-report=term-missing

# 2) Xuất báo cáo giao diện HTML trực quan của bộ Unit Test ra /tmp/cov_ut_html/index.html
COVERAGE_FILE=/tmp/.coverage_ut .venv/bin/pytest unit_tests \
  --cov=backend --cov=ai \
  --cov-config=unit_tests/.coveragerc \
  --cov-report=html:/tmp/cov_ut_html

# 3) Đo Coverage trực tiếp cho các module TypeScript Frontend
node --test --experimental-test-coverage unit_tests/frontend/src/lib/*_test.ts

# 4) Chạy toàn bộ Integration/Functional Suite + Đo Full Backend Coverage (>95%) khi đã bật PostgreSQL 17 Docker
(cd backend && COVERAGE_FILE=/tmp/.coverage_full ../.venv/bin/pytest \
  --cov=app --cov-report=term-missing --cov-report=html:/tmp/sqlarena_cov_html -q)
```
