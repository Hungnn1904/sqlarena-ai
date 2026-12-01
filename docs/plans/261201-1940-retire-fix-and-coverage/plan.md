# 🇬🇧 Plan: Retire Shelf Removal, Rejected Draft Sync & >95% Unit/Functional Test Coverage (`261201-1940`)  
🇻🇳 *(Kế hoạch: Sửa nút Loại bỏ gỡ đề khỏi Làm bài + chuyển sang Từ chối ở Duyệt đề & Nâng Coverage kiểm thử >95% kèm Bảng 2.11)*

## 1. 🇬🇧 Scope & Acceptance Criteria  
*(🇻🇳 1. Phạm vi & Tiêu chí Nghiệm thu)*

- 🇬🇧 **Task 1 — Fix `Loại bỏ (Retire)` Flow**: Clicking `2. Loại bỏ (Retire)` (or `Thu hồi` in `Ngân hàng đề`) atomically removes the question from `live.weekly_set_items` (re-indexing `1..N` so it disappears immediately from `Làm bài`), marks `live.questions.status = 'retired'`, transitions the linked `draft.question_drafts` row (synthesizing one if `source_draft_id IS NULL`) to `status = 'rejected'` in Tab `Duyệt đề`, and heals any pre-existing voided/retired items on startup.  
  🇻🇳 *(Nhiệm vụ 1 — Sửa luồng `Loại bỏ (Retire)`: Bấm `2. Loại bỏ (Retire)` hoặc `Thu hồi` sẽ gỡ ngay câu hỏi khỏi `Làm bài`, đánh lại thứ tự `1..N`, chuyển `live.questions` sang `retired`, đồng thời chuyển bản nháp tương ứng sang trạng thái `rejected` tại tab `Duyệt đề`, kèm tự động làm sạch các câu đã loại bỏ trước đó khi khởi động.)*

- 🇬🇧 **Task 2 — >90% (Target >=95%) Coverage Screenshot & Capstone Table 2.11**: Measure real `coverage.py` / `pytest-cov` across `backend/app`, expand unit/functional tests covering all 15 scenarios in **Table 2.11** until total coverage exceeds **95%**, generate a visual HTML/PNG coverage report screenshot, and deliver the complete **Table 2.11** test specification & results.  
  🇻🇳 *(Nhiệm vụ 2 — Coverage >90% hướng tới >=95% kèm ảnh chụp & Bảng 2.11: Đo `pytest-cov` thực tế trên `backend/app`, bổ sung test bao phủ đủ 15 chức năng trong Bảng 2.11 đạt trên **95%**, xuất ảnh chụp báo cáo coverage sắc nét và thiết kế hoàn chỉnh Bảng 2.11 cho báo cáo đồ án.)*

---

## 2. 🇬🇧 Phases  
*(🇻🇳 2. Các giai đoạn thực thi)*

- [x] 🇬🇧 **Phase 01 — Fix `Retire` -> Remove from `Làm bài` + Move to `rejected` in `Duyệt đề` (`phase-01-retire-shelf-and-rejected-sync.md`)** (`2026-12-01 19:47`)  
  🇻🇳 *(Giai đoạn 01 — Sửa nút Loại bỏ: biến mất khỏi Làm bài và rơi vào trạng thái Từ chối ở tab Duyệt đề)*

- [x] 🇬🇧 **Phase 02 — >95% Unit/Functional Coverage, Screenshot Artifact & Table 2.11 (`phase-02-coverage-95pct-and-table-2-11.md`)** (`2026-12-01 20:28`)  
  🇻🇳 *(Giai đoạn 02 — Nâng Coverage kiểm thử trên 95%, xuất ảnh chụp báo cáo Coverage & hoàn thiện Bảng 2.11)*

---

## 3. 🇬🇧 Resume From Here  
*(🇻🇳 3. Điểm tiếp tục công việc)*

- 🇬🇧 Active Phase: `Completed` (`2026-12-01 20:28` — `87 passed`, `95.13%` coverage across `backend/app`, Table 2.11 & screenshot rendered).  
  🇻🇳 *(Giai đoạn đang chạy: `Đã hoàn tất` lúc `2026-12-01 20:28` — `87 passed`, độ bao phủ đạt `95.13%`, đã xuất ảnh báo cáo Coverage và Bảng 2.11.)*
