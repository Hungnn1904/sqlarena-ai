# 🇬🇧 Phase 02 — Full Unit Test Coverage for `backend/` (`>=96%`)  
🇻🇳 *(Giai đoạn 02 — Bổ sung đủ file `*_test.py` và phủ toàn diện `backend/` đạt tối thiểu 96%)*

- 🇬🇧 **Status**: `Completed` (`2026-12-02 23:06` — `99.9%` coverage across `backend/`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-02 23:06` — đạt `99.9%` trên toàn bộ `backend/`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Add mirrored `*_test.py` files for `backend/sql_run_api.py`, `backend/app/{cli,config,db,errors,main,schemas,security,seed,worker}.py`, `backend/app/routers/{admin,auth,health,learner}.py`, and `backend/app/pipeline/{catalog,engine,generation,leases,ledger,review}.py` (`>=96%` coverage, `<490` LOC per file) — `99.95%` (`1,858/1,859` stmts, `67 passed`) (`2026-12-02 23:03`).  
    🇻🇳 *(Tạo đủ các file `*_test.py` cho tầng gốc, routers và pipeline của `backend/` đạt độ bao phủ `>=96%`.)*

  - [x] 🇬🇧 Add & expand `unit_tests/backend/app/services/{audit,auth,comments,draft_dossier,drafts,feedback,groups,jobs,order_spec,promotion,questions,queue,settings_registry,submissions,weekly}_test.py` to `>=96%` coverage (`<490` LOC per file) — `99.84%` (`2,427/2,431` stmts, `57 passed`) (`2026-12-02 23:06`).  
    🇻🇳 *(Bổ sung và mở rộng toàn bộ 15 file `*_test.py` trong `unit_tests/backend/app/services/` đạt độ bao phủ `99.84%`.)*

- 🇬🇧 **Verify**: `.venv/bin/pytest unit_tests/backend --cov=backend --cov-config=unit_tests/.coveragerc --cov-fail-under=95 -q`  
  🇻🇳 *(Lệnh kiểm chứng: chạy `pytest unit_tests/backend --cov=backend` đạt `>=95%`.)*

- 🇬🇧 **Resume From Here**: Implement missing `*_test.py` files and expand service branch coverage.  
  🇻🇳 *(Điểm tiếp nối: Viết các file `*_test.py` còn thiếu và phủ hết các nhánh trong `services/`.)*
