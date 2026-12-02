# 🇬🇧 Plan: Exhaustive Mirrored Unit Test Coverage (`>95%` Towards `100%`) Across `backend/` & `ai/` (`261202-2243`)  
🇻🇳 *(Kế hoạch: Mở rộng toàn diện Unit Test mô phỏng thư mục nguồn phủ mọi file & nhánh logic đạt `>95%` tiến sát `100%`)*

## 1. 🇬🇧 Scope & Acceptance Criteria  
*(🇻🇳 1. Phạm vi & Tiêu chí Nghiệm thu)*

- 🇬🇧 **Root Cause of `34%` Report**: Running standalone `pytest unit_tests --cov=backend --cov=ai` previously only covered selected guard helpers while leaving DB-orchestrated functions in `ai/{main,review,validator}.py` (`12%`–`35%`), `backend/app/routers/*.py`, `backend/app/{cli,db,main,seed,worker}.py`, and full service flows uncovered.  
  🇻🇳 *(Nguyên nhân báo cáo mới đạt `34%`: bộ `unit_tests/` trước đó mới chỉ test các hàm kiểm tra biên nhỏ lẻ, chưa viết test cho toàn bộ các file điều phối và nhánh xử lý lớn trong `ai/{main,review,validator}.py` và `backend/`.)*

- 🇬🇧 **Zero-Trick Full File & Branch Coverage (`>=95%` Standalone UT)**: Add mirrored `<module>_test.py` files for **every** Python module in `backend/` and `ai/`, covering every function, `if/else` branch, exception handler, and boundary case (with cross-platform `tmp_path`, zero `/tmp` POSIX hardcoding, and `<500` LOC per file) so `pytest unit_tests --cov=backend --cov=ai --cov-config=unit_tests/.coveragerc` exceeds **`95%`** standalone on both Windows and macOS without Docker.  
  🇻🇳 *(Không dùng mẹo ẩn file nguồn: viết đủ file `<module>_test.py` tương ứng 1:1 cho mọi module trong `backend/` và `ai/`, phủ tối đa mọi dòng và nhánh `if/else` để chạy độc lập trên cả Windows và macOS không cần Docker vẫn đạt **`>=95%` tiến sát `100%`**.)*

---

## 2. 🇬🇧 Phases  
*(🇻🇳 2. Các giai đoạn thực thi)*

- [x] 🇬🇧 **Phase 01 — Full Line/Branch Coverage for `ai/*` (`unit_tests/ai/*_test.py` >=95%) (`phase-01-ai-full-ut.md`)** (`2026-12-02 23:06` — `98%` coverage, `82 passed`)  
  🇻🇳 *(Giai đoạn 01 — Phủ toàn diện dòng & nhánh cho `ai/{context_policy,validator,main,review}.py` đạt `98%`)*

- [x] 🇬🇧 **Phase 02 — Full Line/Branch Coverage for `backend/` Core, Routers, Pipeline & Services (`>=96%`) (`phase-02-backend-full-ut.md`)** (`2026-12-02 23:06` — `99.9%` coverage, `124 passed`)  
  🇻🇳 *(Giai đoạn 02 — Bổ sung đủ file `*_test.py` và phủ mọi nhánh cho toàn bộ `backend/sql_run_api.py` và `backend/app/**` đạt `99.9%`)*

- [x] 🇬🇧 **Phase 03 — Combined Verification (`>=95%`), Windows/macOS Guide, Audit & Sync (`phase-03-verify-and-sync.md`)** (`2026-12-02 23:15` — `99%` Python + `100%` TS coverage, all gates `PASS`)  
  🇻🇳 *(Giai đoạn 03 — Kiểm chứng tổng thể `99%`, cập nhật hướng dẫn Windows/macOS, chụp ảnh báo cáo Coverage mới, kiểm toán `code-reviewer` và đồng bộ Git)*

---

## 3. 🇬🇧 Resume From Here  
*(🇻🇳 3. Điểm tiếp tục công việc)*

- 🇬🇧 Active Phase: `Completed` (`2026-12-02 23:15` — all 3 phases verified at `99%` standalone coverage across `backend/` + `ai/`).  
  🇻🇳 *(Giai đoạn hiện tại: `Đã hoàn tất` lúc `2026-12-02 23:15` — toàn bộ 3 giai đoạn đạt `99%` độ bao phủ độc lập.)*
