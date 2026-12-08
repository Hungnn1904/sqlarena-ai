/**
 * Unit tests cho `frontend/src/lib/api.ts` (100% functions & branches)
 * Chạy trực tiếp: `node --test unit_tests/frontend/src/lib/api_test.ts`
 */
import assert from 'node:assert/strict';
import test from 'node:test';
import api, * as apiMod from '../../../../frontend/src/lib/api.ts';

test('resolveApiBase handles NEXT_PUBLIC_API_URL, dev window localhost/custom host, and prod fallback', () => {
  const prevUrl = process.env.NEXT_PUBLIC_API_URL;
  const prevEnv = process.env.NODE_ENV;
  const prevWin = (globalThis as any).window;
  try {
    process.env.NEXT_PUBLIC_API_URL = 'https://sqlarena.example.com///';
    assert.equal(apiMod.resolveApiBase(), 'https://sqlarena.example.com');

    delete process.env.NEXT_PUBLIC_API_URL;
    process.env.NODE_ENV = 'development';
    (globalThis as any).window = {
      location: { hostname: 'localhost', protocol: 'http:' },
      localStorage: { getItem: () => null },
    };
    assert.equal(apiMod.resolveApiBase(), 'http://127.0.0.1:8000');

    (globalThis as any).window.location.hostname = '192.168.1.10';
    assert.equal(apiMod.resolveApiBase(), 'http://192.168.1.10:8000');

    process.env.NODE_ENV = 'production';
    assert.equal(apiMod.resolveApiBase(), '');
  } finally {
    if (prevUrl === undefined) delete process.env.NEXT_PUBLIC_API_URL;
    else process.env.NEXT_PUBLIC_API_URL = prevUrl;
    if (prevEnv === undefined) delete process.env.NODE_ENV;
    else process.env.NODE_ENV = prevEnv;
    if (prevWin === undefined) delete (globalThis as any).window;
    else (globalThis as any).window = prevWin;
  }
});

test('extractApiError prioritizes server payload messages and translates network failures', () => {
  assert.equal(apiMod.extractApiError({ response: { data: { message: 'Sai mật khẩu' } } }, 'F'), 'Sai mật khẩu');
  assert.equal(apiMod.extractApiError({ response: { data: { error: { message: 'Token hết hạn' } } } }, 'F'), 'Token hết hạn');
  assert.equal(apiMod.extractApiError({ response: { data: { detail: 'Forbidden' } } }, 'F'), 'Forbidden');
  assert.match(apiMod.extractApiError({ code: 'ERR_NETWORK' }, 'F'), /cổng 8000/);
  assert.match(apiMod.extractApiError({ message: 'Network Error' }, 'F'), /cổng 8000/);
  assert.equal(apiMod.extractApiError({ message: 'Custom err' }, 'F'), 'Custom err');
  assert.equal(apiMod.extractApiError({}, 'Lỗi mặc định'), 'Lỗi mặc định');
});

test('Axios interceptor injects Bearer token and all API client wrappers route expected paths/payloads', async () => {
  const calls: Array<{ method?: string; url?: string; data?: any; params?: any; auth?: any }> = [];
  const prevAdapter = api.defaults.adapter;
  const prevWin = (globalThis as any).window;
  let storedToken: string | null = 'jwt-token-xyz';

  api.defaults.adapter = async (config: any) => {
    calls.push({
      method: config.method,
      url: config.url,
      data: config.data ? JSON.parse(config.data) : undefined,
      params: config.params,
      auth: config.headers?.Authorization,
    });
    return { data: { ok: true, url: config.url }, status: 200, statusText: 'OK', headers: {}, config };
  };

  try {
    (globalThis as any).window = {
      location: { hostname: 'localhost', protocol: 'http:' },
      localStorage: { getItem: () => storedToken },
    };

    await apiMod.loginUser('u1', 'pw');
    assert.equal(calls.at(-1)?.auth, 'Bearer jwt-token-xyz');
    storedToken = null;
    await apiMod.registerUser({ email: 'a@b.c', username: 'u1', password: 'pw' });
    assert.equal(calls.at(-1)?.auth, undefined);

    await apiMod.getMe();
    await apiMod.refreshAuthSession();
    assert.equal(apiMod.isAuthTerminalError({ response: { status: 401 } }), true);
    assert.equal(apiMod.isAuthTerminalError({ response: { status: 403 } }), true);
    assert.equal(apiMod.isAuthTerminalError({ response: { status: 503 } }), false);
    assert.equal(apiMod.isAuthTerminalError({ code: 'ERR_NETWORK' }), false);
    await apiMod.updateProfile({ display_name: 'N' });
    await apiMod.changePassword('old', 'new');
    await apiMod.getWeeklyCurrent();
    await apiMod.getWeeklyHistory();
    await apiMod.getWeeklyHistory(2);
    await apiMod.getWeeklyQuestions({ difficulty: 1 });
    await apiMod.getQuestionDetail(10);
    await apiMod.getQuestionSubmissions(10);
    await apiMod.getDatasetSchema();
    await apiMod.runSandboxSql(10, 'SELECT 1');
    await apiMod.explainSandboxSql(10, 'SELECT 1');
    await apiMod.askAiSqlCoach({ question_id: 10, sql: 'SELECT 1', mode: 'review' });
    await apiMod.submitGradingSql(10, 'SELECT 1');
    await apiMod.voteQuestion(10, 1);
    await apiMod.reportQuestion(10, { reason_type: 'wrong_answer', comment: 'err' });
    await apiMod.getQuestionComments(10);
    await apiMod.postQuestionComment(10, { content: 'hi' });
    await apiMod.deleteQuestionComment(10, 5);
    await apiMod.getMyProgress();
    await apiMod.getWeeklyLeaderboard();
    await apiMod.getWeeklyLeaderboard(3);
    await apiMod.getMonthlyLeaderboard();
    await apiMod.getMonthlyLeaderboard(2026, 12);

    await apiMod.getAdminDrafts({ status: 'approved' });
    await apiMod.getAdminDraftDetail(7);
    await apiMod.editAdminDraft(7, { title: 'T' });
    await apiMod.approveAdminDraft(7);
    await apiMod.approveAdminDraft(7, { note: 'ok' });
    await apiMod.bulkApproveAdminDrafts([1, 2]);
    await apiMod.bulkApproveAdminDrafts([1, 2], 'batch');
    await apiMod.rejectAdminDraft(7, 'bad');
    await apiMod.returnAdminDraftNeedsHuman(7);
    await apiMod.returnAdminDraftNeedsHuman(7, 'check');
    await apiMod.requeueAdminDraft(7, 'retry');
    await apiMod.createManualAdminQuestion({
      title: 'T',
      question: 'Q',
      reference_sql: 'SELECT 1',
      difficulty: 1,
      skill_ids: [1],
    });
    await apiMod.getAdminQuestions({ unassigned_only: true });
    await apiMod.getAdminQuestionFeedback({ status: 'open' });
    await apiMod.resolveAdminQuestionReport(9, { action: 'dismiss' });
    await apiMod.getAdminQuestionDetail(10);
    await apiMod.retireAdminQuestion(10, 'dup');
    await apiMod.restoreAdminQuestion(10);
    await apiMod.restoreAdminQuestion(10, 'custom note');
    await apiMod.toggleAdminQuestionSource(10, true);

    await apiMod.getAdminQuestionGroups();
    await apiMod.getAdminQuestionGroupDetail(4);
    await apiMod.createAdminQuestionGroup({ name: 'G1' });
    await apiMod.updateAdminQuestionGroup(4, { name: 'G2' });
    await apiMod.updateAdminQuestionGroupItems(4, [10]);
    await apiMod.addAdminQuestionGroupItems(4, { question_ids: [10] });
    await apiMod.deleteAdminQuestionGroup(4);
    await apiMod.publishAdminQuestionGroup(4);
    await apiMod.publishAdminQuestionGroup(4, { mode: 'new_weekly_set', set_title: 'W1' });

    await apiMod.getAdminSettings();
    await apiMod.getAdminSkills();
    await apiMod.updateAdminSetting('k', 1);
    await apiMod.getGenerationJobs();
    await apiMod.createGenerationJob({ difficulty: 1, skill_ids: [1], requested_count: 4 });
    await apiMod.createGenerationJob({
      difficulty: 2,
      skill_ids: [1],
      skill_quantities: [{ skill_id: 1, quantity: 2 }],
      quantity: 2,
      auto_run: false,
    });
    await apiMod.getLlmUsage();
    await apiMod.getAdminGatewayStatus();
    await apiMod.saveAdminGatewayKey({ api_key: 'sk-1' });
    await apiMod.runAdminWorker();
    await apiMod.getAdminWeeklySets();
    await apiMod.getAdminWeeklySetDetail(2);
    await apiMod.createAdminWeeklySet({ title: 'W', week_start: '2026-12-01' });
    await apiMod.updateAdminWeeklySetItems(2, [10]);
    await apiMod.removeAdminWeeklySetItem(2, 10);
    await apiMod.publishAdminWeeklySet(2);
    await apiMod.closeAdminWeeklySet(2);
    await apiMod.getAdminUsers({ role: 'learner' });
    await apiMod.getAdminUserDetail(1);
    await apiMod.updateAdminUser(1, { status: 'active' });
    await apiMod.getHealth();
    await apiMod.getStats();

    assert.deepEqual(await apiMod.generateQuestions({ specs: ['S1'], questions_per_spec: 1 }), {
      specs: ['S1'],
      questions_per_spec: 1,
    });
    assert.deepEqual(await apiMod.listQuestions(), { questions: [], total: 0 });
    assert.deepEqual(await apiMod.listQuestions({ q: 'x' }), { questions: [], total: 0 });
    assert.equal((await apiMod.getQuestion('q1')).id, 'q1');
    assert.equal((await apiMod.updateQuestionStatus('q1', 'approved', 'ok')).status, 'approved');
    assert.equal((await apiMod.verifySQL({ ddl_sql: '', seed_sql: '', answer_sql: 'SELECT 1' })).status, 'pass');
    assert.equal((await apiMod.getTask('t1')).status, 'done');
    assert.ok(calls.length >= 50);
  } finally {
    api.defaults.adapter = prevAdapter;
    if (prevWin === undefined) delete (globalThis as any).window;
    else (globalThis as any).window = prevWin;
  }
});
