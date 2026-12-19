# Architectural Decision Records (`docs/DECISIONS.md`)

> Ghi nhận các quyết định thiết kế trọng yếu và sự đánh đổi kỹ thuật của đồ án **SQLArena AI**.

## ADR-001: Tách Biệt Kho Đề Đã Duyệt (`Ready Staging Pool`) Khỏi Kệ Đang Mở (`Live Shelf`)
- **Bối cảnh**: Phiên bản cũ tự động chèn từng câu vừa `approved` trong `promotion.promote()` thẳng vào bộ đề đang mở, làm lộ đề lẻ tẻ ra màn hình học viên và chiếm mất `UNIQUE(question_id)` khiến bộ đề mới bị thiếu câu hỏi.
- **Quyết định**: Ngắt auto-insert tại `promotion.promote()`. Bổ sung `live.question_groups` + `live.question_group_items` (`0004_question_groups.sql`) để Giảng viên gom nhóm bằng kéo thả / tick hàng loạt rồi phát hành nguyên khối (`append_active` hoặc `new_weekly_set`). Khi `return-needs-human`, `reject` hoặc `retire`, hệ thống gỡ nguyên tử khỏi mọi bộ đề tuần và đánh lại vị trí `1..N`.
- **Đánh đổi**: Thêm 2 bảng nhẹ nhưng bảo toàn 100% bộ kiểm thử `weekly_sets` và trao quyền kiểm soát tuyệt đối thời điểm phát hành đề cho Giảng viên.

## ADR-002: Kiểm Duyệt Hiệu Chỉnh Hai Chế Độ (`Calibrated` vs `Strict`) & Chuẩn Hóa Kiểu Chấm Điểm
- **Bối cảnh**: Kiểm định tự động từng bị rớt oan bởi quy tắc hình thức (alias tiếng Anh ẩn không nêu trong đề, 1/3 mẫu vấp cú pháp JSON, cắt `max_tokens`), đồng thời chấm điểm lệch kiểu giữa chuỗi `"13"` và `int`/`Decimal`/`INTERVAL` từ `psycopg`.
- **Quyết định**: Giữ mặc định `calibrated=False` ở lõi `ai/review.py` (bảo toàn 104 unit tests gốc), kích hoạt `review.approval_mode = "calibrated"` ở Backend (với chốt chặn bất khả xâm phạm: AST chỉ đọc `pglast`, `row_count > 0` trên `enterprise_db`, `0` mẫu đối kháng, đồng bộ `ORDER BY` tiếng Việt và chống trùng `>= 0.72`). Áp dụng `_canonical_cell()` thống nhất chuẩn hóa số/thời gian nhưng bảo toàn chuỗi có số `0` đầu (`"00123"`).

## ADR-003: Định Tuyến Same-Origin Qua Nginx Reverse Proxy Cho VPS Không Có Domain
- **Bối cảnh**: Next.js `output: 'export'` đóng cứng biến `NEXT_PUBLIC_API_URL` lúc build; nếu trỏ `127.0.0.1:8000`, trình duyệt từ máy khác mở `http://<VPS_IP>:3000` sẽ lỗi `ERR_CONNECTION_REFUSED`.
- **Quyết định**: Cấu hình `frontend/nginx.conf` chuyển tiếp `location /api/` sang `http://backend:8000` nội bộ Docker trên cả cổng `:3000` và `:4000`, kết hợp `resolveApiBase()` trả `''` ở bản production và khóa PostgreSQL vào `127.0.0.1`.

## ADR-004: Quản Lý Khóa `apithat.dev` Secret-Blind & Tự Động Khám Phá Model
- **Bối cảnh**: Khóa API trên `https://apithat.dev/keys` thuộc nhiều nhóm kênh model khác nhau và tuyệt đối không được lộ trong log, UI hay Git.
- **Quyết định**: Triển khai `probe_apithat_key()` tự khám phá model khả dụng qua `/v1/models`, cung cấp 2 kênh nạp khóa ẩn (`./scripts/set-apithat-key.sh` và ô `password` tại `/admin` -> tab **Sinh đề AI**) và chỉ ghi bản che `sk-a...xxxx` vào nhật ký kiểm toán.

## ADR-005: Human-in-the-Loop Feedback & Thảo Luận 1 Cấp Chống Spam (`0006`, `0007`)
- **Bối cảnh**: Học viên cần kênh báo lỗi đề sai/khó hiểu và thảo luận cách giải SQL, nhưng nếu mở tự do sẽ phát sinh spam vote/comment hoặc lộ đáp án khi chưa tự làm bài.
- **Quyết định**: Yêu cầu `>= 1` lượt nộp bài (`409 SUBMISSION_REQUIRED`, miễn cho `role=admin`) mới được Vote, Báo lỗi (tối đa 1 báo lỗi `open` mỗi người/câu) và Bình luận (giới hạn 1 cấp trả lời kèm huy hiệu `Đã giải xong`/`Admin`, chống xóa chéo BOLA `403`). Admin xử lý báo lỗi qua 4 hướng tường minh (`rework`, `return_needs_human`, `retire`, `dismiss`) thay vì tự khóa câu hỏi.

## ADR-006: Bộ Định Tuyến Ổn Định Model Thích Ứng (`Adaptive Model Stability Router`)
- **Bối cảnh**: Gọi cố định 1 model trên gateway bên thứ ba dễ gặp `429`/`503` hoặc chậm cục bộ, làm đứt mạch sinh đề và làm chậm Live AI SQL Coach.
- **Quyết định**: Xây dựng `backend/app/pipeline/model_router.py` xếp hạng độ ổn định model theo điểm Laplace, tự bật `cooldown` circuit-breaker khi model lỗi và fallback tức thì sang model khỏe nhất trong pool `apithat.dev` (áp dụng chung cho cả Worker sinh/duyệt đề và `/api/v1/sql/ai-coach`).

## ADR-007: Bộ Kiểm Thử Đơn Vị Độc Lập Mô Phỏng `1:1` (`unit_tests/`, `99%` Coverage)
- **Bối cảnh**: Bộ integration test chạy trên PostgreSQL 17 thật tốn ~26s và đòi hỏi bật Docker, gây chậm vòng lặp phản hồi TDD trên máy sinh viên Windows/macOS.
- **Quyết định**: Tạo thư mục `unit_tests/` mô phỏng `1:1` toàn bộ `47` file test (`42` Python + `5` TypeScript cho `ai/`, `backend/`, `frontend/src/lib`, `PipelineStageLadder.tsx`) chạy trong bộ nhớ `< 5s` không cần Docker/DB, đạt `99%` statement coverage Python (`210` tests) và `100%` line coverage TypeScript (`12` tests), song song với bộ integration `88` pytest + `104` AI unittest trên PG17 thật.
