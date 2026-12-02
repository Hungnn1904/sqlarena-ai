# 🇬🇧 Phase 01 — Full Unit Test Coverage for `ai/` (`>=95%`)  
🇻🇳 *(Giai đoạn 01 — Phủ toàn bộ dòng & nhánh cho thư mục `ai/` đạt tối thiểu 95%)*

- 🇬🇧 **Status**: `Completed` (`2026-12-02 23:06` — `98%` coverage across `ai/*`, `82 passed`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-02 23:06` — đạt `98%` trên toàn bộ `ai/*`, `82 passed`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Expand `unit_tests/ai/{context_policy,validator,main,review}_test.py` (keeping each file `<490` LOC; splitting helpers only into `unit_tests/conftest.py` if needed) to cover `>=95%` of `ai/` (`2,678` statements -> `98%`: `context_policy.py` `100%`, `validator.py` `100%`, `main.py` `98%`, `review.py` `97%`) without requiring PostgreSQL or Ollama (`2026-12-02 23:06`).  
    🇻🇳 *(Mở rộng 4 file `*_test.py` trong `unit_tests/ai/` phủ `98%` trên tổng `2.678` câu lệnh của `ai/` mà không cần DB hay Ollama thật, mỗi file `<460` dòng.)*

- 🇬🇧 **Verify**: `.venv/bin/pytest unit_tests/ai --cov=ai --cov-config=unit_tests/.coveragerc --cov-fail-under=94 -q`  
  🇻🇳 *(Lệnh kiểm chứng: chạy `pytest unit_tests/ai --cov=ai` đạt tối thiểu `94%–95%+`.)*

- 🇬🇧 **Resume From Here**: Expand `unit_tests/ai/*_test.py`.  
  🇻🇳 *(Điểm tiếp nối: Viết mở rộng 4 file `unit_tests/ai/*_test.py`.)*
