/**
 * Unit tests cho `frontend/src/lib/api.ts` (`resolveApiBase` & `extractApiError`)
 * Chạy trực tiếp: `node --test unit_tests/frontend/src/lib/api_test.ts`
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import { extractApiError, resolveApiBase } from '../../../../frontend/src/lib/api.ts';

test('resolveApiBase strips trailing slashes on NEXT_PUBLIC_API_URL and falls back to same-origin empty string', () => {
  const prevUrl = process.env.NEXT_PUBLIC_API_URL;
  const prevEnv = process.env.NODE_ENV;
  try {
    process.env.NEXT_PUBLIC_API_URL = 'https://sqlarena.example.com///';
    assert.equal(resolveApiBase(), 'https://sqlarena.example.com');

    delete process.env.NEXT_PUBLIC_API_URL;
    process.env.NODE_ENV = 'production';
    assert.equal(resolveApiBase(), '');
  } finally {
    if (prevUrl === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = prevUrl;
    if (prevEnv === undefined) delete process.env.NODE_ENV;
    else process.env.NODE_ENV = prevEnv;
  }
});

test('extractApiError prioritizes server payload messages and translates network failures', () => {
  assert.equal(
    extractApiError({ response: { data: { message: 'Sai mật khẩu' } } }, 'Fallback'),
    'Sai mật khẩu'
  );
  assert.equal(
    extractApiError({ response: { data: { error: { message: 'Token hết hạn' } } } }, 'Fallback'),
    'Token hết hạn'
  );
  assert.equal(
    extractApiError({ response: { data: { detail: 'Forbidden' } } }, 'Fallback'),
    'Forbidden'
  );
  assert.match(
    extractApiError({ code: 'ERR_NETWORK', message: 'Network Error' }, 'Fallback'),
    /cổng 8000/
  );
  assert.equal(extractApiError({}, 'Lỗi mặc định'), 'Lỗi mặc định');
});
