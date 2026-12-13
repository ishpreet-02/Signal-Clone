# Production Deployment Guide (Railway + Vercel)

This document details the production deployment configuration for **Signal Clone** using:

- **Frontend:** Vercel (`frontend/` root directory, Next.js App Router + same-origin `/api/v1/[...path]` proxy)
- **Backend:** Railway (`backend/` root directory, FastAPI + single-worker Uvicorn + WebSockets)
- **Database:** SQLite persisted on a Railway volume mounted at `/data` (`sqlite+aiosqlite:////data/signal.db`)

> **Live Deployment & Repository:**
> - **Live Application (Vercel):** https://signal-reimagined.vercel.app/
> - **Backend API & WebSocket Service (Railway):** https://signal-clone-production-1cd3475a.up.railway.app
> - **GitHub Repository:** https://github.com/ishpreet-02/Signal-Clone

> **Important:** The ordered instructions below document the Railway + Vercel production architecture and how origins, secrets, and persistent `/data` storage are configured cleanly without weakening CSRF or origin protections.

---

## 1. Pre-Deployment Preparation: Generate Production Secrets

Before creating the Railway service, generate **two distinct** cryptographically random secrets locally (minimum 32 UTF-8 bytes each; the backend rejects matching `JWT_SECRET_KEY` and `CSRF_SECRET_KEY` values):

```cmd
python -c "import secrets; print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import secrets; print('CSRF_SECRET_KEY=' + secrets.token_urlsafe(48))"
```

Keep both outputs only in your local password manager or hosting dashboard—never commit them to Git or paste them into documentation.

---

## 2. Production Environment-Variable Checklist

### Backend (`Railway` — Service Root: `backend/`)

Variables defined in `backend/app/core/config.py`:

| Variable | Platform | Required Production Value / Example | Purpose | Secret | Redeploy Required |
| --- | --- | --- | --- | --- | --- |
| `APP_NAME` | Railway | `Signal Clone API` | FastAPI application title | No | Yes |
| `APP_ENV` | Railway | `production` | Enables production cookie enforcement (`AUTH_COOKIE_SECURE=true` required) | No | Yes |
| `DEBUG` | Railway | `false` | Disables FastAPI debug mode | No | Yes |
| `DATABASE_URL` | Railway | `sqlite+aiosqlite:////data/signal.db` | Points async SQLAlchemy & Alembic to the Railway `/data` volume | No | Yes |
| `DATABASE_BUSY_TIMEOUT_MS` | Railway | `5000` | SQLite lock wait timeout in milliseconds | No | Yes |
| `DATABASE_WAL_ENABLED` | Railway | `true` | Enables SQLite WAL mode on the persistent volume | No | Yes |
| `JWT_SECRET_KEY` | Railway | *64-char random secret (generated above)* | HS256 JWT signing key (`>= 32` UTF-8 bytes) | **Yes** | Yes |
| `CSRF_SECRET_KEY` | Railway | *64-char distinct random secret* | Session-bound HMAC-SHA256 CSRF key (must differ from `JWT_SECRET_KEY`) | **Yes** | Yes |
| `JWT_ALGORITHM` | Railway | `HS256` | JWT signing algorithm (`HS256` only) | No | Yes |
| `JWT_EXPIRE_MINUTES` | Railway | `10080` | Auth session & cookie lifetime (7 days) | No | Yes |
| `AUTH_COOKIE_NAME` | Railway | `signal_session` | HttpOnly auth cookie name forwarded by Next.js proxy | No | Yes |
| `AUTH_COOKIE_SECURE` | Railway | `true` | Requires `Secure` cookie attribute over HTTPS (mandatory when `APP_ENV=production`) | No | Yes |
| `TRUSTED_ORIGINS` | Railway | `["https://signal-reimagined.vercel.app"]` *(or `["https://YOUR-VERCEL-DOMAIN"]`)* | Exact JSON array of allowed origins for REST mutations and WebSocket upgrades (no `*` wildcards) | No | Yes |
| `MOCK_OTP` | Railway | `123456` | Fixed 6-digit demo OTP accepted by mock verification (`^\d{6}$`) | No | Yes |
| `OTP_EXPIRE_MINUTES` | Railway | `5` | OTP challenge expiry window in minutes | No | Yes |
| `OTP_MAX_ATTEMPTS` | Railway | `5` | Maximum wrong OTP attempts per challenge | No | Yes |
| `OTP_RESEND_COOLDOWN_SECONDS` | Railway | `30` | Cooldown between OTP requests for the same number | No | Yes |
| `OTP_MAX_REQUESTS_PER_HOUR` | Railway | `10` | Per-phone hourly OTP request cap | No | Yes |
| `UPLOAD_DIR` | Railway | `/data/uploads` | Persistent attachment storage directory inside the `/data` Railway volume | No | Yes |
| `MAX_ATTACHMENT_BYTES` | Railway | `10485760` | Maximum server-enforced attachment size (`10 MB`) | No | Yes |
| `AVATAR_UPLOAD_DIR` | Railway | `/data/avatars` | Persistent custom profile avatar directory inside the `/data` Railway volume | No | Yes |
| `MAX_AVATAR_BYTES` | Railway | `5242880` | Maximum server-enforced custom avatar upload size (`5 MB`) | No | Yes |

*(Railway also injects `PORT` automatically at runtime; `backend/app/start.py` binds Uvicorn to `0.0.0.0:$PORT`.)*

### Frontend (`Vercel` — Service Root: `frontend/`)

Variables defined in `frontend/src/app/api/v1/[...path]/route.ts` and `frontend/src/app/chats/use-message-socket.ts`:

| Variable | Platform | Required Production Value / Example | Purpose | Secret | Redeploy Required |
| --- | --- | --- | --- | --- | --- |
| `BACKEND_API_URL` | Vercel *(Server-only)* | `https://signal-clone-production-1cd3475a.up.railway.app` | Upstream FastAPI origin used by Next.js `/api/v1/[...path]` proxy (must be `https://` with no path, query, or trailing route) | No *(not browser-exposed)* | Yes |
| `NEXT_PUBLIC_BACKEND_WS_URL` | Vercel *(Browser-exposed)* | `wss://signal-clone-production-1cd3475a.up.railway.app/ws` | Direct WSS WebSocket endpoint used by client components (`wss://` required when `NODE_ENV=production`) | No | Yes |
| `NEXT_PUBLIC_BACKEND_API_URL` | Vercel *(Browser-exposed, optional)* | `https://signal-clone-production-1cd3475a.up.railway.app` | Direct HTTPS backend origin for ticketed 10 MB attachment and 5 MB avatar uploads (derived from `NEXT_PUBLIC_BACKEND_WS_URL` if unset) | No | Yes |

Never expose `JWT_SECRET_KEY`, `CSRF_SECRET_KEY`, or `BACKEND_API_URL` via `NEXT_PUBLIC_*` variables.

---

## 3. Ordered Deployment Procedure (Resolving Circular Origin Dependency)

Because Vercel needs the Railway domain (`BACKEND_API_URL`, `NEXT_PUBLIC_BACKEND_WS_URL`) and Railway needs the final Vercel origin (`TRUSTED_ORIGINS`), deploy in this exact sequence:

### Step A — Deploy Backend on Railway (`backend/`)

1. Push your committed branch to GitHub (`https://github.com/ishpreet-02/Signal-Clone.git`). Ensure no `.env`, `signal.db`, or backup `.db` files are committed.
2. In Railway, create a new project -> **Deploy from GitHub repo** -> select `Signal-Clone`.
3. Open **Service Settings**:
   - Set **Root Directory** to `backend` and **Config-as-code / Config Path** (if prompted) to `/backend/railway.toml`.
   - Confirm Railway reads `backend/.python-version` (`3.13`), `backend/requirements.txt`, and `/backend/railway.toml`:
     - **Start Command:** `python -m app.start` (runs `python -m alembic upgrade head` against the mounted volume, then execs `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1` without `--reload`)
     - **Healthcheck Path:** `/health`
4. Attach a **Persistent Volume**:
   - Go to **Service -> Volumes -> Add Volume**.
   - Set **Mount Path** to `/data`.
5. Add all **Backend Environment Variables** from Section 2:
   - Use `DATABASE_URL=sqlite+aiosqlite:////data/signal.db`.
   - Use your freshly generated `JWT_SECRET_KEY` and `CSRF_SECRET_KEY`.
   - Temporarily set `TRUSTED_ORIGINS=["http://localhost:3000"]` (you will replace this with the Vercel origin in Step D).
6. Under **Settings -> Networking -> Public Networking**, click **Generate Domain** and note your `YOUR-RAILWAY-DOMAIN` (e.g. `signal-clone-api-production.up.railway.app`).
7. Trigger/watch the deployment logs to verify:
   - `alembic upgrade head` completes up to `0007_message_attachments`.
   - Uvicorn starts with 1 worker on `0.0.0.0:$PORT`.
8. Verify the backend health endpoint in a browser or terminal:
   ```cmd
   curl https://YOUR-RAILWAY-DOMAIN/health
   ```
   Expected response: `{"status":"healthy"}`.

### Step B — Run Initial Database Seed Once on Railway

Do **not** put `app.seed` inside `start.py`, so container restarts never risk re-seeding modified user/demo state. Do **not** use `railway run` for seeding—`railway run` executes locally on your workstation rather than inside the remote container's `/data` volume.

Instead, enter the deployed Railway container directly via `railway ssh` and run the seed module once inside the remote environment:

```cmd
npm install -g @railway/cli
railway login
railway link
railway ssh
```

Inside the `railway ssh` shell on the deployed container:

```bash
python -m app.seed
```

Verify the command prints inserted counts for the 8 demo users, 24 contacts, 9 direct conversations, 3 groups, 104 messages, and receipts.

### Step C — Deploy Frontend on Vercel (`frontend/`)

1. In Vercel, click **Add New -> Project** and import `Signal-Clone`.
2. Set **Framework Preset** to **Next.js** and **Root Directory** to `frontend`. (No custom `vercel.json` is needed.)
3. Add the **Frontend Environment Variables** from Section 2:
   - `BACKEND_API_URL=https://YOUR-RAILWAY-DOMAIN` *(exact HTTPS origin, no `/api/v1` path)*
   - `NEXT_PUBLIC_BACKEND_WS_URL=wss://YOUR-RAILWAY-DOMAIN/ws`
4. Click **Deploy**, wait for the Next.js build (`npm run build`) to succeed, and copy the assigned public Vercel URL (`https://YOUR-VERCEL-DOMAIN`).

### Step D — Bind Vercel Origin on Railway & Redeploy

1. Return to **Railway -> Service -> Variables**.
2. Update `TRUSTED_ORIGINS` to the exact Vercel production origin (JSON array format, no trailing slash, no wildcard):
   ```text
   ["https://YOUR-VERCEL-DOMAIN"]
   ```
   *(If you later attach a custom domain, list both exact origins: `["https://YOUR-VERCEL-DOMAIN","https://chat.yourdomain.com"]`.)*
3. Trigger a **Redeploy** on Railway so the updated `TRUSTED_ORIGINS` setting takes effect.

---

## 4. Post-Deployment Verification Checklist

1. **Auth & REST Proxy:** Open `https://YOUR-VERCEL-DOMAIN` -> click **Get Started** -> sign in as `+12025550101` (Aarav Sharma) with OTP `123456`. Confirm browser DevTools Network shows same-origin calls to `https://YOUR-VERCEL-DOMAIN/api/v1/...` returning `200`, and an `HttpOnly`, `Secure`, `SameSite=Lax` cookie (`signal_session`) set on the Vercel origin.
2. **WSS Real-Time Messaging & Typing:** Open an Incognito browser window to `https://YOUR-VERCEL-DOMAIN` and sign in as `+12025550102` (Riya Kapoor) with OTP `123456`. Verify DevTools WS tab connects to `wss://YOUR-RAILWAY-DOMAIN/ws`, sends `{"type":"auth","ticket":...}`, receives `{"type":"authenticated"}`, and delivers live messages, typing indicators, receipts, and presence across both browsers.
3. **Demo Workflows:** Verify incoming request acceptance (`Arjun Malhotra`), group messaging (`College Friends`, `Project Team`), blocking/unblocking, and profile updates in **Settings**.
4. **Volume Persistence Across Restarts:** Send a new message or update a profile display name, restart the Railway backend service from the Railway dashboard, wait for `/health` to pass, refresh Vercel, and confirm the newly created message/profile update persists in `/data/signal.db`.

---

## 5. Production Security & Architecture Boundaries

- **Single Worker Required:** Keep `--workers 1` on Railway because SQLite write concurrency and in-memory `ConnectionManager` / `TicketStore` run inside one process.
- **Same-Origin Proxy Protection:** Never expose Railway directly for browser REST calls; `BACKEND_API_URL` keeps upstream routing server-side while preserving `HttpOnly` cookies on Vercel.
- **Educational Scope Notice:** Mock OTP (`123456`) does not verify real telephone ownership, and Signal Protocol end-to-end encryption is simulated rather than active; do not use this deployment for sensitive private communications.
