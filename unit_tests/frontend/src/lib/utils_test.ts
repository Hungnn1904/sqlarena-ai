/**
 * Unit tests cho `frontend/src/lib/utils.ts` (`cn` Tailwind class merger)
 * Chạy trực tiếp: `node --test unit_tests/frontend/src/lib/utils_test.ts`
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { cn } from '../../../../frontend/src/lib/utils.ts';

test('cn merges conditional class names and resolves Tailwind conflicts deterministically', () => {
  assert.equal(cn('px-2 py-1', false && 'hidden', 'px-4'), 'py-1 px-4');
  assert.equal(cn(['text-sm', null, undefined], { 'font-bold': true, italic: false }), 'text-sm font-bold');
});
