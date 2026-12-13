# Signal Clone

A Signal-inspired, full-stack real-time messaging web application built with Next.js, TypeScript, FastAPI, WebSockets, and SQLite/Async SQLAlchemy for the Scaler AI Labs SDE Fullstack assignment.

> **Links:**
> - **Live Application (Frontend — Vercel):** https://signal-reimagined.vercel.app/
> - **Backend API & WebSockets (Railway):** https://signal-clone-production-1cd3475a.up.railway.app
> - **GitHub Repository:** https://github.com/ishpreet-02/Signal-Clone

> **Educational Project Notice:** This application is an independent educational clone inspired by Signal's website and Signal Desktop interface. It is **not** the official Signal application, is not affiliated with Signal or the Signal Foundation, uses mock OTP authentication, and does **not** implement Signal Protocol end-to-end encryption.

---

## Table of Contents

1. [Project Overview](#1-project-overview)
2. [Features](#2-features)
3. [Technology Stack](#3-technology-stack)
4. [Architecture Overview](#4-architecture-overview)
5. [Project Folder Structure](#5-project-folder-structure)
6. [Local Setup Instructions](#6-local-setup-instructions)
7. [Environment Variables](#7-environment-variables)
8. [Demo Accounts & Evaluator Walkthrough](#8-demo-accounts--evaluator-walkthrough)
9. [Database Schema & ER Diagram](#9-database-schema--er-diagram)
10. [REST API Documentation](#10-rest-api-documentation)
11. [WebSocket Protocol](#11-websocket-protocol)
12. [Security & Design Decisions](#12-security--design-decisions)
13. [Testing](#13-testing)
14. [Assumptions & Limitations](#14-assumptions--limitations)
15. [Deployment](#15-deployment)

---

## 1. Project Overview

Signal Clone reproduces Signal's web onboarding experience and Signal Desktop messaging layout in a responsive browser web application:

- **Frontend:** Next.js 16 App Router application (`/` landing page, `/login`, `/verify`, `/setup-profile`, `/chats`, `/chats/[id]`, `/settings`) plus a same-origin REST proxy (`/api/v1/[...path]`).
- **Backend:** Feature-based FastAPI modular monolith (`auth`, `users`, `contacts`, `conversations`, `messages`) backed by SQLite, async SQLAlchemy, Alembic migrations, and an in-memory single-worker WebSocket connection manager.

All frontend and backend application code was implemented independently for this assignment without copying Signal source repositories.

---

## 2. Features

### Implemented Features

- **Onboarding & Authentication:**
  - Combined phone-number registration and login flow (`/login` -> `/verify` -> `/setup-profile` or `/chats`).
  - Mock OTP verification (`123456` by default) with cooldowns, hourly rate limits, attempt limits, and expiration tracking.
  - Persistent database-backed sessions (`sessions` table) paired with HttpOnly `HS256` JWT cookies, session revocation on logout, and HMAC-SHA256 CSRF validation.
- **Profile, Account & Theme Management:**
  - Initial profile setup (`/setup-profile`) and settings editing (`/settings` or in-app `SettingsModal`).
  - Display name updates (`1–100` trimmed characters), local CC0-1.0 profile portraits, legacy SVG compatibility mapping, custom profile photo upload (`JPEG`, `PNG`, `WebP` up to `5 MB`, Pillow-decoded, EXIF-stripped, resized to `<= 512×512` WebP stored under `AVATAR_UPLOAD_DIR`, `/data/avatars` in Railway), avatar replacement/removal cleanup, and confirmed sign-out.
  - Permanent account deletion (`POST /api/v1/users/me/delete-challenge`, `DELETE /api/v1/users/me`) requiring CSRF, exact `Origin`, `"DELETE"` confirmation, and mock-OTP verification: revokes all active sessions, invalidates tickets and WebSockets, deletes contacts, deterministically promotes the earliest active group member when deleting the sole admin, and anonymizes the user row (`Deleted account` tombstone) while preserving shared conversation histories.
  - Functional **Dark Mode** (`Light`, `Dark`, `System default`) via `ThemeProvider` and `[data-theme="dark"]` CSS tokens persisted in `localStorage` (`signal_theme`) with zero-flash root initialization.
- **Contacts & Direct Messaging:**
  - Exact international phone number search (`GET /api/v1/users/search`), directional saved contacts (`contacts`), and sidebar conversation filtering.
  - Canonical `min:max` direct conversation creation/reuse (`POST /api/v1/conversations/direct`).
  - Incoming message requests (`pending` / `accepted` / `blocked`) with `Accept`, `Block`, and blocker-only `Unblock` workflows (restoring prior `accepted` vs `pending` state cleanly), request cards (`Name not verified` badge), and read-receipt suppression until acceptance.
  - Persistent per-user `Clear conversation` (`POST /api/v1/conversations/{id}/clear`) backed by `conversation_members.cleared_through_message_id`, hiding prior history/previews/unread counts only for the clearing member without deleting shared messages or altering other participants' histories or receipts.
  - Bulk **Read All** (`POST /api/v1/conversations/read-all`) from the Chats sidebar dropdown, atomically marking eligible direct and group unread receipts as read for the authenticated user, broadcasting `receipt.updated` over WebSockets, and preserving incoming pending message requests, blocked conversations, group `joined_at` bounds, and clear-history watermarks.
- **Real-Time Messaging, Emojis, Attachments, Receipts, Presence & Unread State:**
  - Durable message persistence via REST (`POST /api/v1/conversations/{id}/messages`) with client-generated UUIDv4 `client_message_id` idempotency.
  - Built-in searchable, categorized **emoji picker** (`emoji-picker.tsx`) inserting directly at the composer cursor with emoji+text SQLite and WebSocket persistence.
  - **Photo & file attachments** up to **10 MB** (`JPEG`, `PNG`, `WebP`, `GIF`, `PDF`, `TXT`, `DOCX`, `XLSX`, `PPTX`) using single-use upload/download tickets over same-origin CSRF-protected APIs, direct-to-backend binary upload/download (`POST /conversations/{id}/attachments`, `GET /attachments/{id}/content`), magic-byte/OOXML/UTF-8 validation, opaque storage keys under `UPLOAD_DIR` (`/data/uploads` in Railway), image lightbox previews, and safe document downloads.
  - Post-commit WebSocket broadcasting (`message.created`, `conversation.updated`, `receipt.updated`, `typing.updated`, `presence.updated`).
  - Per-recipient `sent` / `delivered` / `read` receipts, server-derived unread counts, activity-based conversation sorting, throttled typing indicators, online/last-seen presence, and `after_id` catch-up sync after WebSocket reconnects.
- **Groups & Administration:**
  - Group creation (`POST /api/v1/conversations/groups`) up to 100 active members restricted to the actor's saved contacts, with optional predefined group icons or custom group picture upload (`JPEG`, `PNG`, `WebP` up to `5 MB`, Pillow-sanitized `<= 512×512` WebP stored under `<AVATAR_UPLOAD_DIR>/groups` via single-use staged upload tickets).
  - Group administrator permissions (`admin` vs `member`): edit group name, select predefined group avatars, upload/replace custom group pictures (`POST /api/v1/conversations/{id}/avatar/ticket` & `POST /api/v1/conversations/{id}/avatar`), or restore the default group icon; add saved contacts, remove members, and `Leave group` protection preventing the sole admin from abandoning active members. Group picture retrieval (`GET /api/v1/conversations/avatars/{avatar_id}`) is restricted to active group members and preserved if the uploader later leaves or deletes their account.
  - Membership history boundary: newly added or re-added members only retrieve messages and unread counts created at or after their active `joined_at` timestamp.

### Mandatory Placeholders & Deferred Features

- **Voice & Video Calls:** Navigation rail dialog and direct/group header call buttons open Coming Soon dialogs; no WebRTC or media capture is implemented.
- **Stories:** Navigation rail button opens a Coming Soon placeholder dialog; no story creation or expiration is implemented.
- **Linked Devices:** Rail icon and Settings category display an unavailable placeholder state; no pairing QR code or multi-device sync is implemented.
- **Privacy & Notifications Settings:** Read receipts/typing toggles in Settings and notification toggles are presentation-only previews; Chat color & wallpaper is marked Coming Soon (Light, Dark, and System themes are implemented). Blocked contacts in Privacy reflects authoritative backend blocked conversations.
- **Simulated Security Disclosure:** Safety-number/encryption notices clearly state that Signal Protocol end-to-end encryption is not implemented.
- **Deferred Optional Features:** Emoji reactions, quoted replies, disappearing messages, and advanced keyboard shortcuts remain deferred.

---

## 3. Technology Stack

| Layer | Technology | Version / Notes |
| --- | --- | --- |
| **Frontend Framework** | Next.js (App Router, Turbopack) | `16.5.1` (`frontend/package.json`) |
| **UI Library & Language** | React, TypeScript | `React 19.3.1`, `TypeScript ^5` |
| **Styling & Phone Utils** | Scoped CSS, Tailwind CSS, `libphonenumber-js`, `flag-icons` | `Tailwind 4.3.3` |
| **Frontend Linting & Tests** | ESLint (`eslint-config-next`), Node test runner (`node --test`) | 25 frontend unit tests (21 proxy, 2 avatar catalog, 2 composer) |
| **Backend Runtime & API** | Python, FastAPI, Pydantic / Pydantic Settings, Uvicorn, Pillow | `Python 3.13`, `FastAPI 0.168.0`, `Uvicorn 0.56.0`, `Pillow 13.0.0` |
| **ORM & Database** | Async SQLAlchemy, `aiosqlite`, SQLite (WAL + FK ON), Alembic | `SQLAlchemy 2.1.10`, `aiosqlite 0.22.1`, `Alembic 1.20.1` |
| **Auth & Real-Time** | `PyJWT`, WebSockets (`websockets` / Starlette) | `PyJWT 2.15.1`, `websockets 17.4` |
| **Backend Quality & Tests** | `pytest`, `httpx2`, `ruff` | `backend/requirements-dev.txt` |

---

## 4. Architecture Overview

The system separates same-origin HTTP proxying from direct authenticated WebSocket streaming while treating SQLite as the sole persistent source of truth:

```mermaid
flowchart LR
    Browser["Browser (Next.js App Router UI)"]
    Proxy["Next.js REST Proxy\n/api/v1/[...path]\n(Allowlisted Paths, Origin/Cookie Forwarding)"]
    API["FastAPI Application\n(auth, users, contacts, conversations, messages)"]
    WS["WebSocket ConnectionManager\n(/ws - In-Memory, Single Worker)"]
    Services["Feature Services\n(Short Explicit Transactions)"]
    DB[("SQLite Database\n(WAL Mode + PRAGMA foreign_keys=ON)")]

    Browser -->|"Same-Origin REST + HttpOnly Cookie + X-CSRF-Token"| Proxy
    Proxy -->|"Server-to-Server HTTP (BACKEND_API_URL)"| API
    Browser -->|"Direct WebSocket (/ws) + Single-Use Ticket Auth Frame"| WS
    API --> Services
    WS -->|"Session Re-checks & Last-Seen Updates"| Services
    Services -->|"Async SQLAlchemy + aiosqlite"| DB
    Services -->|"Post-Commit Fanout Events"| WS
    WS -->|"Real-Time Events (message.created, receipt.updated, typing.updated, presence.updated)"| Browser
```

### Key Architectural Guarantees

1. **Durable REST Writes + Post-Commit Fanout:** Messages, receipts, group edits, and request actions execute inside short `BEGIN IMMEDIATE` SQLite transactions and only broadcast over WebSocket after `await session.commit()` succeeds.
2. **Same-Origin Proxy (`frontend/src/app/api/v1/[...path]/route.ts`):** Only strictly allowlisted routes and HTTP methods can reach FastAPI over HTTP; authentication cookies stay `HttpOnly` on the frontend origin.
3. **Direct Authenticated WebSockets (`/ws`):** The browser requests a short-lived (`30s`), single-use ticket via `POST /api/v1/auth/ws-ticket`, opens a WebSocket to `NEXT_PUBLIC_BACKEND_WS_URL`, and authenticates in the first frame (`{"type": "auth", "ticket": "..."}`) without putting JWTs in query strings.
4. **Reconnection Sync:** When a WebSocket reconnects or receives conversation updates, the frontend fetches missed messages from REST using `GET /api/v1/conversations/{id}/messages?after_id=<last_id>` and reconciles by `client_message_id` and server `id`.
5. **Single-Worker SQLite Scope:** Presence, typing timers, and ticket storage live in process memory (`ConnectionManager`, `TicketStore`), matching single-instance, single-worker FastAPI deployment.

---

## 5. Project Folder Structure

```text
Signal-Clone/
├── backend/
│   ├── alembic/
│   │   ├── versions/                  # Revisions 0001 through 0007
│   │   └── env.py                     # Async Alembic runner with SQLite FK safety checks
│   ├── app/
│   │   ├── core/                      # Settings (config.py), JWT/HMAC security, UTC helpers
│   │   ├── database/                  # SQLite engine/session setup, Base, model registry
│   │   ├── features/
│   │   │   ├── auth/                  # OTP challenges, sessions, cookies, CSRF, WS tickets
│   │   │   ├── contacts/              # Directional contact CRUD & exact phone lookup
│   │   │   ├── conversations/         # Direct chats, message requests, groups & roles
│   │   │   ├── messages/              # Idempotent persistence, receipts, pagination, WS hub
│   │   │   └── users/                 # User profile model, schemas, /users/me endpoints
│   │   ├── main.py                    # FastAPI app, lifespan shutdown, no-store middleware
│   │   └── seed.py                    # Idempotent CLI seeder (python -m app.seed)
│   ├── tests/                         # Pytest regression suites (incl. migrations & seeding)
│   ├── .env.example
│   ├── alembic.ini
│   ├── pyproject.toml                 # Ruff and Pytest settings
│   ├── requirements.txt
│   └── requirements-dev.txt
├── docs/
│   ├── DECISIONS.md                   # Approved architectural decisions
│   ├── PROGRESS.md                    # Phase-by-phase implementation & verification log
│   └── PROJECT_CONTEXT.md             # Working project specification summary
├── frontend/
│   ├── public/
│   │   ├── avatars/                   # avatar-01.svg..08.svg + group-default.svg
│   │   └── illustrations/             # Landing page preview artwork
│   ├── src/
│   │   ├── app/
│   │   │   ├── api/v1/[...path]/      # Strict same-origin REST proxy handler
│   │   │   ├── chats/                 # Desktop shell, sidebar, chat thread, dialogs, settings UI
│   │   │   ├── login/                 # Combined phone login/registration screen
│   │   │   ├── settings/              # Protected /settings route returning to active chat
│   │   │   ├── setup-profile/         # Initial profile completion page
│   │   │   ├── verify/                # Mock OTP verification page
│   │   │   └── page.tsx               # Signal-inspired landing page
│   │   └── auth/                      # AuthProvider context, CSRF/session state, guards
│   ├── tests/
│   │   └── api-proxy.test.mjs         # Node tests covering allowlisting, cookies, headers
│   ├── .env.example
│   ├── next.config.ts
│   └── package.json
├── AGENTS.md
└── README.md
```

---

## 6. Local Setup Instructions

### Prerequisites

- **Python 3.13+**
- **Node.js 20+** and **npm**
- **Git**

### 1. Clone the repository

```cmd
git clone https://github.com/ishpreet-02/Signal-Clone.git
cd Signal-Clone
```

### 2. Backend setup (Windows CMD)

```cmd
cd backend
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements-dev.txt
copy .env.example .env
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8000
```

**macOS / Linux equivalent for virtual environment activation & env copy:**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
python -m alembic upgrade head
python -m app.seed
python -m uvicorn app.main:app --reload --port 8000
```

> **Note:** On a production or shared setup, replace `JWT_SECRET_KEY` and `CSRF_SECRET_KEY` in `backend/.env` with distinct random strings of at least 32 bytes.

### 3. Frontend setup (Windows CMD, in a second terminal)

```cmd
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

*(On macOS / Linux, use `cp .env.example .env.local`.)*

Open `http://localhost:3000` in your browser once both servers are running.

---

## 7. Environment Variables

### Backend (`backend/.env`)

Defined in `backend/app/core/config.py` and `backend/.env.example`:

| Variable | Scope | Required | Default / Example | Purpose |
| --- | --- | --- | --- | --- |
| `APP_NAME` | Server-only | Optional | `Signal Clone API` | FastAPI application title |
| `APP_ENV` | Server-only | Optional | `development` (`development` \| `testing` \| `production`) | Runtime mode; `production` enforces `AUTH_COOKIE_SECURE=true` |
| `DEBUG` | Server-only | Optional | `false` | FastAPI debug flag |
| `DATABASE_URL` | Server-only | Optional | `sqlite+aiosqlite:///./signal.db` | Async SQLite connection string |
| `DATABASE_BUSY_TIMEOUT_MS` | Server-only | Optional | `5000` | SQLite `PRAGMA busy_timeout` in ms (`> 0`) |
| `DATABASE_WAL_ENABLED` | Server-only | Optional | `true` | Enables SQLite WAL journal mode |
| `MOCK_OTP` | Server-only | Optional | `123456` | Fixed 6-digit OTP accepted by mock verification (`^\d{6}$`) |
| `OTP_EXPIRE_MINUTES` | Server-only | Optional | `5` | OTP challenge validity window in minutes |
| `OTP_MAX_ATTEMPTS` | Server-only | Optional | `5` | Maximum wrong attempts before locking a challenge |
| `OTP_RESEND_COOLDOWN_SECONDS` | Server-only | Optional | `30` | Minimum wait between OTP requests per phone number |
| `OTP_MAX_REQUESTS_PER_HOUR` | Server-only | Optional | `10` | Per-phone hourly OTP request cap |
| `TRUSTED_ORIGINS` | Server-only | Required | `["http://localhost:3000"]` | Exact `Origin` allowlist checked on state changes and WS upgrade |
| `JWT_SECRET_KEY` | Server-only | **Required** | `change-me-local-dev-jwt-secret-key-at-least-32-bytes` | HS256 JWT signing key (`>= 32` UTF-8 bytes) |
| `CSRF_SECRET_KEY` | Server-only | **Required** | `change-me-local-dev-csrf-secret-key-at-least-32-bytes` | HMAC key for session CSRF tokens (`>= 32` bytes, must differ from JWT key) |
| `JWT_ALGORITHM` | Server-only | Optional | `HS256` | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | Server-only | Optional | `10080` (7 days) | Session/cookie lifetime in minutes |
| `AUTH_COOKIE_NAME` | Server-only | Optional | `signal_session` | HttpOnly auth cookie name |
| `AUTH_COOKIE_SECURE` | Server-only | Optional | `false` | Set `true` over HTTPS in production |
| `UPLOAD_DIR` | Server-only | Optional | `uploads` (`backend/uploads` locally; `/data/uploads` in prod) | Directory for opaque persistent attachment files (relative paths resolve under `backend/`) |
| `MAX_ATTACHMENT_BYTES` | Server-only | Optional | `10485760` (`10 MB`) | Server-enforced per-attachment size cap in bytes |
| `AVATAR_UPLOAD_DIR` | Server-only | Optional | `uploads/avatars` (`backend/uploads/avatars` locally; `/data/avatars` in prod) | Directory for opaque persistent custom profile avatar `.webp` files |
| `MAX_AVATAR_BYTES` | Server-only | Optional | `5242880` (`5 MB`) | Server-enforced custom profile photo upload size cap in bytes |

### Frontend (`frontend/.env.local`)

Defined in `frontend/.env.example`:

| Variable | Scope | Required | Default / Example | Purpose |
| --- | --- | --- | --- | --- |
| `BACKEND_API_URL` | Server-only (Route Handler) | **Required** | `http://127.0.0.1:8000` | Upstream FastAPI origin used by `/api/v1/[...path]` proxy (requires `https:` when `NODE_ENV=production`) |
| `NEXT_PUBLIC_BACKEND_WS_URL` | Browser-exposed | **Required** | `ws://127.0.0.1:8000/ws` | Direct WebSocket endpoint opened by client components (`wss://...` in HTTPS deployments) |
| `NEXT_PUBLIC_BACKEND_API_URL` | Browser-exposed | Optional | `http://127.0.0.1:8000` (`https://...` in prod) | Direct FastAPI origin for 10 MB ticketed attachments (derived from `NEXT_PUBLIC_BACKEND_WS_URL` if unset) |

---

## 8. Demo Accounts & Evaluator Walkthrough

Running `python -m app.seed` inserts **8 demo users** (no active sessions or OTP challenges are pre-created; every account logs in via the normal mock OTP flow using OTP **`123456`**):

| # | Display Name | Phone Number | Avatar | Role in Demo Data |
| --- | --- | --- | --- | --- |
| 1 | **Aarav Sharma** *(Primary)* | `+12025550101` | `avatar-01.svg` | Admin of `College Friends`, 2 unread messages from Riya, incoming request from Arjun, room to chat with Ananya |
| 2 | **Riya Kapoor** *(Primary)* | `+12025550102` | `avatar-02.svg` | Admin of `Project Team`, accepted chats, incoming request from Meera |
| 3 | **Aditya Singh** | `+12025550103` | `avatar-03.svg` | Direct chats with Aarav & Kabir; member of `College Friends` and `Project Team` |
| 4 | **Simran Kaur** | `+12025550104` | `avatar-04.svg` | Admin of `Weekend Plans`, accepted chats with Riya & Ananya |
| 5 | **Kabir Mehta** | `+12025550105` | `avatar-05.svg` | Mid-history member of `Project Team` (sees 12/16 messages), blocked direct chat from Meera |
| 6 | **Ananya Verma** | `+12025550106` | `avatar-06.svg` | Member of `Weekend Plans`; no existing chat with Aarav (usable to test new chat creation) |
| 7 | **Arjun Malhotra** | `+12025550107` | `avatar-07.svg` | Outgoing pending message request sent to Aarav |
| 8 | **Meera Joshi** | `+12025550108` | `avatar-08.svg` | Outgoing pending request to Riya; blocked by Kabir |

### Seeded Conversation & State Summary

- **24 directional contact pairs:** Mix of mutual contacts, one-way saved contacts (e.g., Aarav -> Meera), and unsaved pairs (e.g., Aarav & Ananya, Aarav & Arjun).
- **9 direct conversations:** 6 accepted (`Aarav<->Riya`, `Aarav<->Aditya`, `Aarav<->Kabir`, `Riya<->Simran`, `Aditya<->Kabir`, `Simran<->Ananya`), 2 incoming pending requests (`Arjun->Aarav`, `Meera->Riya`), and 1 blocked conversation (`Meera->Kabir`, blocked by Kabir).
- **3 group conversations:** `College Friends` (5 members), `Project Team` (4 members, Kabir joined mid-history), `Weekend Plans` (4 members, default group avatar).
- **104 messages** with realistic timestamps and mixed per-recipient `sent`, `delivered`, and `read` receipts.

### Quick Evaluator Walkthrough

1. **Multi-user local setup:** Open two separate browser sessions (for example, regular Chrome window + Incognito window, or Chrome + Edge/Firefox) because the HttpOnly session cookie is scoped per browser profile.
2. **Sign in as Primary Users:**
   - Browser 1: Go to `/`, click **Get Started**, sign in with `+12025550101` (Aarav) and OTP `123456`.
   - Browser 2: Sign in with `+12025550102` (Riya) and OTP `123456`.
3. **Real-Time Direct Messaging & Receipts:** Open **Riya Kapoor** in Browser 1 -> unread messages mark as read (`read` receipt propagates to Browser 2); send a message and observe live delivery, typing indicator (`...`), and online/last-seen updates.
4. **Incoming Message Request & Unblock:** In Browser 1 (Aarav), open **Arjun Malhotra** -> inspect the Signal-style profile card and `Name not verified` badge -> click **Accept** or **Block**; test **Unblock** from the blocked banner, Conversation Info, or **Settings -> Privacy -> Blocked conversations** (blocker-only).
5. **New Direct Conversation:** Click the Compose icon (`New message`) in Aarav's sidebar, search `+12025550106` (Ananya Verma), optionally add to contacts, and start a fresh direct thread.
6. **Groups & Admin Permissions:** Open **College Friends** as Aarav (`admin`) -> open Group Info (`i`) to edit name/avatar, add a saved contact (`Meera Joshi`), or remove a member. As Riya (`admin` of **Project Team**), test admin actions and compare **Project Team** history against Kabir (`+12025550105`), who only sees messages after his `joined_at` timestamp.
7. **Settings & Placeholders:** Click the **Settings** rail button (or visit `/settings`) -> edit Aarav's display name/avatar, inspect **Privacy -> Blocked contacts**, and confirm **Calls**, **Stories**, and **Linked Devices** display honest placeholder states.

---

## 9. Database Schema & ER Diagram

All 9 tables are managed through Alembic (`0001_core_schema` -> `0002_message_request_state` -> `0003_message_request_accepted_at` -> `0004_group_avatar` -> `0005_conversation_clear_watermark` -> `0006_account_deletion` -> `0007_message_attachments`) and enforced with SQLite `PRAGMA foreign_keys = ON`.

```mermaid
erDiagram
    users ||--o{ otp_challenges : "phone_number"
    users ||--o{ sessions : "has"
    users ||--o{ contacts : "owner_id"
    users ||--o{ contacts : "contact_id"
    users ||--o{ conversations : "created_by / requester / blocked_by"
    users ||--o{ conversation_members : "member"
    conversations ||--o{ conversation_members : "contains"
    conversations ||--o{ messages : "stores"
    users ||--o{ messages : "sends"
    messages ||--o| attachments : "attaches"
    messages ||--o{ message_receipts : "tracks"
    users ||--o{ message_receipts : "recipient"

    users {
        INTEGER id PK
        VARCHAR_16 phone_number UK "NOT NULL"
        VARCHAR_100 display_name "NULLABLE"
        VARCHAR_500 avatar_url "NULLABLE"
        DATETIME last_seen_at "NULLABLE"
        DATETIME deleted_at "NULLABLE (0006)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    otp_challenges {
        UUID id PK
        VARCHAR_16 phone_number "NOT NULL, IX"
        INTEGER attempt_count "NOT NULL, CHECK >= 0"
        DATETIME expires_at "NOT NULL"
        DATETIME consumed_at "NULLABLE"
        DATETIME created_at "NOT NULL, IX"
    }

    sessions {
        UUID id PK
        INTEGER user_id FK "NOT NULL, IX, CASCADE"
        DATETIME expires_at "NOT NULL, IX"
        DATETIME revoked_at "NULLABLE"
        DATETIME created_at "NOT NULL"
    }

    contacts {
        INTEGER id PK
        INTEGER owner_id FK "NOT NULL, CASCADE, UQ(owner,contact)"
        INTEGER contact_id FK "NOT NULL, CASCADE, CHECK(owner!=contact)"
        DATETIME created_at "NOT NULL"
    }

    conversations {
        INTEGER id PK
        VARCHAR_10 type "CHECK('direct'|'group')"
        VARCHAR_100 name "NULLABLE (required for group)"
        VARCHAR_255 avatar_url "NULLABLE (0004)"
        VARCHAR_64 direct_key UK "NULLABLE (required for direct)"
        VARCHAR_10 message_request_status "NULLABLE (0002)"
        INTEGER message_requester_id FK "NULLABLE (0002)"
        INTEGER message_request_blocked_by_id FK "NULLABLE (0002)"
        DATETIME message_request_accepted_at "NULLABLE (0003)"
        INTEGER created_by_id FK "NULLABLE, SET NULL"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    conversation_members {
        INTEGER id PK
        INTEGER conversation_id FK "NOT NULL, CASCADE, UQ(conv,user)"
        INTEGER user_id FK "NOT NULL, CASCADE, IX(user,conv)"
        VARCHAR_10 role "CHECK('admin'|'member')"
        INTEGER cleared_through_message_id "NULLABLE (0005)"
        DATETIME joined_at "NOT NULL"
        DATETIME left_at "NULLABLE"
    }

    messages {
        INTEGER id PK
        INTEGER conversation_id FK "NOT NULL, CASCADE, IX(conv,id)"
        INTEGER sender_id FK "NOT NULL, CASCADE, UQ(sender,client_msg_id)"
        UUID client_message_id "NOT NULL, UQ(sender,client_msg_id)"
        TEXT content "CHECK(0..10000 with attachment else 1..10000)"
        BOOLEAN has_attachment "NOT NULL (0007)"
        DATETIME created_at "NOT NULL"
        DATETIME edited_at "NULLABLE"
    }

    attachments {
        INTEGER id PK
        INTEGER message_id FK "NOT NULL, CASCADE, UQ"
        VARCHAR_255 original_filename "NOT NULL"
        VARCHAR_128 storage_key UK "NOT NULL"
        VARCHAR_128 content_type "NOT NULL"
        INTEGER size_bytes "NOT NULL, CHECK > 0"
        BOOLEAN is_image "NOT NULL"
        DATETIME created_at "NOT NULL"
    }

    message_receipts {
        INTEGER id PK
        INTEGER message_id FK "NOT NULL, CASCADE, UQ(msg,user)"
        INTEGER user_id FK "NOT NULL, CASCADE, IX(user,msg)"
        DATETIME delivered_at "NULLABLE"
        DATETIME read_at "NULLABLE"
        DATETIME created_at "NOT NULL"
    }
```

### Schema Design Rationale

- **Directional Contacts:** `(owner_id, contact_id)` is directional with `CHECK (owner_id != contact_id)` and `UNIQUE (owner_id, contact_id)` so user A saving user B does not force B to trust or auto-accept messages from A.
- **Canonical Direct Key:** Direct conversations store `direct_key = f"{min(u1, u2)}:{max(u1, u2)}"` with a unique constraint so concurrent conversation creation never splits a pair into two threads.
- **Unified Direct & Group Conversation Model:** Both `direct` and `group` threads share `conversations`, `conversation_members`, `messages`, and `message_receipts`, enforced via `ck_conversations_valid_conversation_details` and `ck_conversations_valid_type`.
- **Membership-Based Authorization:** Active participation (`left_at IS NULL`) determines read, write, receipt, and WebSocket fan-out eligibility.
- **Per-Recipient Receipts & Unread Derivation:** `message_receipts` stores `(message_id, user_id)` rows for eligible recipients only (never the sender), so unread counts are derived directly from persistent receipt rows rather than drift-prone counters.
- **Idempotent Message Sending:** `UNIQUE (sender_id, client_message_id)` allows safe retries on flaky networks without duplicating messages.
- **Message-Request State (`0002`–`0003`):** First direct contact checks whether the recipient already saved the sender (`accepted` vs `pending`), records `message_requester_id`, `message_request_blocked_by_id`, and `message_request_accepted_at`, and restricts replies/read receipts while `pending` or `blocked`.
- **Group History Visibility:** Group message queries filter `Message.created_at >= ConversationMember.joined_at`, ensuring added or re-added members do not retroactively read prior group messages or trigger historical unread counts.
- **Per-User Clear Watermark (`0005`):** `conversation_members.cleared_through_message_id` stores an atomic integer message-ID boundary per participant so clearing a direct or group chat hides older messages, previews, and unread counts only for that member while preserving shared messages, contacts, and new post-clear activity.
- **Account Deletion Tombstone (`0006`):** Deleting an account revokes all sessions, clears contacts, transfers sole-admin ownership deterministically to the earliest-joined active group member, releases the phone number (`del:<id>`), sets `deleted_at`, and clears personal profile fields while preserving shared histories under `"Deleted account"`.
- **Attachment Metadata & Storage (`0007`):** `attachments` pairs `1:1` with `messages` (`has_attachment = 1` permits caption-free attachments) while actual file bytes live under `UPLOAD_DIR` (`/data/uploads`) using opaque UUID keys retrieved only via single-use authorized tickets.

---

## 10. REST API Documentation

All REST API endpoints are served by FastAPI under `/api/v1` (except `/health`) and accessed by the browser through the Next.js proxy `/api/v1/[...path]`. FastAPI interactive OpenAPI documentation is available locally at `http://127.0.0.1:8000/docs` and `http://127.0.0.1:8000/redoc`.

| Feature | Method & Path | Purpose | Auth / Protection |
| --- | --- | --- | --- |
| **Health** | `GET /health` | Service liveness check | Public |
| **Auth** | `POST /api/v1/auth/request-otp` | Create OTP challenge (mock code `123456`) | Exact `Origin` check, cooldown/rate limits |
| **Auth** | `POST /api/v1/auth/verify-otp` | Verify OTP, create DB `Session`, set HttpOnly cookie + return CSRF token | Exact `Origin`, `application/json`, atomic challenge check |
| **Auth** | `GET /api/v1/auth/csrf` | Derive current session's CSRF token | Auth cookie |
| **Auth** | `POST /api/v1/auth/ws-ticket` | Issue single-use 30s WebSocket auth ticket (max 5/min/session) | Auth cookie + Origin + `X-CSRF-Token` |
| **Auth** | `POST /api/v1/auth/logout` | Revoke DB `Session` (`revoked_at`) & delete auth cookie (`204`) | Auth cookie + Origin + `X-CSRF-Token` |
| **Users** | `GET /api/v1/users/me` | Fetch authenticated user's profile | Auth cookie |
| **Users** | `PATCH /api/v1/users/me` | Update `display_name` / `avatar_url` (cleans up replaced/removed custom avatar files) | Auth cookie + Origin + `X-CSRF-Token` |
| **Users** | `POST /api/v1/users/me/avatar/ticket` | Issue 60s single-use custom avatar upload ticket (`<= 5 MB`, JPEG/PNG/WebP) | Auth cookie + Origin + `X-CSRF-Token` |
| **Users** | `POST /api/v1/users/me/avatar` | Direct-to-backend upload (`X-Upload-Ticket`), strips EXIF, resizes `<= 512×512` WebP | Exact `Origin` + single-use upload ticket + active session |
| **Users** | `GET /api/v1/users/avatars/{avatar_id}` | Serve active custom avatar WebP with `nosniff` and private immutable cache | Auth cookie + active DB owner match (`404` otherwise) |
| **Users** | `POST /api/v1/users/me/delete-challenge` | Issue mock-OTP challenge for account deletion reauth | Auth cookie + Origin + `X-CSRF-Token` |
| **Users** | `DELETE /api/v1/users/me` | Permanently tombstone account, revoke sessions/WS, transfer group admin (`204`) | Auth cookie + Origin + `X-CSRF-Token` + `"DELETE"` + OTP |
| **Contacts** | `GET /api/v1/contacts` | List saved contacts (optional `?search=`) | Auth cookie |
| **Contacts** | `GET /api/v1/users/search` | Look up user by exact international `?phone_number=` | Auth cookie |
| **Contacts** | `POST /api/v1/contacts` | Save another registered user to contacts | Auth cookie + Origin + `X-CSRF-Token` |
| **Conversations** | `GET /api/v1/conversations` | List active conversations ordered by latest activity | Auth cookie |
| **Conversations** | `GET /api/v1/conversations/{conversation_id}` | Fetch single active conversation metadata | Auth cookie + active membership |
| **Conversations** | `POST /api/v1/conversations/{conversation_id}/clear` | Set per-member `cleared_through_message_id` watermark | Auth cookie + Origin + `X-CSRF-Token` + active membership |
| **Conversations** | `POST /api/v1/conversations/read-all` | Atomically mark all eligible unread direct & group receipts as read | Auth cookie + Origin + `X-CSRF-Token` + request/history rules |
| **Conversations** | `POST /api/v1/conversations/direct` | Create or retrieve canonical direct conversation | Auth cookie + Origin + `X-CSRF-Token` |
| **Requests** | `POST /api/v1/conversations/{conversation_id}/request/{action}` | `accept` incoming pending request or `block` request/chat | Auth cookie + Origin + `X-CSRF-Token` + recipient/member rules |
| **Requests** | `POST /api/v1/conversations/{conversation_id}/unblock` | Unblock blocked direct chat (restores `accepted` vs `pending` state) | Auth cookie + Origin + `X-CSRF-Token` + blocker-only (`blocked_by_id`) |
| **Groups** | `POST /api/v1/conversations/groups/avatar/ticket` | Issue 60s single-use staged group creation avatar upload ticket (`<= 5 MB`) | Auth cookie + Origin + `X-CSRF-Token` |
| **Groups** | `POST /api/v1/conversations/groups/avatar` | Direct-to-backend staged group avatar upload (`X-Upload-Ticket`), `<= 512×512` WebP | Exact `Origin` + single-use upload ticket + active session |
| **Groups** | `POST /api/v1/conversations/groups` | Create group (creator=`admin`, members=saved contacts, max 100, optional predefined or `staged_avatar_token`) | Auth cookie + Origin + `X-CSRF-Token` |
| **Groups** | `POST /api/v1/conversations/{conversation_id}/avatar/ticket` | Issue 60s single-use group picture upload ticket (`<= 5 MB`) | Auth cookie + Origin + `X-CSRF-Token` + `admin` role |
| **Groups** | `POST /api/v1/conversations/{conversation_id}/avatar` | Direct-to-backend group picture replacement (`X-Upload-Ticket`), cleans up prior custom file, broadcasts update | Exact `Origin` + single-use upload ticket + active `admin` |
| **Groups** | `GET /api/v1/conversations/avatars/{avatar_id}` | Serve active group custom picture WebP with `nosniff` and private immutable cache | Auth cookie + active group membership (`404` otherwise) |
| **Groups** | `PATCH /api/v1/conversations/{conversation_id}` | Update group `name` / `avatar_url` (cleans up replaced/restored custom group avatar files) | Auth cookie + Origin + `X-CSRF-Token` + `admin` role |
| **Groups** | `GET /api/v1/conversations/{conversation_id}/members` | List active group participants | Auth cookie + active group membership |
| **Groups** | `POST /api/v1/conversations/{conversation_id}/members` | Add saved contacts to group | Auth cookie + Origin + `X-CSRF-Token` + `admin` role |
| **Groups** | `DELETE /api/v1/conversations/{conversation_id}/members/{member_id}` | Remove active member (blocks sole admin removing self with others) | Auth cookie + Origin + `X-CSRF-Token` + `admin` role |
| **Groups** | `POST /api/v1/conversations/{conversation_id}/leave` | Leave group (`204`; blocks sole admin leaving with other active members) | Auth cookie + Origin + `X-CSRF-Token` + active group membership |
| **Messages** | `GET /api/v1/conversations/{conversation_id}/messages` | Paginated chronological history (`?before_id=`, `?after_id=`, `?limit=1..100`) | Auth cookie + active membership (+ group `joined_at` filter) |
| **Messages** | `POST /api/v1/conversations/{conversation_id}/messages` | Persist message with `client_message_id` idempotency (`201`) | Auth cookie + Origin + `X-CSRF-Token` + membership/request state |
| **Attachments** | `POST /api/v1/conversations/{conversation_id}/attachments/ticket` | Issue 60s single-use direct upload ticket (size <= `10 MB`) | Auth cookie + Origin + `X-CSRF-Token` + membership/request state |
| **Attachments** | `POST /api/v1/conversations/{conversation_id}/attachments` | Direct-to-backend binary upload (`X-Upload-Ticket`, magic-byte validated, `201`) | Exact `Origin` + single-use upload ticket + active session |
| **Attachments** | `POST /api/v1/attachments/{attachment_id}/ticket` | Issue 30s single-use download/preview ticket | Auth cookie + Origin + `X-CSRF-Token` + history access (`joined_at`/clear bounds) |
| **Attachments** | `GET /api/v1/attachments/{attachment_id}/content` | Stream image (`inline`) or document (`attachment`) with `nosniff` | Single-use `?ticket=` or Auth cookie + history access |
| **Receipts** | `POST /api/v1/conversations/{conversation_id}/receipts` | Acknowledge `delivered` or `read` for up to 100 `message_ids` | Auth cookie + Origin + `X-CSRF-Token` + request state |

---

## 11. WebSocket Protocol

- **Endpoint:** `/ws` (`NEXT_PUBLIC_BACKEND_WS_URL`, e.g. `ws://127.0.0.1:8000/ws`)
- **Connection & Authentication:**
  1. Client fetches a single-use ticket (`30s` TTL, max `5` per minute per session) via `POST /api/v1/auth/ws-ticket`.
  2. Browser connects to `/ws`. Backend checks exact `Origin` against `TRUSTED_ORIGINS` (`1008` close on mismatch).
  3. Within `5s`, client must send `{"type": "auth", "ticket": "<ticket>"}` (`<= 1024` bytes). Server validates and consumes the ticket, confirms the DB session is unrevoked/unexpired, registers the connection (max `8` per user, `1000` total), replies `{"type": "authenticated"}`, and broadcasts online presence to accepted direct contacts.
  4. Backend re-checks DB session validity every `20s` and closes idle connections after `45s` without frames (including heartbeats). Maximum event payload size is `50,000` bytes.

### Client -> Server Frames

| `type` | Payload | Purpose |
| --- | --- | --- |
| `auth` | `{"type": "auth", "ticket": "..."}` | First-frame single-use ticket authentication |
| `ping` | `{"type": "ping"}` | Heartbeat keep-alive; receives `{"type": "pong"}` |
| `presence.subscribe` | `{"type": "presence.subscribe", "conversation_id": 12}` | Requests current `presence.updated` snapshot for participants of an accepted conversation |
| `typing.start` | `{"type": "typing.start", "conversation_id": 12}` | Broadcasts `typing.updated` (`expires_in: 6`, rate-limited per connection to `0.75s`) |
| `typing.stop` | `{"type": "typing.stop", "conversation_id": 12}` | Clears typing state early for the conversation |

### Server -> Client Events

| `type` | Trigger | `data` / Payload |
| --- | --- | --- |
| `authenticated` | Ticket + DB session verified | `{"type": "authenticated"}` |
| `pong` | Response to `ping` | `{"type": "pong"}` |
| `message.created` | Message committed via `POST .../messages` | Full `MessageResponse` object (`id`, `conversation_id`, `sender_id`, `client_message_id`, `content`, `created_at`, `sender_name`, `sender_avatar_url`, `status`) |
| `receipt.updated` | Receipts committed via `POST .../receipts` | `ReceiptUpdate` (`conversation_id`, `message_id`, `user_id`, `delivered_at`, `read_at`) |
| `conversation.updated` | Request accept/block, group create/rename/avatar/member change/leave | `{"conversation_id": <int>}` (clients re-fetch conversation metadata & sync) |
| `typing.updated` | `typing.start`, `typing.stop`, 6s expiry, or disconnect | `{"conversation_id": <int>, "user_id": <int>, "is_typing": <bool>, "expires_in": <int>}` |
| `presence.updated` | First socket connect, last socket disconnect, or `presence.subscribe` | `{"user_id": <int>, "online": <bool>, "last_seen_at": <ISO-8601 UTC or null>}` |

---

## 12. Security & Design Decisions

- **HttpOnly JWT Cookie + Session Revocation:** Authentication tokens are signed with HS256 (`JWT_SECRET_KEY`), stored only in HttpOnly `SameSite=Lax` cookies, and backed by rows in `sessions` so logout and server checks revoke access immediately.
- **HMAC-SHA256 CSRF & Exact Origin Validation:** State-changing endpoints require both an exact `Origin` matching `TRUSTED_ORIGINS` and a valid `X-CSRF-Token` HMAC bound to the DB `session_id` via a distinct `CSRF_SECRET_KEY`.
- **Same-Origin Proxy Allowlist:** `frontend/src/app/api/v1/[...path]/route.ts` rejects encoded path traversal (`%`, `\`), unknown endpoints (`404`), unsupported methods (`405`), and unauthenticated redirects (`502`).
- **Cache-Control Hardening:** Auth, profile, contacts, conversation, and message responses set `Cache-Control: no-store`, including unhandled error fallback JSON responses in middleware.
- **SQLite Integrity & Atomic Writes:** All connections enable `PRAGMA foreign_keys = ON` and `busy_timeout = 5000`; conversation/message writes use `BEGIN IMMEDIATE` and capture scalar IDs before rollback to preserve atomic rollback safety.
- **Mock OTP Boundary:** Mock OTP (`123456`) facilitates assignment demonstration only—it does not verify real telephone ownership or deliver SMS messages, and this project should not be used for sensitive production communications.

---

## 13. Testing

### Verification Commands

**Backend (`backend/`):**

```cmd
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m ruff format --check .
.venv\Scripts\python.exe -m alembic check
.venv\Scripts\python.exe -m pytest -vv tests/test_seed.py -o faulthandler_timeout=20
.venv\Scripts\python.exe -m pytest -q
```

**Frontend (`frontend/`):**

```cmd
npm run lint
npx tsc --noEmit
npm run build
node --test tests/*.test.mjs
```

### Verification Status

| Check | Status | Notes |
| --- | --- | --- |
| **Targeted backend pytest (Custom Group Pictures)** | **14 passed, 0 failed** (`8.57s`) | Verified `test_group_avatars.py` (`3/3`), `test_conversations.py` (`5/5`), `test_custom_avatars.py` (`3/3`), `test_account_deletion.py` (`3/3`); prior full suite `134 passed`, full updated `pytest -q` awaiting user execution |
| **Backend Ruff & Alembic check** | **Passed** | `ruff check .` (0 errors), `ruff format --check .` (71 Python files), and `alembic check` (`No new upgrade operations detected.`) |
| **Frontend Lint, Typecheck & Build** | **Passed** | `npm run lint` (0 errors), `npx tsc --noEmit`, and `npm run build` (`10/10` pages) |
| **Frontend Unit Tests** | **25 passed, 0 failed** | `api-proxy.test.mjs` (`21/21`), `avatars.test.mjs` (`2/2`), `composer-helpers.test.mjs` (`2/2`) |
| **Hosted Redeploy & Multi-Browser Acceptance** | **Awaiting user execution** | Commit/push changes and run live multi-browser group avatar verification |

---

## 14. Assumptions & Limitations

1. **Mock OTP Authentication:** Verification uses a fixed configurable code (`MOCK_OTP=123456`); no SMS gateway or carrier verification is present.
2. **Simulated Encryption:** Messages are stored as plain text in SQLite so server-side history, previews, and unread queries work; Signal Protocol end-to-end encryption and cryptographic safety numbers are not implemented.
3. **Mandatory Placeholders:** Voice/video calls, Stories, Linked Devices, read/typing/notification toggles, and Change Phone Number remain placeholder/Coming Soon features.
4. **Deferred Optional Features:** Emoji reactions, quoted replies, disappearing messages, and advanced keyboard shortcuts are deferred.
5. **Single-Worker WebSocket & Ticket State:** `ConnectionManager`, `TicketStore`, and `AttachmentTicketStore` are in-memory; running multiple Uvicorn workers or horizontally scaled backend containers without sticky external state would split real-time broadcasts and ticket lookups.
6. **Persistent Volume & Attachment Cap:** SQLite `signal.db` (`-wal`/`-shm`) and `UPLOAD_DIR` (`/data/uploads`) must reside on persistent disk storage, not ephemeral serverless directories. Direct ticketed uploads enforce a `10 MB` (`MAX_ATTACHMENT_BYTES=10485760`) server limit while bypassing Vercel's `4.5 MB` proxy body limit.
7. **Group Membership & Account Deletion Policy:** Added or re-added group members can only read messages created at or after their active `joined_at` timestamp; sole admins must remove other members before regular `leave_group`, whereas `DELETE /api/v1/users/me` automatically promotes the earliest-joined active member (`ORDER BY joined_at ASC, user_id ASC`) to keep remaining groups manageable and preserves shared histories under `"Deleted account"`.

---

## 15. Deployment

Production deployment runs on **Vercel (frontend)** and **Railway (backend + persistent SQLite `/data` volume)**:

- **Live Application (Frontend):** https://signal-reimagined.vercel.app/
- **Backend Service:** https://signal-clone-production-1cd3475a.up.railway.app
- **GitHub Repository:** https://github.com/ishpreet-02/Signal-Clone

See the complete step-by-step instructions, environment-variable checklist, secret generation commands, and ordered domain-binding procedure in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

Summary configuration enforced in the repository:

- **Frontend Hosting (Vercel, root `frontend/`):** HTTPS origin with `BACKEND_API_URL` (`https://signal-clone-production-1cd3475a.up.railway.app`), `NEXT_PUBLIC_BACKEND_WS_URL` (`wss://signal-clone-production-1cd3475a.up.railway.app/ws`), and optional `NEXT_PUBLIC_BACKEND_API_URL` (falls back cleanly to `NEXT_PUBLIC_BACKEND_WS_URL` origin conversion when unset).
- **Backend Hosting (Railway, root `backend/`):** Python `3.13` (`backend/.python-version`), persistent volume mounted at `/data` (`DATABASE_URL=sqlite+aiosqlite:////data/signal.db`, `UPLOAD_DIR=/data/uploads`, `MAX_ATTACHMENT_BYTES=10485760`), Railway configuration at `/backend/railway.toml` with startup entrypoint `python -m app.start` running `alembic upgrade head` (to `0007_message_attachments`) before binding single-worker Uvicorn (`--workers 1`) to `0.0.0.0:$PORT`, healthcheck at `/health`, `APP_ENV=production`, `AUTH_COOKIE_SECURE=true`, strong distinct 32+ byte `JWT_SECRET_KEY` and `CSRF_SECRET_KEY`, and `TRUSTED_ORIGINS=["https://signal-reimagined.vercel.app"]`.
- **One-Time Initial Seed:** After the initial healthy Railway deploy, open a shell inside the deployed container with `railway ssh` and run `python -m app.seed` against the `/data` volume (`railway run` executes locally and must **not** be used to seed the remote persistent database). *(Do not reseed or reset an existing populated production database; push local Phase 10 updates and run `pytest -q` before final evaluation.)*
