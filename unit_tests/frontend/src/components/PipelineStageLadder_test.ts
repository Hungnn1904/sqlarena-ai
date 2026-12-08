/**
 * Unit tests cho nội dung các bước kiểm duyệt trong `frontend/src/components/PipelineStageLadder.tsx`
 * Chạy trực tiếp: `node --test unit_tests/frontend/src/components/PipelineStageLadder_test.ts`
 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const EXPECTED_LABELS: Array<[string, string]> = [
  ['1.1', 'Nhận lược đồ bảng, cột và quan hệ khóa chính–khóa ngoại'],
  ['1.2', 'Nhận kỹ năng mục tiêu (S1–S6), độ khó và các câu hỏi tham khảo tương ứng'],
  ['1.3', 'Sinh đề bài tiếng Việt và xác định các cột đầu ra'],
  ['2.1', 'Kiểm tra các bảng có liên kết hợp lệ và không vượt quá giới hạn'],
  ['2.3', 'Phát hiện câu hỏi gần giống'],
  ['3.1', 'Nhận đề bài và quy tắc tạo truy vấn chỉ đọc'],
  ['3.3', 'Kiểm tra câu SQL hợp lệ và thực thi thử trên PostgreSQL'],
  ['4.2', 'So sánh kết quả giữa các lời giải'],
  ['5.2', 'Tổng hợp kết quả kiểm duyệt'],
];

test('PIPELINE_STAGE_CATALOG uses plain Vietnamese sub-step labels and Model sinh đề / Model duyệt đề names', () => {
  const srcPath = path.resolve(import.meta.dirname, '../../../../frontend/src/components/PipelineStageLadder.tsx');
  const src = fs.readFileSync(srcPath, 'utf8');
  for (const [code, label] of EXPECTED_LABELS) {
    assert.ok(
      src.includes(`code: '${code}', label: '${label}'`),
      `Missing expected sub-step ${code}: ${label}`
    );
  }
  assert.ok(src.includes("short: '1. Model sinh đề'"), 'Expected stage 1 short label to be 1. Model sinh đề');
  assert.ok(src.includes("short: '3. Model duyệt đề'"), 'Expected stage 3 short label to be 3. Model duyệt đề');
  assert.ok(!src.includes("short: '1. Model A'"), 'Stage 1 must not display 1. Model A');
  assert.ok(!src.includes("short: '3. Model B'"), 'Stage 3 must not display 3. Model B');
});
