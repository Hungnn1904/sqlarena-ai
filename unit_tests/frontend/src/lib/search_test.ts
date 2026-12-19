/**
 * Unit tests cho `frontend/src/lib/search.ts`
 * Chạy trực tiếp bằng Node.js tích hợp sẵn: `node --test unit_tests/frontend/src/lib/search_test.ts`
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { matchesVisibleRecord, normalizeSearchText } from '../../../../frontend/src/lib/search.ts';

test('normalizeSearchText strips Vietnamese accents and normalizes đ/Đ', () => {
  assert.equal(normalizeSearchText('  Đơn hàng & Quản lý Kho  '), 'don hang & quan ly kho');
  assert.equal(normalizeSearchText(null), '');
  assert.equal(normalizeSearchText(undefined), '');
});

test('matchesVisibleRecord enforces 1-2 char word-prefix vs >=3 char or numeric substring rules', () => {
  const fields = ['SQL23', 'Đếm đơn hàng theo phòng ban', 'Dễ', ['orders', 'departments']];

  // Rỗng hoặc khoảng trắng -> khớp toàn bộ
  assert.equal(matchesVisibleRecord('   ', ...fields), true);

  // Token số ('2') khớp chuỗi con trong 'SQL23'
  assert.equal(matchesVisibleRecord('2', ...fields), true);

  // Token ngắn 2 chữ ('de') chỉ khớp tiền tố từ ('Dễ' / 'departments'), KHÔNG khớp giữa từ 'or[de]rs'
  assert.equal(matchesVisibleRecord('de', 'SQL1', 'orders'), false);
  assert.equal(matchesVisibleRecord('de', 'SQL1', 'Dễ'), true);

  // Đa từ khóa không dấu ('don hang sql23') phải thỏa mãn đồng thời (AND)
  assert.equal(matchesVisibleRecord('don hang sql23', ...fields), true);
  assert.equal(matchesVisibleRecord('don hang sql99', ...fields), false);

  // Mã bài tường minh ('SQL1') chỉ khớp đúng 'SQL1', KHÔNG lọt 'SQL10'..'SQL19'
  assert.equal(matchesVisibleRecord('SQL1', 'SQL1', 'Liệt kê khách hàng'), true);
  assert.equal(matchesVisibleRecord('SQL1', 'SQL10', 'Liệt kê đơn hàng'), false);
  assert.equal(matchesVisibleRecord('sql2', 'SQL2', 'Top sản phẩm'), true);
  assert.equal(matchesVisibleRecord('sql2', 'SQL20', 'Top sản phẩm'), false);
});
