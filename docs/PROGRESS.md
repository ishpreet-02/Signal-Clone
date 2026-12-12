# Project Progress and Handover

## Completed phases

### Phase 0 — Foundation

- Repository, Next.js frontend, FastAPI backend, async SQLite infrastructure,
  eight database models, and Alembic migration were completed.
- Initial migration: `0001_core_schema`.

### Phase 1A — OTP request

- `POST /api/v1/auth/request-otp` is implemented.
- International phone validation, exact Origin validation, OTP challenge
  persistence, resend cooldown, rolling hourly limit, prior-challenge
  invalidation, and SQLite `BEGIN IMMEDIATE` concurrency protection are present.
- It does not create users or authenticated sessions, and does not expose the
  mock OTP in its response.

### Phase 1B — Internal OTP verification and user registration

- Status: implemented and verified; the user confirmed all 37 backend tests pass.
- Added a future-endpoint input schema and a reusable async verification service.
- The service returns typed outcomes for unknown, expired, consumed, exhausted,
  and incorrect challenges; it uses constant-time OTP comparison.
- It creates or retrieves a user by the challenge's normalized phone number,
  preserves existing profile fields, consumes successful challenges, and never
  creates an authenticated session.
- Verification is caller-owned: callers start the short SQLite write transaction,
  then commit or roll back verification together with any future session work.
- Focused temporary SQLite tests cover persistence, single-use behavior, attempt
  accounting, concurrent verification, duplicate-user prevention, rollback, and
  no-session behavior.
- Corrected two Phase 1B expired/consumed test assertions to inspect typed
  result failures and verify they return no user or account creation.

## Latest user-verified results

The following results were supplied by the user and were not executed during
this documentation task:

- Pytest: 37 passed after the Phase 1B assertion correction, as confirmed by
  the user.
- Ruff lint: passed.
- Ruff formatting: 30 files formatted.
- Alembic: no new upgrade operations detected.
- Manual OTP request: HTTP 200 OK.
- `Cache-Control: no-store` verified.

Git history includes Phase 1A as `0fa1bf1 feat(auth): implement OTP challenge
request endpoint`.

## Latest implementation verification

Phase 1B results observed in this environment:

- `ruff check .`: passed.
- `ruff format --check .`: 31 files already formatted.
- This environment could not run pytest because the virtual environment
  interpreter was inaccessible. The user subsequently confirmed that the full
  backend suite passed (37 tests).
- The user reported that the preceding Alembic check detected no new upgrade
  operations; it was not rerun during this documentation update.

## Current next task

**Phase 1C — implemented; runtime verification pending.**

- Added the public OTP verification endpoint, HS256 JWT creation and validation,
  HttpOnly cookies, persistent session creation, and a reusable authentication
  dependency. Successful verification and session creation share one SQLite
  transaction; replacement of an existing valid browser session revokes it in
  that transaction.
- Files: `backend/app/core/config.py`, `backend/app/core/security.py`,
  `backend/app/features/auth/dependencies.py`, `router.py`, `schemas.py`,
  `backend/app/main.py`, `backend/.env.example`, and
  `backend/tests/test_authentication.py`. A local signing secret was generated
  in the ignored `backend/.env` file.
- Native Ruff lint passed and formatting reported 34 files formatted. Pytest and
  Alembic check could not start because this environment cannot access the
  existing virtual environment's Python interpreter. Full runtime verification
  remains required on the user's machine; no Phase 1C test pass is claimed.
- The user reported 44 tests passed and one cookie-conflict test failed; Ruff,
  pip check, and Alembic check passed locally. The authentication test now clears
  cookies between credential scenarios and verifies a valid credential before
  the separate revocation and expiry checks. This correction changes
  `backend/tests/test_authentication.py` and this progress record.
- After the correction, native Ruff lint and format checks passed (34 files).
  Pytest could not start here because the virtual environment interpreter is
  inaccessible. User-side verification of the expected 45 passing tests remains
  pending.
- Next proposed phase: Phase 1D, after Phase 1C verification and user direction.

## Roadmap

1. Phase 0 — Project/database foundation
2. Phase 1A — OTP request API
3. Phase 1B — Internal OTP verification service
4. Phase 1C — JWT, HttpOnly cookies, persistent sessions, and public OTP verification
5. Phase 1D — CSRF, profile, and logout
6. Phase 2 — Frontend authentication and REST proxy
7. Phase 3 — Signal Desktop layout
8. Phase 4 — Contacts and conversations
9. Phase 5 — Direct messaging and WebSockets
10. Phase 6 — Indicators, presence, and typing
11. Phase 7 — Group messaging
12. Phase 8 — UI completion and settings
13. Phase 9 — Sample data, testing, deployment, and documentation
14. Phase 10 — Optional features, if time permits

## Handover template

```markdown
Date:
Active phase:
Implementation status:
Completed work:
Modified files:
Actual test results:
User-side verification required:
Known blockers:
Architectural decisions requiring approval:
Next proposed task:
```
