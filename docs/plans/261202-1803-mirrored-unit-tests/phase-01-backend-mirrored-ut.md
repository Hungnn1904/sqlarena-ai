# 🇬🇧 Phase 01 — Mirrored `unit_tests/backend/` Suite (`*_test.py`)  
🇻🇳 *(Giai đoạn 01 — Bộ Unit Test mô phỏng cấu trúc `backend/` kèm hậu tố `_test.py`)*

- 🇬🇧 **Status**: `Completed` (`2026-12-02 18:11`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-02 18:11`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Configure `unit_tests/pytest.ini` (`python_files = *_test.py`, `--import-mode=importlib`) and `unit_tests/conftest.py` (`sys.path` wiring for `backend/` and `ai/`, zero DB daemon required).  
    🇻🇳 *(Cấu hình `unit_tests/pytest.ini` và `unit_tests/conftest.py` nạp đường dẫn `backend/` + `ai/` chạy độc lập không cần DB thật.)*

  - [x] 🇬🇧 Create mirrored `*_test.py` unit test files for `backend/sql_run_api.py`, `backend/app/security.py`, `backend/app/errors.py`, `backend/app/pipeline/{engine,leases}_test.py`, and `backend/app/services/{auth,comments,draft_dossier,drafts,feedback,groups,jobs,order_spec,questions,settings_registry,submissions,weekly}_test.py`.  
    🇻🇳 *(Viết đầy đủ các file `*_test.py` tương ứng 1:1 với các file xử lý logic nghiệp vụ trong `backend/`.)*

- 🇬🇧 **Verify**: `.venv/bin/pytest -c unit_tests/pytest.ini unit_tests/backend -q`  
  🇻🇳 *(Lệnh kiểm chứng: chạy toàn bộ `unit_tests/backend` đạt `exit 0`.)*

- 🇬🇧 **Resume From Here**: Implement `unit_tests/pytest.ini`, `conftest.py`, and `unit_tests/backend/**/*_test.py`.  
  🇻🇳 *(Điểm tiếp nối: Viết cấu hình `pytest.ini` và các file `*_test.py` của `backend`.)*
