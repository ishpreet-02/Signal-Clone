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

## Current next task

**Phase 1B — Internal OTP verification service and user-registration logic.**

Not started according to the current source. Do not expose the public
verification endpoint yet. JWTs, session creation, and cookies belong to Phase
1C.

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
