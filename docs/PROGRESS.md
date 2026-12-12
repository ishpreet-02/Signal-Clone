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
- **Awaiting user-side pytest verification:** this environment could not start
  `backend/.venv/Scripts/python.exe` to execute the new tests.
- Corrected two Phase 1B expired/consumed test assertions to inspect typed
  result failures and verify they return no user or account creation.

## Latest user-verified results

The following results were supplied by the user and were not executed during
this documentation task:

- Pytest: 23 passed.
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
- `python -m pytest -v tests/test_otp_verification.py`: pending; the virtual
  environment interpreter was inaccessible.
- Full test suite and `alembic check`: pending user-side verification.
- User reported the pre-correction run as 36 passed and 1 failed; rerun is
  required to confirm the expected 37 passing tests.

## Current next task

**Phase 1C — JWT, cookies, and sessions.**

Do not begin until Phase 1B's full test suite is user-verified. The public OTP
verification endpoint, JWT issuance, session creation, and cookies belong to
Phase 1C.

## Roadmap

1. Phase 0 — Project/database foundation
2. Phase 1A — OTP request API
3. Phase 1B — Internal OTP verification service
4. Phase 1C — JWT, cookies, and sessions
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
