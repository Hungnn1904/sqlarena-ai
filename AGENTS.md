# SQLArena AI — Universal Agent Entrypoint (`AGENTS.md` / `CLAUDE.md`)

> **MyKit Standard (`Polyrepo: backend + ai + frontend`)**: Automatically loaded by Antigravity, Claude Code (`CLAUDE.md` symlink), Codex CLI, Cursor, and Windsurf. Keep `<100` lines; detailed specs live inside `docs/`, `frontend/DESIGN.md`, and `unit_tests/README.md`.

## 1. Project Identity & Stack
- **Project**: `SQLArena AI` — Dual-Model PostgreSQL 17 Question Synthesis, Calibrated Verification, Question Group Publishing, Human-in-the-Loop Feedback/Discussion & Automated SQL Grading Platform (PTIT Capstone).
- **Unified Entry & Path-Based RBAC (`http://<HOST>:3000`)**:
  - **Single Login/Register Surface**: One unified auth view backed by `PBKDF2-HMAC-SHA256` hashes in PostgreSQL + sliding 30-day JWT session (`/api/v1/auth/refresh`).
  - **5 Role-Scoped Routes**: `role=learner` accesses `/` (`Làm bài`), `/progress` (`Tiến độ`), `/leaderboard` (`Xếp hạng`) and is redirected away from `/admin` and `/settings`; `role=admin` retains all 3 learner routes **plus** `/admin` (`Quản trị` — 5 sub-tabs, incl. `Soạn đề thủ công` & Gateway key in Tab `Sinh đề AI`) and top-right `/settings` (`Cấu hình` — 11 system params).
- **AI Gateway & Adaptive Router**: `https://apithat.dev/v1` via `backend/app/pipeline/model_router.py` (Laplace stability ranking, circuit-breaker cooldown, instant fallback across live `gpt-6` / `gpt-5.6` / `claude` pool, Secret-Blind Vault, and live `apithat.dev` AI SQL Coach).
- **Database Schema**: PostgreSQL 17 (`sqlarena_app` with `core`, `draft`, `live` schemas + Alembic migrations `0001..0007`; read-only `enterprise_db` 16 tables via `sqlarena_ai_ro`; `sqlarena_db` 50 core questions `ENT-001..ENT-050`).

## 2. Exact Scoped Commands (Never Guess)
- **Configure `apithat.dev` Key (Secret-Blind)**: `./scripts/set-apithat-key.sh`
- **Deploy Full Docker Stack (`:3000`/`:4000` + `:8000` or `BACKEND_HOST_PORT=8001`)**: `./scripts/deploy-vps.sh`
- **Run Standalone Mirrored Unit Tests (`210` Py + `12` TS, `99%` cov, zero Docker)**:
  - `.venv/bin/pytest unit_tests -q`
  - `node --test unit_tests/frontend/src/lib/*_test.ts unit_tests/frontend/src/components/*_test.ts`
- **Run Backend Integration Pytest (`88` tests, real PG17)**: `(cd backend && TEST_ENTERPRISE_PASSWORD=sqlarena_ro ../.venv/bin/pytest -q)`
- **Run AI Engine Unittest (`104` tests, real PG17)**: `(cd ai && AI_PROVIDER=ollama ARENA_DB_PASSWORD=postgres CATALOG_DB_PASSWORD=postgres ENTERPRISE_DB_PASSWORD=sqlarena_ro ../.venv/bin/python -m unittest discover -s . -p "test_*.py" -q)`
- **Build Frontend Static Export (`frontend/dist`, 8 static pages)**: `(cd frontend && npm run build)`
- **Run MyKit Verification Gates**:
  - `node ~/.gemini/config/skills/spec-discovery/scripts/spec-gate.mjs . --strict`
  - `node ~/.gemini/config/skills/tdd-red-green/scripts/test-driven-development-verify.cjs .`
  - `node ~/.gemini/config/skills/backend-clean-arch/scripts/clean-arch-gate.cjs .`
  - `node ~/.gemini/config/skills/devops-deploy/scripts/devops-gate.mjs`

## 3. Canonical Documentation Map
| Path | Role |
| :--- | :--- |
| `README.md` | Full feature catalog, quickstart, Docker ports, credentials & verification commands |
| `docs/LAW.md` | Non-negotiable domain invariants, read-only SQL safety, RBAC, feedback/discussion & calibrated floor |
| `docs/ARCHITECTURE.md` | SVG + Dark-Mode-safe Mermaid architecture (`:3000`/`:4000`, Adaptive Model Router, edge cases) |
| `docs/WBS.md` | Scope boundary, phased WBS (`WBS-01..WBS-10`), Acceptance Criteria & verification gates |
| `docs/DECISIONS.md` | Architectural Decision Records (`ADR-001..ADR-007`) |
| `docs/REVIEW.md` | Live Gate Matrix, test evidence & browser QA ledger |
| `docs/api/OPENAPI_V1.md` | Single-source-of-truth REST API contract (`/api/v1/*`) |
| `frontend/DESIGN.md` | Visual design tokens (Editorial Sage & Warm Paper `#F5EDDC` / `#5C7F71`) |
| `unit_tests/README.md` | 1:1 mirrored standalone unit test map (`47` files: `42` Py + `5` TS, `99%` Py / `100%` TS cov) |

## 4. Hard Boundaries & Project Gotchas
- **Staged Pool Before Live Shelf & Reversible Approval**: Approved drafts enter `live.questions (status='ready')` + `live.test_cases` in the unassigned pool (`Chưa có trên kệ`) and appear on Learner `Làm bài` **only** when published via `Bộ đề tuần` or `Question Groups`. Reverting (`return-needs-human` / `reject`) or `retire` atomically detaches items from weekly sets and re-indexes `1..N`.
- **Submission-Gated Feedback & Comments**: Learners must have `>= 1` submission before voting, reporting, or commenting (`409 SUBMISSION_REQUIRED`, bypassed for `role=admin`).
- **Port & Unicode Gotchas**: If host port `8000` is occupied, set `BACKEND_HOST_PORT=8001` before `docker compose up -d`; paths with Vietnamese accents require `DOCKER_BUILDKIT=0 COMPOSE_DOCKER_CLI_BUILD=0` (auto-handled in `start.sh` & `deploy-vps.sh`). Never expose raw `APITHAT_API_KEY`, internal model slugs, or `"expected*"` test-case rows.
