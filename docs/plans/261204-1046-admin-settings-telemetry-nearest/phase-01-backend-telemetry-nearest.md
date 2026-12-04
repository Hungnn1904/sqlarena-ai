# 🇬🇧 Phase 01 — Backend Nearest-Question Resolver & Sub-Step Progress Telemetry  
🇻🇳 *(Giai đoạn 01 — Tra cứu Câu Gần Giống Nhất & Dữ Liệu Tiến Trình Bước Con Chi Tiết)*

- 🇬🇧 **Status**: `Completed` (`2026-12-04 10:49` — `nearest_match.py` + `draft_dossier.py` verified)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-04 10:49`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Create `backend/app/services/nearest_match.py` (`161` LOC) resolving `duplicate_of` / `closest_question` / `nearest_id` across `core.source_questions`, `live.questions`, and `draft.question_drafts` (with live 3–4 char n-gram cosine similarity fallback when `closest_question` is absent) plus rich 5-stage sub-step progress metadata (`progress_pct`, `detail_message`), and wire into `backend/app/services/draft_dossier.py` (`483` LOC) (`2026-12-04 10:49`).  
    🇻🇳 *(Tạo `backend/app/services/nearest_match.py` giải quyết triệt để tra cứu câu gần giống nhất trên `core.source_questions`, `live.questions`, `draft.question_drafts` kèm tính toán tương đồng dự phòng và dữ liệu mô tả chi tiết từng bước con cho 5 chặng pipeline.)*

- 🇬🇧 **Verify**: `.venv/bin/pytest unit_tests/backend/app/services/draft_dossier_test.py -q`  
  🇻🇳 *(Lệnh kiểm chứng: chạy `pytest unit_tests/backend/app/services/draft_dossier_test.py -q` đạt `exit 0`.)*

- 🇬🇧 **Resume From Here**: Implement `nearest_match.py` and wire into `draft_dossier.py`.  
  🇻🇳 *(Điểm tiếp nối: Viết `nearest_match.py` và nối vào `draft_dossier.py`.)*
