export const MIN_VIEW_TRANSITION_MS = 500;

export interface DraftStatusCounts {
  all: number;
  needs_human: number;
  approved: number;
  rejected: number;
  in_progress: number;
}

export function computeRemainingTransitionDelay(
  elapsedMs: number,
  minDelayMs: number = MIN_VIEW_TRANSITION_MS
): number {
  const safeElapsed = Math.max(0, Number(elapsedMs) || 0);
  if (safeElapsed >= minDelayMs) {
    return 0;
  }
  return Math.max(0, Math.round(minDelayMs - safeElapsed));
}

function defaultSleep(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

export async function runWithMinTransitionDelay<T>(
  work?: () => Promise<T> | T,
  options?: {
    minDelayMs?: number;
    now?: () => number;
    sleep?: (ms: number) => Promise<void>;
  }
): Promise<T | undefined> {
  const minDelayMs = options?.minDelayMs ?? MIN_VIEW_TRANSITION_MS;
  const nowFn = options?.now ?? (() => Date.now());
  const sleepFn = options?.sleep ?? defaultSleep;

  const startedAt = nowFn();
  let result: T | undefined = undefined;
  try {
    if (work) {
      result = await work();
    }
  } finally {
    const elapsed = nowFn() - startedAt;
    const remaining = computeRemainingTransitionDelay(elapsed, minDelayMs);
    if (remaining > 0) {
      await sleepFn(remaining);
    }
  }
  return result;
}

export async function drainPaginatedItems<T = any>(
  fetchPage: (
    page: number,
    pageSize: number
  ) => Promise<{
    items?: T[] | null;
    total?: number | null;
    status_counts?: Partial<DraftStatusCounts> | null;
  } | null>,
  options?: {
    pageSize?: number;
    maxPages?: number;
    idKey?: string;
  }
): Promise<{
  items: T[];
  total: number;
  status_counts: DraftStatusCounts | null;
}> {
  const pageSize = Math.max(1, options?.pageSize ?? 1000);
  const maxPages = Math.max(1, options?.maxPages ?? 50);
  const idKey = options?.idKey;

  const first = await fetchPage(1, pageSize);
  const firstItems = Array.isArray(first?.items) ? first!.items! : [];
  const reportedTotal = Number(first?.total ?? firstItems.length) || firstItems.length;
  const rawCounts = first?.status_counts;
  const statusCounts: DraftStatusCounts | null = rawCounts
    ? {
        all: Number(rawCounts.all ?? reportedTotal),
        needs_human: Number(rawCounts.needs_human ?? 0),
        approved: Number(rawCounts.approved ?? 0),
        rejected: Number(rawCounts.rejected ?? 0),
        in_progress: Number(rawCounts.in_progress ?? 0),
      }
    : null;

  if (firstItems.length === 0 || firstItems.length >= reportedTotal) {
    return {
      items: firstItems,
      total: Math.max(reportedTotal, firstItems.length),
      status_counts: statusCounts,
    };
  }

  const combined: T[] = [...firstItems];
  const seenIds = new Set<any>();
  if (idKey) {
    for (const row of firstItems as any[]) {
      if (row && row[idKey] !== undefined) {
        seenIds.add(row[idKey]);
      }
    }
  }

  const totalPages = Math.min(maxPages, Math.ceil(reportedTotal / pageSize));
  for (let page = 2; page <= totalPages; page += 1) {
    const next = await fetchPage(page, pageSize);
    const chunk = Array.isArray(next?.items) ? next!.items! : [];
    if (chunk.length === 0) break;
    for (const row of chunk as any[]) {
      if (idKey && row && row[idKey] !== undefined) {
        if (seenIds.has(row[idKey])) continue;
        seenIds.add(row[idKey]);
      }
      combined.push(row);
    }
    if (combined.length >= reportedTotal) break;
  }

  return {
    items: combined,
    total: Math.max(reportedTotal, combined.length),
    status_counts: statusCounts,
  };
}

export function computeDraftFilterCounts(
  matchedDrafts: Array<{ status?: string | null }>,
  searchQuery: string,
  serverCounts?: DraftStatusCounts | null
): DraftStatusCounts {
  let needsHuman = 0;
  let approved = 0;
  let rejected = 0;
  let inProgress = 0;

  for (const d of matchedDrafts) {
    if (d.status === 'needs_human') needsHuman += 1;
    else if (d.status === 'approved') approved += 1;
    else if (d.status === 'rejected') rejected += 1;
    else if (d.status === 'pending' || d.status === 'reviewing') inProgress += 1;
  }

  const hasSearch = Boolean(searchQuery && searchQuery.trim().length > 0);
  if (hasSearch || !serverCounts || matchedDrafts.length >= serverCounts.all) {
    return {
      all: matchedDrafts.length,
      needs_human: needsHuman,
      approved,
      rejected,
      in_progress: inProgress,
    };
  }

  return {
    all: Math.max(matchedDrafts.length, serverCounts.all),
    needs_human: Math.max(needsHuman, serverCounts.needs_human),
    approved: Math.max(approved, serverCounts.approved),
    rejected: Math.max(rejected, serverCounts.rejected),
    in_progress: Math.max(inProgress, serverCounts.in_progress),
  };
}

export function formatPipelineModelDisplay(modelName?: string | null): string {
  if (!modelName) return '';
  const trimmed = String(modelName).trim();
  if (trimmed === 'Model A') return 'Model sinh đề';
  if (trimmed === 'Model B') return 'Model duyệt đề';
  return trimmed;
}
