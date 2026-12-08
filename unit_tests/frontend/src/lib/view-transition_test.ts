/**
 * Unit tests cho `frontend/src/lib/view-transition.ts`
 * - Độ trễ tối thiểu 0.5s (500ms) khi chuyển giao diện 0s, giữ nguyên không cộng thêm trễ nếu tải >= 0.5s
 * - Nạp toàn bộ danh sách phân trang không bị cắt ở ngưỡng 100 câu
 * - Thống kê chuẩn xác bộ đếm Tất cả / Cần duyệt / Đã duyệt / Từ chối
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  MIN_VIEW_TRANSITION_MS,
  computeRemainingTransitionDelay,
  runWithMinTransitionDelay,
  drainPaginatedItems,
  computeDraftFilterCounts,
  formatPipelineModelDisplay,
} from '../../../../frontend/src/lib/view-transition.ts';

test('computeRemainingTransitionDelay enforces 500ms floor for 0ms/fast loads and 0ms extra for >=500ms loads', () => {
  assert.equal(MIN_VIEW_TRANSITION_MS, 500);
  assert.equal(computeRemainingTransitionDelay(0), 500);
  assert.equal(computeRemainingTransitionDelay(-10), 500);
  assert.equal(computeRemainingTransitionDelay(180), 320);
  assert.equal(computeRemainingTransitionDelay(500), 0);
  assert.equal(computeRemainingTransitionDelay(920), 0);
});

test('runWithMinTransitionDelay pads 0ms task to 500ms and adds zero artificial wait when task already took >=500ms', async () => {
  let nowMs = 1000;
  const waited: number[] = [];
  const fakeSleep = async (ms: number) => {
    waited.push(ms);
    nowMs += ms;
  };

  // Case 1: Instant 0ms view switch -> waits full 500ms (0.5s)
  await runWithMinTransitionDelay(
    () => {
      // 0ms synchronous switch
    },
    { minDelayMs: 500, now: () => nowMs, sleep: fakeSleep }
  );
  assert.deepEqual(waited, [500]);

  // Case 2: Fast 120ms async fetch -> waits only remaining 380ms
  waited.length = 0;
  await runWithMinTransitionDelay(
    async () => {
      nowMs += 120;
    },
    { minDelayMs: 500, now: () => nowMs, sleep: fakeSleep }
  );
  assert.deepEqual(waited, [380]);

  // Case 3: Slow 650ms async fetch -> already has delay >= 0.5s, so fakeSleep is NOT called at all!
  waited.length = 0;
  const res = await runWithMinTransitionDelay(
    async () => {
      nowMs += 650;
      return 'loaded';
    },
    { minDelayMs: 500, now: () => nowMs, sleep: fakeSleep }
  );
  assert.equal(res, 'loaded');
  assert.deepEqual(waited, []);

  // Case 4: Real default timer/clock path (short minDelayMs=5ms)
  await runWithMinTransitionDelay(undefined, { minDelayMs: 5 });
});

test('drainPaginatedItems fetches all pages beyond 100 items without duplicates', async () => {
  const allRows = Array.from({ length: 276 }, (_, idx) => ({
    draft_id: 276 - idx,
    status: idx % 3 === 0 ? 'needs_human' : idx % 3 === 1 ? 'approved' : 'rejected',
  }));
  const requestedPages: number[] = [];

  const result = await drainPaginatedItems(
    async (page, pageSize) => {
      requestedPages.push(page);
      const start = (page - 1) * pageSize;
      return {
        items: allRows.slice(start, start + pageSize),
        total: allRows.length,
        status_counts: { all: 276, needs_human: 92, approved: 92, rejected: 92, in_progress: 0 },
      };
    },
    { pageSize: 100, idKey: 'draft_id' }
  );

  assert.deepEqual(requestedPages, [1, 2, 3]);
  assert.equal(result.items.length, 276);
  assert.equal(result.total, 276);
  assert.deepEqual(result.status_counts, {
    all: 276,
    needs_human: 92,
    approved: 92,
    rejected: 92,
    in_progress: 0,
  });

  // Deduplicates overlapping IDs across pages and breaks cleanly on empty subsequent chunk
  let callCount = 0;
  const dedupRes = await drainPaginatedItems(
    async (page) => {
      callCount += 1;
      if (page === 1) return { items: [{ id: 1 }, { id: 2 }], total: 6 };
      if (page === 2) return { items: [{ id: 2 }, { id: 3 }], total: 6 };
      return { items: [], total: 6 };
    },
    { pageSize: 2, idKey: 'id' }
  );
  assert.equal(callCount, 3);
  assert.deepEqual(dedupRes.items, [{ id: 1 }, { id: 2 }, { id: 3 }]);

  // Handles empty / malformed response gracefully
  const emptyRes = await drainPaginatedItems(async () => ({ items: null, total: 0 }));
  assert.deepEqual(emptyRes.items, []);
  assert.equal(emptyRes.total, 0);
});

test('computeDraftFilterCounts reports exact totals across full dataset and search-filtered subsets', () => {
  const drafts = [
    { draft_id: 1, status: 'needs_human' },
    { draft_id: 2, status: 'approved' },
    { draft_id: 3, status: 'approved' },
    { draft_id: 4, status: 'rejected' },
    { draft_id: 5, status: 'reviewing' },
  ];

  // Full unfiltered dataset uses exact loaded array (or larger server status_counts if still streaming)
  const fullCounts = computeDraftFilterCounts(drafts, '', {
    all: 5,
    needs_human: 1,
    approved: 2,
    rejected: 1,
    in_progress: 1,
  });
  assert.deepEqual(fullCounts, {
    all: 5,
    needs_human: 1,
    approved: 2,
    rejected: 1,
    in_progress: 1,
  });

  // Partial page fallback uses serverCounts floor when search is empty and local array < server total
  const partialCounts = computeDraftFilterCounts(drafts.slice(0, 2), '', {
    all: 120,
    needs_human: 40,
    approved: 70,
    rejected: 8,
    in_progress: 2,
  });
  assert.deepEqual(partialCounts, {
    all: 120,
    needs_human: 40,
    approved: 70,
    rejected: 8,
    in_progress: 2,
  });

  // Search-active subset computes strictly from search-matched rows so filter tabs match visible results
  const searchSubset = drafts.filter((d) => d.status !== 'rejected');
  const searchCounts = computeDraftFilterCounts(searchSubset, 'khách hàng', {
    all: 276,
    needs_human: 50,
    approved: 200,
    rejected: 26,
    in_progress: 0,
  });
  assert.deepEqual(searchCounts, {
    all: 4,
    needs_human: 1,
    approved: 2,
    rejected: 0,
    in_progress: 1,
  });
});

test('formatPipelineModelDisplay translates Model A and Model B to Vietnamese role names', () => {
  assert.equal(formatPipelineModelDisplay('Model A'), 'Model sinh đề');
  assert.equal(formatPipelineModelDisplay('Model B'), 'Model duyệt đề');
  assert.equal(formatPipelineModelDisplay('Auditor'), 'Auditor');
  assert.equal(formatPipelineModelDisplay('gpt-6.1-sol'), 'gpt-6.1-sol');
  assert.equal(formatPipelineModelDisplay(null), '');
});
