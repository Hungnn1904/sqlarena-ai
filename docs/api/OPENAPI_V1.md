# 🇬🇧 Canonical REST API Contract (`docs/api/OPENAPI_V1.md`)  
🇻🇳 *(Hợp đồng REST API chuẩn tập trung — `docs/api/OPENAPI_V1.md`)*

> 🇬🇧 Single-Source-of-Truth (`SSOT`) shared between `backend/` (`FastAPI`) and `frontend/` (`Next.js 16`). All request bodies enforce `ConfigDict(extra="forbid")`. Base prefix: `/api/v1`.  
> 🇻🇳 *(Nguồn chân lý duy nhất dùng chung giữa `backend/` và `frontend/`. Mọi thân yêu cầu đều chặn trường lạ qua `ConfigDict(extra="forbid")`. Tiền tố gốc: `/api/v1`.)*

## 1. 🇬🇧 Health & Authentication (`/api/v1/health`, `/api/v1/auth/*`)  
*(🇻🇳 1. Kiểm tra trạng thái sống & Xác thực người dùng — PBKDF2 + Sliding 30d JWT)*

| Method | Endpoint | Auth | Payload / Query | Response Summary |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` · `/api/v1/healthz` | Public | — | `{ status: "ok", jobs, drafts, stale_jobs, stale_drafts }` (`200` / `503` if DB down) |
| `POST` | `/api/v1/auth/register` | Public | `{ email, username, password, display_name? }` | `{ access_token, token_type, user }` (`201`) |
| `POST` | `/api/v1/auth/login` | Public | `{ identifier, password }` | `{ access_token, token_type, user }` (`200`) |
| `POST` | `/api/v1/auth/refresh` | Bearer | — | Re-issues sliding 30-day JWT `{ access_token, token_type, user }` (`200`) |
| `GET` | `/api/v1/auth/me` | Bearer | — | `UserProfile` (`200`) |
| `PUT` | `/api/v1/auth/me` | Bearer | `{ display_name?, bio?, avatar_url? }` | `UserProfile` (`200`) |
| `POST` | `/api/v1/auth/change-password` | Bearer | `{ current_password, new_password }` | `{ status: "ok" }` (`200`) |

## 2. 🇬🇧 Learner Workbench, Sandbox, Feedback, Comments & Leaderboards (`/api/v1/*`)  
*(🇻🇳 2. Không gian làm bài Học viên, Sandbox thực thi, Báo lỗi, Thảo luận & Bảng xếp hạng)*

| Method | Endpoint | Auth | Payload / Query | Response Summary |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/weekly/current` | Bearer | — | Active `published` set summary (`set_id`, `title`, `question_count`, `solved_count`, `ends_at`) |
| `GET` | `/api/v1/weekly/current/questions` | Bearer | `?difficulty&skill_id&solved&q&page&page_size` | Paginated items in the active `published` set |
| `GET` | `/api/v1/weekly/history` | Bearer | — | Closed/historical weekly sets accessible to learners |
| `GET` | `/api/v1/questions/{question_id}` | Bearer | — | Question detail + **`output_columns: string[]`** + `feedback: { upvotes, downvotes, my_vote, can_vote, my_open_report }` |
| `GET` | `/api/v1/questions/{question_id}/submissions` | Bearer | — | Current learner's submission history for that question |
| `POST` | `/api/v1/questions/{question_id}/vote` | Bearer | `{ vote: 1 \| -1 \| 0 }` | Casts/switches/clears vote (requires `>=1` submission -> `409 SUBMISSION_REQUIRED`) |
| `POST` | `/api/v1/questions/{question_id}/reports` | Bearer | `{ reason_type, comment }` | Submits learner report (`201`; max 1 `open` report per user/question -> `409 OPEN_REPORT_EXISTS`) |
| `GET` | `/api/v1/questions/{question_id}/comments` | Bearer | — | 1-level threaded comments + `total_count`, `can_comment`, `author_solved`, `author_badge` |
| `POST` | `/api/v1/questions/{question_id}/comments` | Bearer | `{ content, parent_comment_id? }` | Posts root comment or 1-level reply (`201`; `409 SUBMISSION_REQUIRED` unless `role=='admin'`) |
| `DELETE` | `/api/v1/questions/{question_id}/comments/{comment_id}` | Bearer | — | Deletes comment/reply (`200`; owner or `role=='admin'` only -> `403` BOLA guard) |
| `GET` | `/api/v1/dataset/schema` | Bearer | — | 16 Enterprise tables with `columns: [{ name, type, pk, references? }]` |
| `POST` | `/api/v1/sql/run` | Bearer | `{ question_id, sql }` | Read-only sandbox execution (`columns`, `rows`, `row_count`, `runtime_ms`) |
| `POST` | `/api/v1/sql/explain` | Bearer | `{ question_id, sql }` | `EXPLAIN` plan analysis (`plan_nodes`, `estimated_cost`) |
| `POST` | `/api/v1/sql/ai-coach` | Bearer | `{ question_id, sql, mode: "review"\|"nl2sql"\|"interview"\|"autofix", prompt?, error_context? }` | Live `apithat.dev` AI SQL Coach via Adaptive Model Stability Router |
| `POST` | `/api/v1/submissions` | Bearer | `{ question_id, sql }` | Deterministic multi-case grading (`passed`\|`failed`\|`error`, `score`, `runtime_ms`, `test_cases[]`) |
| `GET` | `/api/v1/progress` | Bearer | — | S1–S6 mastery matrix, KPIs, badges, recent submissions |
| `GET` | `/api/v1/leaderboard/weekly` | Bearer | `?set_id` | Ranked scores for active/selected weekly set |
| `GET` | `/api/v1/leaderboard/monthly` | Bearer | `?year&month` | Ranked scores across monthly & active published sets |

## 3. 🇬🇧 Admin Users, Generation, Calibrated Review, Bank & Settings (`/api/v1/admin/*`)  
*(🇻🇳 3. Quản trị Người dùng, Sinh đề AI, Kiểm duyệt đồng thuận, Ngân hàng đề & Cấu hình)*

| Method | Endpoint | Payload / Query | Response Summary |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/admin/users` | `?q&role&status&page&page_size` | Paginated `live.users` list |
| `GET` | `/api/v1/admin/users/{target_user_id}` | — | Full user profile (`stats`, `recent_submissions`) |
| `PATCH` | `/api/v1/admin/users/{target_user_id}` | `{ role?, status? }` | Updates role/status (blocks admin self-demotion/self-lock) |
| `POST` | `/api/v1/admin/generation-jobs` | `{ difficulty, skill_ids?, skill_quantities?, topic?, quantity?, auto_run? }` | Enqueues per-skill or pooled generation job(s) via `apithat.dev` (`202`) |
| `GET` | `/api/v1/admin/generation-jobs` | `?status&page&page_size` | Paginated `draft.generation_jobs` with sanitized `error_message` & nested drafts |
| `GET` | `/api/v1/admin/generation-jobs/{job_id}` | — | Detailed generation job status and drafts |
| `POST` | `/api/v1/admin/generation-jobs/run-worker` | — | Runs synchronous worker cycle until queue idle (`200`) |
| `GET` | `/api/v1/admin/drafts` | `?status&job_id&difficulty&page&page_size` | Paginated `draft.question_drafts` with `live_progress` (5-stage / 15-substep plain Vietnamese) |
| `GET` | `/api/v1/admin/drafts/{draft_id}` | — | Full draft blueprint, `self_solve_runs`, `review_logs`, `traps`, `acceptance_dossier` (incl. `nearest_question`), `promoted_question` |
| `PATCH` | `/api/v1/admin/drafts/{draft_id}` | `{ title?, question?, reference_sql?, ... }` | Edits draft content prior to approval |
| `POST` | `/api/v1/admin/drafts/{draft_id}/requeue` | — | Requeues draft for another Model B review cycle |
| `POST` | `/api/v1/admin/drafts/{draft_id}/approve` | `{ selected_run_id?, custom_sql?, note? }` | Approves `needs_human`/`rejected` draft into unassigned `live.questions(ready)` pool |
| `POST` | `/api/v1/admin/drafts/{draft_id}/return-needs-human` | `{ note? }` | Reverts `approved` draft to `needs_human` and detaches from active Learner shelf |
| `POST` | `/api/v1/admin/drafts/{draft_id}/reject` | `{ reason }` | Rejects `needs_human` or `approved` draft (detaching from Learner shelf if live) |
| `POST` | `/api/v1/admin/drafts/bulk-approve` | `{ draft_ids: int[], note? }` | Batch-approves multiple drafts -> `{ approved_count, approved_draft_ids, question_ids, skipped }` |
| `POST` | `/api/v1/admin/questions/manual` | `{ title, question, reference_sql, difficulty, skill_ids, compare_mode? }` | Live-verifies SQL on `enterprise_db` & creates `live.questions(ready)` + `live.test_cases` (`201`) |
| `GET` | `/api/v1/admin/questions` | `?status&difficulty&skill_id&q&unassigned_only&has_reports&page&page_size` | Lists `live.questions` with `in_weekly_set`, `in_published_set`, `group_ids`, vote & open-report counts |
| `GET` | `/api/v1/admin/questions/{question_id}` | — | Full question detail + `test_cases` + `feedback: { upvotes, downvotes, open_reports_count, reports }` |
| `POST` | `/api/v1/admin/questions/{question_id}/retire` | — | Retires question, detaches from weekly sets & re-indexes `1..N`, syncs rejected draft |
| `POST` | `/api/v1/admin/questions/{question_id}/restore` | — | Restores eligible retired question back to `ready` pool |
| `PATCH` | `/api/v1/admin/questions/{question_id}/source` | `{ title?, question?, reference_sql? }` | Updates live question source & regenerates `test_cases` |
| `GET` | `/api/v1/admin/questions/feedback` | `?status&question_id&page&page_size` | Paginated learner reports across `live.question_reports` |
| `POST` | `/api/v1/admin/reports/{report_id}/resolve` | `{ action: "rework"\|"return_needs_human"\|"retire"\|"dismiss", admin_note?, updated_title?, updated_question?, updated_sql? }` | Resolves open report(s) via 4-way Human-in-the-loop flow |
| `GET` | `/api/v1/admin/skills` | — | Lists canonical S1–S6 skill catalog |
| `GET` | `/api/v1/admin/settings` | — | Lists all 12 system settings (`11` rendered on `/settings` UI, excluding `review.approval_mode`; `mutable`, bounds, current value) |
| `PUT` | `/api/v1/admin/settings/{key}` | `{ value }` | Updates mutable setting (blocks `mutable=False` safety invariants) |
| `GET` | `/api/v1/admin/gateway-status` | — | Secret-Blind status for `https://apithat.dev/v1` (`configured`, `valid`, `masked_key`, `available_models`) |
| `POST` | `/api/v1/admin/gateway-key` | `{ api_key, base_url?, preferred_model?, persist_env? }` | Probes `/v1/models` on `apithat.dev`, activates runtime key & masks audit trail |
| `GET` | `/api/v1/admin/llm-usage` | — | Daily call budget, active gateway models, `recent_drafts`, and `recent_calls` |

## 4. 🇬🇧 Admin Question Groups & Weekly Sets (`/api/v1/admin/question-groups/*`, `/api/v1/admin/weekly-sets/*`)  
*(🇻🇳 4. Nhóm câu hỏi & Quản lý Bộ đề tuần)*

| Method | Endpoint | Payload | Behavior |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/admin/question-groups` | — | Lists all staging/published groups with item counts & preview items |
| `POST` | `/api/v1/admin/question-groups` | `{ name, description?, question_ids?, draft_ids? }` | Creates a group (auto-approving `draft_ids` if provided) (`201`) |
| `GET` | `/api/v1/admin/question-groups/{group_id}` | — | Detailed ordered question items in group |
| `PATCH` | `/api/v1/admin/question-groups/{group_id}` | `{ name?, description? }` | Updates metadata of a `draft` group |
| `PUT` | `/api/v1/admin/question-groups/{group_id}/items` | `{ question_ids: int[] }` | Replaces/reorders items (`1..N`, or `[]` to clear) |
| `POST` | `/api/v1/admin/question-groups/{group_id}/add-items` | `{ question_ids?, draft_ids? }` | Appends picked/dragged questions (or newly approved drafts) idempotently |
| `DELETE` | `/api/v1/admin/question-groups/{group_id}` | — | Deletes a `draft` group without deleting underlying `live.questions` |
| `POST` | `/api/v1/admin/question-groups/{group_id}/publish` | `{ mode?: "append_active" \| "new_weekly_set", set_title? }` | Atomically publishes ALL questions in the group onto the live learner shelf |
| `GET` | `/api/v1/admin/weekly-sets` | — | Lists all weekly sets (`draft`, `published`, `closed`) |
| `POST` | `/api/v1/admin/weekly-sets` | `{ title, starts_at?, ends_at? }` | Creates a new draft weekly set (`201`) |
| `GET` | `/api/v1/admin/weekly-sets/{set_id}` | — | Full weekly set detail & ordered items |
| `PUT` | `/api/v1/admin/weekly-sets/{set_id}/items` | `{ question_ids: int[] }` | Sets/reorders weekly set items (`1..N`) |
| `DELETE` | `/api/v1/admin/weekly-sets/{set_id}/items/{question_id}` | — | Removes a single question from a `draft`/`published` set and re-indexes `1..N` |
| `POST` | `/api/v1/admin/weekly-sets/{set_id}/publish` | — | Publishes draft weekly set onto live learner shelf |
| `POST` | `/api/v1/admin/weekly-sets/{set_id}/close` | — | Closes active weekly set (respecting `weekly.close_requires_cutoff`) |
