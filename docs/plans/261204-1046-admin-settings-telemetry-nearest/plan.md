# 🇬🇧 Plan: Top-Right Admin Settings, Expandable 5-Stage Loading Ladder, Clean AI View & Nearest-Question Preview (`261204-1046`)  
🇻🇳 *(Kế hoạch: Tách Cấu hình lên góc phải cho Admin, Thang Loading chi tiết 5 chặng, Bỏ Nhật ký gọi AI & Hiển thị Câu gần giống nhất trong Duyệt đề)*

## 1. 🇬🇧 Scope & Acceptance Criteria  
*(🇻🇳 1. Phạm vi & Tiêu chí Nghiệm thu)*

- 🇬🇧 **1. Top-Right Admin-Only Settings (`/settings`)**: Remove `Cấu hình` from `/admin` sub-tabs; place a dedicated `Cấu hình` button at the top-right header (`AuthBar.tsx`) visible & accessible strictly to `role === 'admin'` (redirecting `role === 'learner'` to `/`).  
  🇻🇳 *(Gỡ tab `Cấu hình` khỏi thanh tab trong `Quản trị`, chuyển lên góc trên bên phải thanh điều hướng và khóa chặt phân quyền chỉ `admin` được thấy/truy cập.)*

- 🇬🇧 **2. Expandable 5-Stage Loading Progress Bar & Sub-Step Narrative**: Upgrade `JobActivePipelineBanner` and `DraftPipelineRowProgress` into an interactive loading progress ladder (`0%..100%`) showing sub-steps (`1.1..1.3` through `5.1..5.3`) and detailed live Vietnamese explanations of what `Model A`, `Validator`, `Model B`, `Đồng thuận`, and `Kiểm toán` are executing.  
  🇻🇳 *(Nâng cấp tiến trình sinh/duyệt đề thành thang loading trực quan kèm danh sách bước con và mô tả chi tiết công việc hệ thống đang thực thi ở từng chặng `Model A` → `Validator` → `Model B` → `Đồng thuận` → `Kiểm toán`.)*

- 🇬🇧 **3. Remove `Nhật ký gọi AI` Box**: Remove the bottom `Nhật ký gọi AI` panel from the `Sinh đề AI` tab (`AdminPortal.tsx`).  
  🇻🇳 *(Xóa bỏ khung `Nhật ký gọi AI` ở góc dưới bên phải giao diện `Sinh đề AI`.)*

- 🇬🇧 **4. Nearest-Question Comparison Card in Draft Review (`Block 2`)**: Fix `closest_question` / `duplicate_of` lookup (with live TF-IDF/n-gram fallback for legacy rows) and display the nearest question's ID, origin, similarity `%`, title, full prompt text, and toggleable SQL directly inside `2. Chỉ số độc bản & Chống trùng đề`.  
  🇻🇳 *(Khắc phục lỗi đọc khóa `closest_question`/`duplicate_of`, bổ sung tìm câu gần nhất dự phòng và hiển thị đầy đủ mã, tiêu đề, đề bài và SQL của câu gần giống nhất ngay trong mục `2. Chỉ số độc bản & Chống trùng đề`.)*

---

## 2. 🇬🇧 Phases  
*(🇻🇳 2. Các giai đoạn thực thi)*

- [x] 🇬🇧 **Phase 01 — Backend Nearest-Question Resolver & Rich Sub-Step Telemetry (`phase-01-backend-telemetry-nearest.md`)** (`2026-12-04 10:49` — `PASS`)  
  🇻🇳 *(Giai đoạn 01 — Xây module tra cứu câu gần giống nhất `nearest_match.py` và bổ sung tiến độ bước con chi tiết cho 5 chặng pipeline)*

- [x] 🇬🇧 **Phase 02 — Top-Right `/settings` Route, Expandable 5-Stage Loading Ladder, Clean `Sinh đề AI` & Nearest-Question Preview (`phase-02-frontend-settings-ladder-dossier.md`)** (`2026-12-04 10:55` — `PASS`)  
  🇻🇳 *(Giai đoạn 02 — Tách trang `/settings` góc trên phải chỉ dành cho Admin, dựng thang loading chi tiết 5 chặng, bỏ `Nhật ký gọi AI` và hiển thị thẻ xem câu gần giống nhất)*

- [x] 🇬🇧 **Phase 03 — Mirrored Unit Tests (`99%`), MyKit Gates, Independent Review & Git Sync (`phase-03-tests-gates-and-sync.md`)** (`2026-12-04 10:59` — `PASS`)  
  🇻🇳 *(Giai đoạn 03 — Bổ sung Unit Test đối xứng giữ vững `99%` coverage, chạy toàn bộ cổng MyKit + `code-reviewer`, commit và push `main` + `production`)*

---

## 3. 🇬🇧 Resume From Here  
*(🇻🇳 3. Điểm tiếp tục công việc)*

- 🇬🇧 Active Phase: `Completed` (`2026-12-04 10:59` — all 4 UX/Backend requirements verified).  
  🇻🇳 *(Giai đoạn hiện tại: `Đã hoàn tất` lúc `2026-12-04 10:59`.)*
