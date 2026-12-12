# Project Context

## Goal

Build a functional, responsive, Signal-inspired messaging website for the
Scaler AI Labs SDE Fullstack assignment.

## Requirements summary

This is a working summary pending cross-check against the original assignment,
which is not stored in this repository. Required outcomes discussed so far are:

- Mock-OTP registration/login, profile, persisted session, and logout.
- Contact addition/search, conversation activity ordering, previews, and unread
  indicators.
- Persistent direct messaging, real-time delivery, timestamps, receipts, typing,
  online/last-seen presence, groups, membership, and admin permissions.
- Signal Desktop-inspired UI with responsive browser layouts, forms, modals,
  search, filters, notifications, settings/placeholders, and realistic fictional
  sample data.
- Public GitHub repository, setup/architecture/database/API documentation, and
  a deployed website.

These are not claims of completed functionality.

### Mandatory placeholders and submission

- Voice calls, video calls, stories, and linked devices must be presented as
  **Coming Soon** placeholders. Actual end-to-end encryption is not implemented;
  clearly disclose any encryption-related functionality as simulated or placeholder.
- Closely reproduce Signal's visual design while independently implementing all
  application code; do not plagiarize repositories or copy Signal's application
  implementation.
- Seed the actual SQLite database with multiple users, contacts, direct and group
  conversations, and messages. Provide repeatable seeding that avoids duplicate
  records, demo login credentials in the README, and a usable application after
  database setup or deployment.
- Complete final testing and deployment. The README must document setup, tech
  stack, architecture, database schema, assumptions, mock OTP, simulated encryption,
  and placeholders, and include a proper database ER diagram.

### Optional work after mandatory completion

Defer attachments, reactions, quoted replies, disappearing messages, dark mode,
responsive design refinement, and keyboard shortcuts until mandatory features and
deployment are complete. The approved basic desktop and mobile browser layouts
remain in scope; additional responsive refinement is optional.

## Approved frontend flow

The planned landing page closely follows the visual appearance of the
[official Signal website](https://signal.org/) while clearly identifying this
project as an educational clone and avoiding unsupported encryption claims.
Its primary **Get Started** action opens a combined phone registration/login
flow backed by mock OTP. Returning users restore an existing authenticated
session without another OTP; incomplete profiles proceed to setup and completed
profiles proceed to chats. There is no separate signup page, password login, or
QR-code device linking.

The future messaging interface follows Signal Desktop and supports desktop and
mobile browsers. Approved routes are `/`, `/login`, `/verify`, `/setup-profile`,
`/chats`, `/chats/[id]`, and `/settings`. These routes and screens are planned,
not a claim that they are implemented.

## Approved stack and architecture

- Frontend: Next.js 16, React, TypeScript, Tailwind CSS, App Router.
- Backend: Python 3.13, FastAPI, Pydantic Settings.
- Persistence: SQLite, SQLAlchemy asyncio, aiosqlite, Alembic.
- Architecture: feature-based modular monolith (`backend/app/features`).

## Repository structure

```text
frontend/                 Next.js application; source is under src/app/
backend/
  app/core/               settings and UTC time utility
  app/database/           engine/session, declarative base, model registry
  app/features/           auth, users, contacts, conversations, messages
  alembic/                async Alembic environment and migrations
  tests/                  database, model, health, and OTP-request tests
docs/                     project context, progress, and decisions
```

`frontend/AGENTS.md` contains Next.js-generated version-specific agent rules;
read it before frontend changes.

## Database

The initial Alembic revision is `0001_core_schema`. Models are registered by
`backend/app/database/models.py`:

| Table | Purpose |
| --- | --- |
| `users` | Phone-identified profiles and last-seen timestamps. |
| `otp_challenges` | OTP issuance, expiry, consumption, and attempt tracking. |
| `sessions` | Active/revoked authenticated-session records. |
| `contacts` | Directional user contact relationships. |
| `conversations` | Direct and group conversation metadata. |
| `conversation_members` | Conversation membership and group roles. |
| `messages` | Persistent conversation messages. |
| `message_receipts` | Per-user delivery/read receipt timestamps. |

Group messaging reuses `conversations.type='group'`, group name/avatar, creator,
`conversation_members.role/joined_at/left_at`, `messages`, and per-recipient
`message_receipts`. Migration `0004_group_avatar` adds nullable
`conversations.avatar_url`; apply migrations with `python -m alembic upgrade
head` before running the updated application. Newly added or re-added members
can access group messages created at or after their current `joined_at`; older
history and unread state are not backfilled. Groups are limited to 100 active
members. Only saved contacts can be selected or added by an administrator.

## Local commands

From Windows CMD:

```cmd
cd backend
.venv\Scripts\activate.bat
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
python -m pytest -v
python -m ruff check .
python -m ruff format --check .
python -m alembic check
```

Frontend commands:

```cmd
cd frontend
npm install
npm run dev
npm run lint
npm run build
```

## Scope and limitations

Mock OTP does not prove phone ownership. Signal Protocol encryption is not
implemented. Native mobile/desktop apps are out of scope. Optional features are
considered only after mandatory requirements. Deployment provider is unresolved.
