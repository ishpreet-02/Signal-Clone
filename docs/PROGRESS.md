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

### Phase 1C — JWT, HttpOnly cookies and persistent sessions

- Status: complete and verified. The user confirmed successful corrected
  authentication tests and manual OTP authentication.
- The public OTP verification endpoint, HS256 JWT creation and validation,
  HttpOnly cookies, persistent sessions, and a reusable authentication
  dependency are implemented. Verification, session creation, and replacement
  session revocation share a SQLite transaction.
- The authentication test clears cookies between credential scenarios and
  checks valid credentials between the revocation and expiry cases.

## Latest user-verified results

The following results were supplied by the user and were not executed during
this documentation task:

- Pytest: 45 passed after the Phase 1C authentication test correction, as
  confirmed by the user.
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

**Phase 2A — Same-origin REST proxy: implemented; live integration pending.**

- Implemented session-bound HMAC CSRF tokens, `GET /api/v1/auth/csrf`, a CSRF
  token in successful OTP verification responses, and a reusable authenticated
  write dependency enforcing exact Origin and `X-CSRF-Token` validation.
- Changed `backend/app/core/config.py`, `backend/app/core/security.py`,
  `backend/app/features/auth/dependencies.py`, `router.py`, `schemas.py`,
  `backend/app/main.py`, `backend/.env.example`, and
  `backend/tests/test_authentication.py`. A separate local CSRF secret was
  generated in ignored `backend/.env`.
- Phase 1D.2 adds authenticated `GET /api/v1/users/me` and CSRF-protected
  `PATCH /api/v1/users/me`, shared profile completion logic, UTC timestamp
  serialization, an eight-avatar allowlist, and isolated profile tests.
- Phase 1D.2 files: `backend/app/features/users/schemas.py`, `service.py`,
  `router.py`, `backend/app/features/auth/router.py`, `backend/app/main.py`,
  `backend/tests/test_users.py`, and this progress record.
- Latest actual checks: 68 pytest tests passed, Ruff lint passed, Ruff format
  check passed (38 files), and Alembic detected no new upgrade operations.
  Pytest includes the Phase 1D.1 CSRF tests. The existing Python environment
  required execution outside the sandbox.
- Phase 1D.3 adds CSRF-protected `POST /api/v1/auth/logout`, committing the
  current session's revocation before clearing the authentication cookie.
  Other sessions remain active. Changed `backend/app/features/auth/router.py`,
  `backend/app/features/auth/service.py`, `backend/app/main.py`,
  `backend/tests/test_authentication.py`, and this progress record.
- Latest actual checks: 72 pytest tests passed, Ruff lint and formatting checks
  passed (38 files), and Alembic detected no new upgrade operations. Tests
  cover revocation, cookie attributes, other sessions, authorization failures,
  and failed persistence. Manual logout and profile verification remain pending.
- The planned authentication backend phases through logout are implemented;
  automated checks pass, while manual end-to-end verification remains pending.
- Phase 2A adds the Next.js catch-all API route with a six-endpoint allowlist,
  explicit request headers, separate `Set-Cookie` forwarding, no-store responses,
  timeout handling, and production HTTPS enforcement for the upstream URL.
  Files: `frontend/src/app/api/v1/[...path]/route.ts`,
  `frontend/tests/api-proxy.test.mjs`, `frontend/.env.example`,
  `frontend/.gitignore`, and this progress record. Local backend configuration
  was added to the ignored `frontend/.env.local`.
- Actual checks: 12 Node proxy tests passed; frontend ESLint, TypeScript
  (`npx tsc --noEmit`), and the Next.js production build passed. Node emitted a
  module-type warning while running the tests. Live frontend-to-FastAPI browser
  integration remains pending; production deployment requires an HTTPS upstream.
- The user approved the official Signal website as the marketing landing-page
  reference and approved the browser routes and authentication flow documented
  in `docs/DECISIONS.md`. The landing page is the next implementation task,
  immediately after Phase 2A live REST proxy verification. It is not yet built.

## Roadmap

1. Phase 0 — Project/database foundation
2. Phase 1A — OTP request API
3. Phase 1B — Internal OTP verification service
4. Phase 1C — JWT, HttpOnly cookies, persistent sessions, and public OTP verification
5. Phase 1D — CSRF, profile, and logout
6. Phase 2A — Verify the same-origin REST proxy with the live backend
7. Phase 2B — Build the Signal-inspired educational marketing landing page
8. Phase 2C — Combined phone login/registration, OTP, session restoration,
   and profile setup using the approved routes
9. Phase 3 — Signal Desktop-inspired responsive chat and settings layout
10. Phase 4 — Contacts and conversations
11. Phase 5 — Direct messaging and WebSockets
12. Phase 6 — Indicators, presence, and typing
13. Phase 7 — Group messaging
14. Phase 8 — UI completion and settings
15. Phase 9 — Sample data, testing, deployment, and documentation
16. Phase 10 — Optional features, if time permits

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
