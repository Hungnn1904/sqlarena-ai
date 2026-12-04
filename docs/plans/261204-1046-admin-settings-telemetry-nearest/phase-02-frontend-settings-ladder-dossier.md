# 🇬🇧 Phase 02 — Top-Right Admin Settings, Expandable Loading Ladder & Nearest-Question Card  
🇻🇳 *(Giai đoạn 02 — Tách Cấu Hình Lên Góc Trên Phải, Thang Loading 5 Chặng & Thẻ Câu Gần Giống Nhất)*

- 🇬🇧 **Status**: `Completed` (`2026-12-04 10:55` — `next build` exit `0`)  
  🇻🇳 *(Trạng thái: Đã hoàn thành lúc `2026-12-04 10:55`.)*

- 🇬🇧 **Tasks**:  
  🇻🇳 *(Danh sách đầu việc:)*

  - [x] 🇬🇧 Add `/settings` route (`frontend/src/app/settings/page.tsx` + `AdminSettingsView.tsx`), add Admin-only top-right `Cấu hình` button in `AuthBar.tsx`, enforce RBAC redirect in `home-client.tsx`, remove `settings` sub-tab and `Nhật ký gọi AI` box from `AdminPortal.tsx`, extract `PipelineStageLadder.tsx` with animated loading progress bar + expandable sub-steps/narratives across all 5 stages, and render the nearest-question comparison card in `DraftTelemetryViews.tsx` (`2026-12-04 10:55`).  
    🇻🇳 *(Tạo trang `/settings` góc trên phải chỉ dành cho Admin, gỡ tab `Cấu hình` và khung `Nhật ký gọi AI` khỏi `AdminPortal.tsx`, dựng `PipelineStageLadder.tsx` hiển thị thang loading + chi tiết từng bước con từ `Model A` đến `Kiểm toán`, và hiển thị câu gần giống nhất trong `DraftTelemetryViews.tsx`.)*

- 🇬🇧 **Verify**: `(cd frontend && npm run build)`  
  🇻🇳 *(Lệnh kiểm chứng: build tĩnh Next.js `npm run build` đạt `exit 0`.)*

- 🇬🇧 **Resume From Here**: Run after Phase 01 passes.  
  🇻🇳 *(Điểm tiếp nối: Thực thi ngay sau khi Phase 01 hoàn tất.)*
