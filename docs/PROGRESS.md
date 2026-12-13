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

### Phase 2A — Same-origin REST proxy

- Status: complete. The user verified all six endpoints through localhost:3000,
  including OTP request and verification, cookie and Retry-After forwarding,
  profile and CSRF retrieval, invalid CSRF rejection, profile update, logout,
  cookie deletion, and post-logout HTTP 401 rejection.
- The earlier implementation checks passed: 12 Node proxy tests, frontend lint,
  TypeScript (`npx tsc --noEmit`), and the Next.js production build.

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

## Latest implementation status

**Phase 9D — Production deployment preparation complete; full backend pytest suite (117 passed, 0 failed in 34.75s), backend Ruff checks (60 files), and frontend lint/tsc/build/17 proxy tests passed; live cloud deployment and manual multi-browser acceptance testing awaiting user execution.**

### Instant-navigation correction

- Root cause: with `cacheComponents` and `partialPrefetching` enabled,
  `AuthProvider` conditionally returned a loading/error shell instead of its
  `children` while session state was unresolved. That prevented Next.js 16.5.1
  from reaching the `/chats` page segment during instant-navigation validation.
- Changed `frontend/src/auth/auth-provider.tsx` so the root provider always
  renders its route children. Existing session restoration and redirect effects
  remain in the provider; loading/error rendering now occurs inside `/chats`,
  and the sign-in/verification entry pages gate their own forms while session
  restoration runs. No route-specific `instant = false` opt-out or global
  validation setting was added.
- Actual checks: `npm run lint`, `npx tsc --noEmit`, and `npm run build` passed.
  The local dev server returned HTTP 200 for `/chats`; its log showed no
  instant-navigation validation error after the change. Authenticated session
  restoration and redirects were not manually exercised because browser access
  was unavailable; those checks remain pending.

- Added `frontend/src/auth/auth-provider.tsx` and wrapped the app in it from
  `frontend/src/app/layout.tsx`. The provider restores the current profile via
  `GET /api/v1/users/me`, keeps user state and the session-bound CSRF token in
  memory, separates unauthenticated responses from connection/server errors,
  applies route redirects for profile completion, and revokes sessions through
  the existing logout endpoint. JWT handling remains in the existing HttpOnly
  cookie. Existing OTP verification now hands its authenticated user response
  to the provider; profile setup consumes shared profile state and CSRF access,
  then refreshes shared state after saving. No backend or proxy changes were made.
- Actual checks for Phase 2D: `npm run lint`, `npx tsc --noEmit`, and
  `npm run build` passed. Live checks for restoration, protected-route behavior,
  profile-completion redirects, and logout remain pending because browser
  automation was unavailable.
- **Phase 3A — Signal Desktop application shell: implemented.** Added protected
  `/chats` in `frontend/src/app/chats/page.tsx` and scoped layout styles in
  `chats.css`. It includes the navigation rail, actual authenticated profile
  avatar, account menu/logout, placeholders, and empty conversation workspace.
- **Phase 3B — Conversation sidebar and empty workspace: implemented.** The
  shell includes the Chats heading, search field, compose and unread-filter
  controls, scrollable conversation-list container, no-chat state, and
  Signal-style welcome workspace. Reusable conversation-row rendering and data
  support are in `conversation-row.tsx`. No fake conversations or messages are
  shown; compose/search/filter actions are unavailable pending conversation
  APIs. Profile setup CSS and layout spacing were not changed.
- Actual checks for Phase 3A/3B: `npm run lint`, `npx tsc --noEmit`, and
  `npm run build` passed. `/chats` returned HTTP 200 from the local Next.js
  server. Desktop/mobile geometry, live logout, and visual comparison remain
  awaiting browser verification because the browser host could not be reached.
- References: the user-provided Signal Desktop empty-state screenshot and the
  [official Signal Brand Assets guidelines](https://signal.org/brand/). The
  artwork and interface components were implemented independently. The official
  guidelines caution against confusingly similar Signal brand assets, so no
  downloaded logo or application source was used.
- The local Next dev server already on port 3000 was left running.
- Remaining scope: conversation APIs and chat behavior are not implemented;
  compose/search/filter controls are intentionally unavailable with the empty
  data source. `/settings` and conversations are not implemented. Next proposed
  phase: Phase 4 — contacts and conversations API integration, when instructed.

**Phase 3C + Phase 3D — Conversation interface and menus: implemented; interactive browser verification pending.**

- Refactored the shared shell into `frontend/src/app/chats/chat-frame.tsx`
  without changing the empty `/chats` presentation. Added typed conversation
  data in `conversation-types.ts`, reusable `ConversationHeader`,
  `MessageList`, `MessageBubble`, and `MessageComposer` components, and a
  protected `/chats/[id]` route. The active view supports incoming/outgoing and
  group messages, wrapping, date and unread dividers, timestamps, all four
  delivery status marks, optional typing labels, independently scrolling
  messages, Enter-to-send and Shift+Enter newlines. The composer exposes a
  typed callback and does not clear the draft or imply delivery unless a future
  caller confirms acceptance.
- Development-only direct and group fixtures are isolated in
  `frontend/src/app/chats/fixtures/development-conversations.ts`, dynamically
  loaded only in development for explicit `development-preview` IDs. The
  production `/chats` list remains empty and no backend data is fabricated.
- Added the accessible conversation dropdown, info panel, reusable confirmation
  dialog, and Coming Soon dialog in `conversation-menu.tsx` and
  `conversation-dialogs.tsx`. Escape, outside-click, keyboard menu navigation,
  focus trapping/restoration, functional existing logout, and non-operational
  call/search/attachment/emoji actions are handled without claiming unsupported
  work succeeded.
- Reference material: user-approved Signal Desktop empty-workspace screenshot,
  [Signal's official brand page](https://signal.org/brand/), and [Signal Support's
  Desktop chat color/theme guidance](https://support.signal.org/hc/en-us/articles/360007320951-Chat-Colors-Wallpaper-and-Themes).
  Signal's desktop screenshot archive linked from its brand page could not be
  opened by the reference browser. Components and icons are independently
  implemented; no application code or downloadable screenshots were copied.
- Actual checks: `npm run lint`, `npx tsc --noEmit`, and `npm run build` passed.
  The build includes `/chats/[id]` as a partial-prerendered route. The local
  dev server returned HTTP 200 for `/chats` and both fixture URLs, and its log
  showed no instant-navigation or prerender error. Browser automation is
  unavailable, so message layout, scrolling, composer keyboard input, menu and
  dialog interaction, and visual comparison remain awaiting manual verification.
  A production-output scan found none of the development fixture names.
- Next proposed phase remains Phase 4 — contacts and conversations APIs, after
  browser review when available.

## Prior phase verification status

Phase 4 is implemented and committed, but the backend runtime and browser
end-to-end checks recorded below remain pending. The Phase 5 work does not
change the Phase 4 contact or conversation contracts.

**Phase 4A–4D — Functional contacts and direct conversations: implemented; backend runtime and browser verification pending.**

- **4A — Contact APIs:** added authenticated `GET /api/v1/contacts` with saved
  contact filtering, exact E.164 `GET /api/v1/users/search?phone_number=...`,
  and CSRF/Origin-protected `POST /api/v1/contacts`. The owner is always taken
  from the authenticated session. Discovery excludes the current user and
  returns only public profile fields. Duplicate/self additions return conflict;
  SQLite write locking and the existing unique constraint protect concurrent
  creation. Contact relationships remain one-way.
- **4B — Direct conversations:** added CSRF-protected
  `POST /api/v1/conversations/direct`, authenticated list and detail GETs.
  Direct keys use the sorted user IDs joined with `:`; creation takes a short
  `BEGIN IMMEDIATE` transaction, revalidates the session, and persists both
  membership rows atomically. Existing pairs are reused and inactive membership
  rows are reactivated. Detail access requires active membership and returns
  404 otherwise. Responses include display/avatar/participant data, nullable
  message preview, latest activity and timestamps, and unread counts derived
  from messages and the authenticated user's read receipts. Queries batch
  participants, latest messages, and unread counts to avoid N+1 access.
- **4C — Compose and contacts UI:** enabled the existing compose control and
  added a Signal-style new-message sidebar view with saved-contact search,
  exact international-number discovery, Add Contact, and direct conversation
  selection. Requests use the existing same-origin proxy and in-memory CSRF
  mechanism. The New Group action remains disabled pending Phase 7. No fake
  contacts or conversations were added.
- **4D — Conversation sidebar and route:** the sidebar now loads real API data,
  previews, timestamps and unread counts; supports local conversation search,
  unread filtering, loading/error/no-results/empty states, and selected-row
  navigation. `/chats/[id]` fetches the authorized conversation and populates
  the existing header. Phase 5 now connects message history and the composer to
  the persistent messaging APIs.
- **No model or migration changes.** New routers are included in FastAPI; the
  proxy allowlist now permits only the required contacts/conversation routes
  and positive decimal conversation IDs for GET. All new API responses,
  including errors, use `Cache-Control: no-store`.
- **Backend tests added, execution pending:** isolated temporary-SQLite tests
  cover contact authentication, CSRF/Origin, discovery, invalid/self/duplicate
  requests, persistence/ownership and concurrent additions; direct conversation
  membership, reverse-order reuse, concurrent creation, self/nonexistent
  participants, authorization, ordering, empty previews, latest-message and
  unread calculations, CSRF/Origin, and transaction rollback. The environment's
  `.venv` Python is configured under the inaccessible WindowsApps Python path;
  `pytest`, `pip check`, and `alembic check` could not launch. No results are
  inferred from the new tests.
- **Actual available checks:** Ruff lint passed; Ruff format check passed
  (46 Python files). Frontend `npm run lint`, `npx tsc --noEmit`, and
  `npm run build` passed. Node proxy tests passed (14 tests; Node emitted the
  existing module-type warning). No database migration was created.
- **Visual references:** the user-approved Signal Desktop screenshot and the
  [official Signal Brand Assets page](https://signal.org/brand/) were reviewed.
  Signal's downloadable desktop-screen archive was inaccessible in the
  reference browser. The browser host was also unavailable, so actual desktop
  and mobile rendering, authenticated API flows and the two-account acceptance
  scenario remain awaiting manual verification.
- **Phase file grouping for review:** 4A backend files are
  `backend/app/features/contacts/{router.py,schemas.py,service.py}` and
  `backend/tests/test_contacts.py`; 4B backend files are
  `backend/app/features/conversations/{router.py,schemas.py,service.py}` and
  `backend/tests/test_conversations.py`. Shared backend registration is
  `backend/app/main.py`. 4C is `frontend/src/app/chats/conversation-sidebar.tsx`
  plus its scoped styles in `chats.css`. 4D includes `chat-frame.tsx`,
  `conversation-row.tsx`, and `conversation-route.tsx`. Proxy allowlist and
  tests are `frontend/src/app/api/v1/[...path]/route.ts` and
  `frontend/tests/api-proxy.test.mjs`.

**Phase 5A–5E — Persistent and real-time direct messaging: implemented; backend runtime and two-browser verification pending.**

- **5A — Persistent message APIs:** added authenticated
  `GET /api/v1/conversations/{id}/messages` and CSRF/Origin-protected
  `POST /api/v1/conversations/{id}/messages`. Submission derives the sender
  from the database session, restricts writes to active direct members, trims
  and bounds content, validates UUID idempotency keys, serializes SQLite writes
  with `BEGIN IMMEDIATE`, rejects key reuse with different content, and commits
  the message, recipient receipt rows, and conversation activity update
  atomically. Repeated identical requests return the persisted message. The
  existing schema was sufficient; no migration was generated. History supports
  a latest-page request, `before_id` for older messages, and `after_id` for
  synchronization, with 1–100 rows (default 50), chronological ordering, and
  explicit UTC timestamps. Responses use `Cache-Control: no-store`.
- **5B — WebSocket authentication:** added CSRF/Origin-protected
  `POST /api/v1/auth/ws-ticket`. Tickets are opaque, single-use, session-bound,
  held in a bounded process-local store, expire after 30 seconds, and are rate
  limited. `/ws` checks the exact trusted Origin, accepts the ticket only in the
  first frame within five seconds, consumes it atomically, and revalidates the
  database session before connection registration. Invalid, replayed, expired,
  timed-out, and revoked credentials are closed. Live sessions are rechecked
  every 20 seconds and on heartbeat. This follows the approved single-worker
  in-memory architecture and adds no dependency or persistent ticket data.
- **5C — Event delivery:** added a user/session-aware connection manager with
  per-user and global connection limits, serialized socket writes, bounded
  send timeouts, cleanup on disconnect/write failure, and participant-only
  `message.created` broadcasts after the message transaction commits. Offline
  users recover from SQLite history. Receipt timestamps remain unset; no
  delivered/read state, typing, presence, groups, or WebSocket subscriptions
  were added.
- **5D — Frontend integration:** extended the same-origin proxy allowlist only
  for message GET/POST paths and the WebSocket-ticket POST. The existing
  conversation route now loads persisted history, prepends older pages while
  preserving scroll position, renders real sender/time/content, optimistically
  displays pending sends, reconciles REST and socket events by server and client
  IDs, retains the composer draft and the same idempotency UUID after failures,
  and marks messages Sent only after persistence is confirmed. Sidebar preview
  ordering is refreshed from the conversation API. No JWT, CSRF token, or
  WebSocket ticket is stored in browser storage. Added the public WebSocket URL
  to `frontend/.env.example`; ignored local `frontend/.env.local` now points to
  `ws://127.0.0.1:8000/ws` for development.
- **5E — Reconnect and synchronization:** the client requests a fresh ticket on
  each attempt, reconnects with capped exponential delays, honors `Retry-After`,
  retries promptly when the browser comes online, stops when authentication is
  invalidated, and synchronizes gaps using the `after_id` REST cursor after
  every successful reconnect. It refreshes the sidebar, merges events with
  history without duplicates, and ignores stale conversation/user responses.
  One provider in the persistent `/chats` route layout owns the socket across
  the empty workspace and conversation routes, so new conversations and
  request-state changes reach the sidebar even when no conversation is open.
- **REST and WebSocket contract:** message POST body is
  `{"client_message_id":"<uuid>","content":"..."}` and returns the
  persisted message. The history response contains `messages`, `has_more`,
  `next_before_id`, and `next_after_id`. WebSocket auth first frame is
  `{"type":"auth","ticket":"<opaque-ticket>"}`; after an
  `{"type":"authenticated"}` response, clients send only `{"type":"ping"}`.
  The server emits `message.created` events containing the persisted message
  fields. WebSocket tickets and JWTs are never URL parameters.
- **Files by review checkpoint:** 5A: `backend/app/features/messages/{schemas.py,
  service.py,router.py}` and `backend/tests/test_messages.py`; 5B:
  `backend/app/features/auth/websocket_tickets.py`, ticket endpoint in
  `backend/app/features/auth/router.py`, and `/ws` handling in
  `backend/app/features/messages/realtime.py`; 5C:
  `backend/app/features/messages/realtime.py`, broadcast in
  `backend/app/features/messages/router.py`, and participant/auth tests in
  `backend/tests/test_messages.py`; 5D:
  `frontend/src/app/api/v1/[...path]/route.ts`,
  `frontend/tests/api-proxy.test.mjs`, `frontend/src/app/chats/{conversation-route.tsx,
  message-composer.tsx,message-list.tsx,conversation-types.ts,conversation-sidebar.tsx,
  chats.css,use-message-socket.ts}`, and `frontend/.env.example`; 5E:
  `frontend/src/app/chats/{use-message-socket.ts,conversation-route.tsx,
  conversation-sidebar.tsx}`. Shared registration/configuration is in
  `backend/app/main.py` and ignored `frontend/.env.local`; cross-checkpoint
-  backend coverage is in `backend/tests/test_messages.py`.
- **Actual checks in this environment:** after the integration correction,
  frontend `npm run lint`, `npx tsc --noEmit`, and `npm run build` passed. The
  first production build exposed a Next.js prerender issue because the shared
  socket provider called `usePathname()` outside Suspense; the fixture-route
  exclusion now checks `window.location.pathname` only for the client socket
  effect, and the production build then passed. The Node proxy suite passed
  (16 tests; Node emitted the existing module-type warning). Backend pytest,
  Ruff lint/format, pip check, and Alembic check were each attempted, but could
  not start because both the WindowsApps `python.exe` alias and backend `.venv`
  Python executable are inaccessible. Therefore backend automated tests,
  migration application/schema comparison, database inspection, and API/runtime
  behavior remain pending. No backend behavior is reported as runtime verified
  from authored tests alone. Two-browser delivery and recovery testing also
  remain awaiting user-side verification.
- **Manual verification when Python/browser access is available:** from
  `backend`, run `python -m alembic upgrade head` (applies
  `0003_message_request_accepted_at`), then
  `python -m uvicorn app.main:app --reload`; from `frontend`, set
  `NEXT_PUBLIC_BACKEND_WS_URL=ws://127.0.0.1:8000/ws` in ignored `.env.local`
  and run `npm run dev` (use `wss://<backend-host>/ws` in production). Sign in
  as two mock-OTP users in separate browser profiles with code `123456`, create
  or open their existing direct conversation, exchange messages, refresh both
  pages, disconnect/reconnect one browser, retry one POST with the same
  `client_message_id`, and confirm no duplicate row. Inspect `messages` and
  `message_receipts` in the configured SQLite database and verify that an
  unrelated user receives 404 and a logged-out session's socket closes.
- **Next proposed task:** Finish runtime and two-browser verification for the
  Phase 5 work, including message requests, alongside the Phase 6 verification
  listed below before proceeding to Phase 7.

**Phase 5F — Direct message requests: implemented; backend runtime and live browser verification pending.**

- The existing `conversations` table had no field that represented message
  request state; membership, contacts, and message receipts did not express
  whether the recipient had accepted or blocked a direct conversation. Added
  migration `0002_message_request_state` with nullable request status,
  requester, and blocker columns. The migration marks existing direct
  conversations with message history as accepted, preserving their current
  behavior. Existing databases must apply `python -m alembic upgrade head`.
- A direct conversation's first persisted message atomically sets its request
  to pending and records the sender. The requester can continue sending while
  pending; the recipient cannot reply until accepting. Accept and block actions
  use the existing authenticated-write dependency (Origin and session-bound
  CSRF), revalidate the session inside the SQLite write transaction, and
  persist the status. A blocked conversation rejects future sends. Existing
  history and conversation membership are retained. Report is a Coming Soon
  placeholder and does not claim that a moderation report was submitted.
- Conversation responses now expose request status, whether it is incoming or
  outgoing for the current user, and whether the current user blocked it. The
  same-origin proxy allows only `POST .../request/accept` and
  `POST .../request/block` for valid positive conversation IDs.
- The incoming request view shows the profile avatar/name, a display-only
  “Name not verified” chip, “No groups in common,” the request review actions,
  and the existing message history. The recipient's normal composer remains
  hidden until acceptance. Accepted recipients get the acceptance info row and
  Block/Report actions; blocked conversations retain history and disable the
  composer. The current desktop shell and global layout were preserved.
- Changed for this subphase: `backend/app/features/conversations/models.py`,
  `schemas.py`, `service.py`, `router.py`,
  `backend/app/features/messages/service.py`,
  `backend/alembic/versions/0002_message_request_state.py`,
  `backend/tests/test_messages.py`,
  `frontend/src/app/api/v1/[...path]/route.ts`,
  `frontend/src/app/chats/conversation-route.tsx`, `message-list.tsx`,
  `conversation-types.ts`, `chats.css`, `frontend/tests/api-proxy.test.mjs`,
  and this progress record. The existing request-response proxy tests cover the
  two allowed actions and reject invalid actions/methods. Backend tests were
  added for pending state, blocked replies, acceptance, recipient replies,
  persisted state, authorization, Origin/CSRF failures, and idempotent block.
- A review identified that accepted state alone cannot place the acceptance
  system event in the message timeline after later messages exist. With the
  user's approval, migration `0003_message_request_accepted_at` adds nullable
  `message_request_accepted_at`; accepting a request persists the timestamp,
  and the API returns it for the frontend's chronological system event. Later
  messages do not alter this timestamp. Existing already-accepted conversations
  remain accepted and receive no fabricated historical timestamp.
- First-message integration preserves saved-contact behavior: a new direct
  conversation becomes accepted when its recipient already has the sender in
  Contacts; otherwise the first persisted message marks it pending. Acceptance
  and block changes broadcast a post-commit `conversation.updated` event with
  only the conversation ID. A shared chat socket provider persists across
  `/chats` routes, so sidebar data refreshes even when the receiving user is at
  the empty workspace. Accepted conversations render the persisted acceptance
  time once in chronological message history.
- Additional Phase 5 integration files: new migration
  `backend/alembic/versions/0003_message_request_accepted_at.py`, changes to
  `backend/app/features/messages/realtime.py` and
  `backend/app/features/messages/service.py`,
  `frontend/src/app/chats/layout.tsx`, `message-realtime-provider.tsx`,
  `chat-frame.tsx`, `use-message-socket.ts`, `conversation-route.tsx`,
  `message-list.tsx`, `conversation-types.ts`, and `chats.css`.
- Focused backend tests were added for saved-contact first sends, persistent
  acceptance time, acceptance/block WebSocket refresh events, concurrent
  accept-vs-reply and block-vs-message behavior, direct-only history, and request
  rollback. They are authored but **not runtime verified** because Python could
  not launch. Frontend `npm run lint`, `npx tsc --noEmit`, `npm run build`, and
  all 16 Node proxy tests passed; Node emitted its existing module-type warning.
  The standalone `ruff.exe check .` and `ruff.exe format --check .` commands now
  pass for all 54 backend files. Backend pytest, pip check, `alembic check`,
  migration application, and database inspection remain pending because the
  Python interpreter cannot launch. Browser/two-account behavior is awaiting user-side
  verification.
- Actual frontend checks: `npm run lint`, `npx tsc --noEmit`,
  `npm run build`, and all 16 Node proxy tests passed; Node printed its existing
  module-type warning. The first production build exposed a Next.js prerender
  issue because the shared socket provider called `usePathname()` outside
  Suspense. The development-fixture exclusion now reads
  `window.location.pathname` only for the client socket effect, and the final
  production build passed. The standalone backend `ruff.exe check .` and
  `ruff.exe format --check .` commands pass for all 54 Python files. Backend
  pytest, pip check, and `alembic check` could not start because both the
  WindowsApps `python.exe` alias and backend `.venv` Python launcher are
  inaccessible. Migration application, schema/database inspection, and backend
  API behavior remain pending. Two-browser behavior awaits user-side
  verification.
- Manual verification: apply `python -m alembic upgrade head` in `backend`,
  start FastAPI and Next.js, then sign in as User A and User B in separate
  browser profiles. Have A create/open a direct conversation and send its first
  message. Confirm B sees the request panel and cannot reply; accept as B,
  confirm the panel disappears and composer becomes available, then send B's
  reply. Refresh and confirm the accepted state and chronological acceptance
  event persist. Repeat with a new conversation and choose Block; confirm sends
  from both sides are rejected, history remains, and blocked state persists
  after refresh. Also test first messages to a recipient who already saved the
  sender, reconnect after offline/backend restart, and verify Report opens its
  placeholder without claiming success.
- **Next proposed task:** Verify Phases 5 and 6 in the user's local runtime
  before proceeding to Phase 7.

**Phase 2B.3 — OTP verification page: implemented; destination screens pending.**

- Added `frontend/src/app/verify/page.tsx`, `verify-form.tsx`, and
  `verify.css`; updated `frontend/src/app/login/phone-form.tsx` to navigate
  to `/verify` after a challenge request. Verification and resend use the
  existing proxy, temporary challenge deadlines survive refresh, and successful
  verification clears the challenge. OTPs and credentials are not stored.
  CSRF can be fetched again from the existing authenticated endpoint.
- Lint, TypeScript, and production build passed. Live browser checks verified
  missing-challenge redirect, OTP request, countdown, incomplete and incorrect
  code errors, successful resend with cleared input, and correct mock OTP.
  After success, protected profile and CSRF endpoints returned HTTP 200,
  JavaScript could not read the authentication cookie, and challenge storage
  was cleared. Incomplete profile navigation reached `/setup-profile`, which
  currently returns 404 because that page is not implemented.
- Not yet manually verified: paste, expired challenge, duplicate submission,
  retry-after response, and completed-profile navigation to `/chats`. The
  backend intentionally returns a generic error for incorrect, expired, and
  consumed challenges, so the UI cannot distinguish those server responses.
- Next proposed phase: profile setup and completed-profile chat routing when
  instructed. Both destination pages remain unimplemented.

**Phase 2B.2 — Phone-number authentication: implemented.**

- Country selector refinement: replaced the separate search field and select
  with an accessible searchable dropdown backed by `libphonenumber-js`
  (245 supported countries/territories) and locally bundled `flag-icons` SVGs.
  India remains the default; shared codes retain distinct country identifiers.
  Changed `frontend/src/app/login/countries.ts`, `country-selector.tsx`,
  `phone-form.tsx`, `page.tsx`, `login.css`, `frontend/package.json`,
  `frontend/package-lock.json`, and this record.
- Actual checks: lint, TypeScript, and production build passed. Browser checks
  verified country-name and +1 code searches, Canada keyboard selection,
  shared-code results, Escape and outside-click closing, rendered flag assets,
  and a successful live OTP request. Individual flags and all keyboard paths
  were not manually tested. npm install reported existing ESLint peer-version
  conflicts but completed; npm reported zero vulnerabilities.
- The next proposed phase remains OTP verification when instructed; `/verify`
  is not implemented.
- Added `frontend/src/app/login/page.tsx`, `phone-form.tsx`, `countries.ts`,
  and `login.css`. The form defaults to India, supports country search and
  selection, validates the
  backend's international-number format, and posts to the existing OTP proxy.
  It handles loading, validation, rate-limit and connection errors. Successful
  requests store only challenge ID, phone number, expiry and resend times in
  session storage; no JWT or CSRF token is stored. The page stays on a success
  message until the future `/verify` screen is implemented.
- Actual verification: frontend lint, `npx tsc --noEmit`, and production
  build passed. Desktop browser inspection, empty-number validation, US country
  selection, a real OTP request through the local proxy, and challenge handoff
  fields were verified. Rate-limit and connection-error display, mobile visual
  review, and the remaining country entries were not manually verified.
- The accepted landing page was left unchanged. The initial country list was
  curated; it has since been replaced by the metadata-backed selector above.
  The reference used was the
  Signal registration screen documented in the ACCC's 2020 sign-up walkthrough;
  the centered browser layout and separate country search are adaptations.
- Remaining task: Phase 2B.3 — OTP verification screen and navigation, when
  instructed. Profile setup and session restoration remain later work.

**Phase 2B.1 — Signal-inspired marketing landing page: implemented.**

- Targeted visual refinement: updated the header mark, redrew the banner
  watering can and leaf, and reduced and repositioned the hero artwork and
  text. Files changed: `frontend/src/app/page.tsx`, `globals.css`, and this
  progress record. Frontend lint, `npx tsc --noEmit`, and production build
  passed. A 1900×920 browser rendering was compared with the supplied
  reference; the independently drawn artwork, phone screens and tilt, and
  navigation still differ. User visual review remains pending. Next proposed
  phase remains the combined phone login and OTP interface when directed.
- Follow-up: updated the announcement to link to Signal's official donation
  page, attributed the requested messaging description to the official Signal
  app, and reduced landing-page font sizes by 2px. Changed
  `frontend/src/app/page.tsx` and `globals.css`. Frontend lint, TypeScript and
  production build passed; a new manual browser review was not performed.
  The clone's unaffiliated status and unimplemented encryption remain disclosed
  in the About section. Next proposed phase remains the combined phone login
  and OTP interface, when directed by the user.
- Visual correction: replaced the invented branding and decorative hero with a
  blue Signal Clone text mark, reference-inspired navigation and announcement,
  “Speak Freely” hero, and original generated overlapping phone artwork. The
  preview is labeled illustrative; calls, attachments, voice messages and dark
  mode are unavailable. The page discloses the independent project and lack of
  end-to-end encryption. Official Signal logo and screenshot assets were not
  reused. Lower sections were simplified and planned messaging identified.
- Correction files: `frontend/src/app/page.tsx`, `globals.css`, `layout.tsx`,
  `icon.svg`, `frontend/public/illustrations/phone-preview.png`, and this
  progress record. Frontend lint, `npx tsc --noEmit`, and production build
  passed. Desktop browser comparison at 1860×900 and a mobile check at 390×844
  were performed; the mobile page had no horizontal overflow and the image
  loaded. The original artwork, wordmark, navigation choices, and lower-page
  content intentionally differ from the reference. The `/login` route remains
  pending, and visual review by the user is still welcome.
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
  and failed persistence. The user subsequently verified logout and profile
  operations through the live proxy.
- The planned authentication backend phases through logout are implemented;
  automated checks pass, and the user has verified the listed proxy workflows.
- Phase 2A adds the Next.js catch-all API route with a six-endpoint allowlist,
  explicit request headers, separate `Set-Cookie` forwarding, no-store responses,
  timeout handling, and production HTTPS enforcement for the upstream URL.
  Files: `frontend/src/app/api/v1/[...path]/route.ts`,
  `frontend/tests/api-proxy.test.mjs`, `frontend/.env.example`,
  `frontend/.gitignore`, and this progress record. Local backend configuration
  was added to the ignored `frontend/.env.local`.
- Actual checks: 12 Node proxy tests passed; frontend ESLint, TypeScript
  (`npx tsc --noEmit`), and the Next.js production build passed. Node emitted a
  module-type warning while running the tests. The user confirmed live proxy
  verification; production deployment requires an HTTPS upstream.
- The user approved the official Signal website as the marketing landing-page
  reference and approved the browser routes and authentication flow documented
  in `docs/DECISIONS.md`. The landing page is implemented at `/`, with an
  educational-clone disclaimer, original CSS illustrations, and Get Started
  links to the planned `/login` route. Official Signal logos and screenshots
  were not reused due to the brand guidelines.
- Phase 2B.1 changed `frontend/src/app/page.tsx`, `globals.css`, `layout.tsx`,
  `frontend/src/app/icon.svg`, and this progress record. Frontend lint,
  TypeScript, and production build passed. Browser checks at 1440×900 and
  390×844 found no horizontal overflow or broken images; sampled load-time
  layout shift was zero at both sizes. The `/login` destination remains pending.
- Next proposed phase: combined phone login and OTP interface, when directed by
  the user.
- Documentation update only: recorded mandatory placeholders, independently
  implemented code, repeatable SQLite seed data, demo credentials, README and
  ER diagram requirements, final testing, deployment, and deferred optional work
  in `docs/PROJECT_CONTEXT.md` and `docs/DECISIONS.md`. No tests were run for
  this documentation-only update; these requirements remain planned.

## Phase 6A–6D — Receipts, typing, presence, unread state

**Status: implemented; backend runtime and two-browser verification pending.**
No schema change was needed: `message_receipts` already stores delivery/read
timestamps and `users.last_seen_at` stores the last-seen time.

- **6A — Message receipts:** Added CSRF/Origin-protected
  `POST /api/v1/conversations/{conversation_id}/receipts`, accepting
  `{"status":"delivered"|"read","message_ids":[...]}` for up to 100
  unique message IDs. The service revalidates the authenticated session under
  `BEGIN IMMEDIATE`, requires active direct membership and the user's own
  receipt row, rejects sender/outsider/blocked acknowledgments, and rejects
  recipient read acknowledgments until a message request is accepted. Delivery
  and read timestamps are server-generated, idempotent and monotonic; read can
  establish delivery and cannot precede it. Receipt events are broadcast to
  conversation participants only after commit. Message history derives outgoing
  Sent/Delivered/Read status from persisted receipt rows; request senders do not
  see read state before acceptance. Sending/Failed remain client-side optimistic
  states tied to actual submission outcomes.
- **6B — Typing:** Added authenticated WebSocket `typing.start` and
  `typing.stop` events with only a conversation ID; user identity comes from
  the ticket-authenticated socket, and no draft text or typing rows are stored.
  Events require accepted direct-conversation membership, are limited to one
  start per connection per 0.75 seconds, expire after six seconds, refresh
  active TTLs on client heartbeats, and clear on stop, disconnect, acceptance,
  or block. Incoming frames are bounded and malformed/unsupported events close
  with policy codes. Connections with no client heartbeat/event close after
  45 seconds; the frontend sends the existing ping every 15 seconds.
- **6C — Presence:** The connection manager treats a user as online while at
  least one authenticated socket remains active, supporting multiple tabs and
  sessions. `presence.subscribe` returns a snapshot only for an accepted direct
  conversation; updates go only to users sharing accepted direct conversations.
  Final disconnect persists UTC `last_seen_at` and broadcasts offline state.
  The conversation header displays Online or a relative last-seen label, with
  unknown timestamps left undisclosed. Presence is process-local and is not
  retained as online after a backend restart.
- **6D — Unread and ordering:** Conversation summaries count eligible incoming
  messages with no read receipt for the current user, excluding blocked
  conversations and the user's own messages. Pending requests may contribute
  unread counts; their delivery may be acknowledged, but read is neither
  recorded nor exposed before acceptance. Summary queries batch message previews
  and unread counts, and order by latest persisted activity with conversation
  ID as the deterministic tie-breaker. Existing rows and unread filter now use
  these real counts/previews and refresh after message, receipt, request, and
  reconnect events. Read acknowledgments require the selected message to be at
  least 60% visible in the active message list while the browser document is
  visible; history fetch/pagination alone does not mark messages read.
- **Files by checkpoint:** 6A: `backend/app/features/messages/{schemas.py,
  service.py,router.py}`, `backend/app/features/conversations/service.py`,
  `backend/tests/test_messages.py`, `frontend/src/app/api/v1/[...path]/route.ts`,
  `frontend/src/app/chats/{message-realtime-provider.tsx,conversation-route.tsx,
  message-list.tsx,message-bubble.tsx,conversation-types.ts}`, and
  `frontend/tests/api-proxy.test.mjs`. 6B: additions to
  `backend/app/features/messages/realtime.py`, `backend/tests/test_messages.py`,
  and `frontend/src/app/chats/{use-message-socket.ts,message-composer.tsx,
  message-realtime-provider.tsx,conversation-route.tsx,message-list.tsx,chats.css}`.
  6C: `backend/app/features/messages/realtime.py`,
  `backend/tests/test_messages.py`, and
  `frontend/src/app/chats/{use-message-socket.ts,conversation-route.tsx}`.
  6D: `backend/app/features/conversations/service.py`,
  `backend/tests/test_messages.py`, and
  `frontend/src/app/chats/{conversation-sidebar.tsx,conversation-row.tsx,
  chats.css,message-realtime-provider.tsx,conversation-route.tsx}`. These files
  also contain uncommitted Phase 5 work; this list describes only the Phase 6
  additions and does not separate or stage their diffs.
- **Tests authored:** isolated SQLite coverage now exercises delivery/read
  persistence, chronological timestamps, idempotency and concurrent
  acknowledgments; no-CSRF/untrusted-origin rejection; sender/outsider/blocked
  authorization; pending-request delivery privacy; unread count changes;
  accepted direct-only typing, pending-request typing rejection, rate limiting,
  TTL expiry, multi-tab online/offline transitions and persisted last-seen.
  Existing WebSocket, message-request and receipt rollback tests remain in place.
- **Actual checks:** frontend `npm run lint`, `npx tsc --noEmit`,
  `npm run build`, and `node --test tests/*.test.mjs` passed; the Node suite
  passed all 16 tests with its existing module-type warning. Standalone backend
  `ruff.exe check .` and `ruff.exe format --check .` passed (54 files). Backend
  `python -m pytest -q`, `python -m pip check`, and `python -m alembic check`
  were each attempted separately, but neither the WindowsApps Python alias nor
  `backend/.venv/Scripts/python.exe` could launch. Backend tests, dependency
  validation, migration comparison, API behavior, and SQLite state are therefore
  **not runtime verified**. No new migration was created. Browser/two-account
  tests are pending.
- **Manual verification:** apply existing migrations with
  `python -m alembic upgrade head`; start FastAPI and Next.js, then use two
  independently authenticated browser profiles. Verify B offline while A
  sends (Sent); reconnect B and confirm Delivered; view the accepted chat and
  confirm Read survives refresh. Type/stop/send and disconnect to verify the
  typing indicator clears. Keep two B tabs open, close one and confirm B stays
  online, then close the last and confirm offline/last-seen. Send three
  messages while A views another chat; check unread count, preview, latest
  ordering, unread filter, then view the messages and confirm the count clears.
  Repeat with a pending request: delivery can update, read remains hidden until
  acceptance, and blocked conversations reject receipt/typing actions.
- **Next proposed task:** Complete backend runtime/migration verification and
  three-account browser acceptance for Phase 7 before starting Phase 8.

## Phase 7 — Real-time group messaging and administration

**Implementation status:** Phase 7A–7E code and focused tests are present.
Frontend checks and proxy tests passed. Backend runtime, migration application,
SQLite persistence, and multi-browser behavior remain pending because the
available Python launchers could not run in this workspace. Do not treat the
unrun backend checks as verified.

### 7A — Group creation and retrieval APIs

- Added `POST /api/v1/conversations/groups` with a trimmed 1–100 character
  name, deduplicated registered member IDs, optional allowlisted avatar, a
  100-active-member limit, and transactional group/member creation. The
  authenticated creator is the admin; initial participants are members.
- Existing list/detail APIs now include groups, creator ID, current role,
  active member count, group avatar, participants, preview, unread count, and
  activity time. Added authenticated `GET /api/v1/conversations/{id}/members`.
  Non-members receive 404 for group data.
- User-approved additive migration `0004_group_avatar` adds nullable
  `conversations.avatar_url`; it was not applied to the development database.

### 7B — Membership and administrator rules

- Added `POST /{id}/members`, `DELETE /{id}/members/{user_id}`,
  `POST /{id}/leave`, and `PATCH /{id}` under `/api/v1/conversations`.
  Adds/removals and info edits require admin; member leave is available to any
  active member. Only saved contacts may be added. Duplicate active membership
  is rejected; rejoining resets `joined_at` and role to member.
- Sole-admin removal/departure is rejected while other members remain. Groups
  may become empty while preserving conversation and membership history.
  Operations use the existing `BEGIN IMMEDIATE` session revalidation pattern.
- New/re-added members can view messages created at/after their current
  membership `joined_at`. No older receipts or unread records are created.
  Group additions do not create contacts or alter direct message requests.

### 7C — Group messaging and real-time events

- Existing message persistence, idempotency, pagination, receipt, preview,
  unread, and WebSocket infrastructure now accept active group membership.
  Send creates receipt rows for active recipients other than the sender;
  aggregate status stays Sent until every recipient in that message's original
  receipt snapshot has delivered/read. Offline recipients remain unacknowledged.
- History, latest preview, and unread summaries filter by the current
  membership's join time. Message events are broadcast after commit to members
  who are still active and eligible for that message; reconnect uses the same
  REST history synchronization.
- Group typing uses existing authenticated `typing.start`/`typing.stop`
  events and TTL handling. Membership updates/leave clear typing and broadcast
  `conversation.updated` to affected clients; removed members cannot fetch,
  send, acknowledge receipts, or continue typing.

### 7D — Group creation UI

- Enabled New group in the existing New message panel. It selects actual saved
  contacts, supports multi-selection and chip removal, shows a group-name and
  existing-avatar step, submits through the CSRF-protected same-origin proxy,
  prevents duplicate submission, and navigates to the persisted group.
- Added only the exact proxy allowlist paths/methods for group creation,
  member listing/add/remove, leave, and info update. Existing proxy destination,
  header forwarding, and path validation remain in place.

### 7E — Group information and management UI

- Group header shows the stored avatar/name and active member count. The
  information panel lists active members, role labels, and admin/member
  controls. Admins can search saved contacts to add, remove after confirmation,
  and edit name/avatar; any active member can leave after confirmation.
- Existing message bubbles/composer handle group sender identity, typing,
  pagination, receipts, and independent scroll. Leaving/removal updates the
  sidebar and exits a removed user's active group when its access refresh
  returns 404. A local default group icon is used only when no avatar is set.

### Phase 7 files

- Backend: `backend/app/features/conversations/{models.py,schemas.py,service.py,router.py}`;
  `backend/app/features/messages/{service.py,router.py,realtime.py}`;
  `backend/alembic/versions/0004_group_avatar.py`;
  `backend/tests/{test_conversations.py,test_messages.py}`.
- Frontend: `frontend/src/app/api/v1/[...path]/route.ts`;
  `frontend/src/app/chats/{conversation-sidebar.tsx,conversation-route.tsx,conversation-types.ts,conversation-dialogs.tsx,conversation-header.tsx,chats.css}`;
  `frontend/public/avatars/group-default.svg`;
  `frontend/tests/api-proxy.test.mjs`.
- Documentation: `docs/PROJECT_CONTEXT.md`, `docs/DECISIONS.md`, and this file.
  Several application/test files also contain pre-existing uncommitted Phase 5
  and Phase 6 work; no Git staging or history operations were performed.

### Verification actually run

- Backend standalone Ruff executable: `ruff check .` passed; `ruff format --check .`
  passed with 55 files formatted.
- Backend `python -m pytest -q`, `python -m pip check`, and
  `python -m alembic check` were attempted individually but could not start:
  the WindowsApps Python alias and `backend/.venv/Scripts/python.exe` report
  “The file cannot be accessed by the system.” Backend tests, dependency check,
  Alembic comparison, migration application, and persisted DB state are pending.
- Frontend `npm run lint`, `npx tsc --noEmit`, and `npm run build` passed.
  `node --test tests/*.test.mjs` passed all 17 proxy tests; Node emitted its
  existing module-type warning.
- No backend browser session or three-account/multi-browser acceptance was
  possible in this environment. Do not claim live group API, WebSocket, database,
  receipt, or membership behavior verified until the user runs it.

### Manual acceptance still required

After running `python -m alembic upgrade head` and starting FastAPI and Next.js,
use three independent browser sessions for users A, B, and C. Create a group
with A as admin; verify B/C see it immediately and after refresh; exchange
messages and typing; check receipt snapshots, unread counts and previews; add C
after sending a prior message and confirm C cannot retrieve it; remove C and
confirm C cannot fetch, send, acknowledge, or type; edit the group name/avatar;
have B leave; confirm A cannot leave while the sole admin and other members
remain, then remove others and confirm an empty retained group is inaccessible
to former members. Repeat key direct-chat, request, block, receipt, presence,
unread, and reconnect scenarios to check regressions.

## Backend stabilization and migration recovery (Post-Phase 7)

**Status: backend automated tests (106 passed) and Alembic migrations verified; manual multi-browser verification awaiting user execution.**

### Fixes applied

1. **SQLite migration compatibility and partial-migration recovery:**
   - Updated `backend/alembic/versions/0002_message_request_state.py` to inspect `conversations` columns and foreign keys and run idempotent `op.batch_alter_table("conversations", recreate="always")` on SQLite, supporting both clean `0001_core_schema` databases and partially migrated databases (`message_request_status` and `message_requester_id` present without `fk_conversations_message_requester_id_users`), plus updated `downgrade()` for SQLite batch compatibility.
   - Updated `backend/alembic/env.py` to disable `PRAGMA foreign_keys` outside any SQLite transaction via `isolation_level="AUTOCOMMIT"` during migration runs, restore `PRAGMA foreign_keys = ON` in `finally:`, run `PRAGMA foreign_key_check` after successful migrations, and support `sqlalchemy.url` / `config.attributes["connection"]` overrides for isolated migration tests.
   - Added `backend/tests/test_migrations.py` covering base-to-head, clean `0001`-to-head, populated `0001`-to-head backfill/preservation, partial-`0002` recovery, downgrade/re-upgrade, `alembic check`, `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, and FK enforcement on normal engine connections.
2. **Conversation and message rollback safety (`MissingGreenlet` / unawaited `Connection.cursor` / `no-store` headers):**
   - Updated `backend/app/features/conversations/service.py` (`_begin_write`, `create_or_get_direct_conversation`, `create_group_conversation`) and `backend/app/features/messages/service.py` (`_begin_write`, `submit_message`) to capture scalar IDs (`user_id`, `session_id`) before `commit()`/`rollback()`, avoiding expired ORM attribute access after `await session.rollback()`.
   - Updated `backend/app/main.py` (`_is_no_store_path` and `add_otp_cache_control`) so unexpected unhandled exceptions on any no-store API path also return JSON `500` with `Cache-Control: no-store`.
3. **Message preview and unread test alignment:**
   - Updated `backend/tests/test_messages.py` (`test_message_persistence_idempotency_receipts_and_preview`) to verify activity ordering `[other_id, conversation_id]`, `unread_count == 0` for the sender (`PHONE_A`), and `unread_count == 1` with `latest_message == "Hello there!"` for the recipient (`PHONE_B`).
4. **WebSocket and `TestClient` shutdown lifecycle:**
   - Updated `backend/app/features/messages/realtime.py` (`ActiveConnection.bind_current_loop`, `threading.RLock`, cross-loop `_send` / `_close_websocket` dispatch, `CancelledError` propagation and cleanup in `_expire_typing`, `anyio.move_on_after` timeout/shielding in `serve_authenticated_connection`, and loop-scoped `ConnectionManager.shutdown()`), `backend/app/features/auth/websocket_tickets.py` (`threading.Lock`), `backend/app/main.py` (`lifespan` calling `await connection_manager.shutdown()`), and `backend/tests/test_messages.py` (`with TestClient(...) as client_b:` in `test_receipt_updates_broadcast_only_after_persistence`).
5. **Alembic `path_separator` configuration:**
   - Added `path_separator = os` under `[alembic]` in `backend/alembic.ini` after the user-verified pytest run to address the Alembic deprecation warning.

### Verification results

- **User-verified backend runtime results:**
  - `python -m alembic upgrade head` on development DB: passed; current revision `0004_group_avatar (head)`.
  - `python -m alembic check`: `No new upgrade operations detected.`
  - Full backend pytest suite: **106 passed, 0 failed** in `13.40s` (including all 21 tests in `backend/tests/test_messages.py`, all 5 tests in `backend/tests/test_conversations.py`, and all 5 migration regression tests in `backend/tests/test_migrations.py`).
  - Only warnings reported in that pytest run were 16 identical Alembic `path_separator` deprecation warnings (addressed afterward in `backend/alembic.ini`; re-running pytest to confirm 0 warnings is optional/pending).
- **Agent-verified static checks (prior to `alembic.ini` update):**
  - `ruff.exe check .`: passed.
  - `ruff.exe format --check .`: 56 Python files formatted.
- **Pending / awaiting verification:**
  - `python -m pip check` (not reported in latest run; pending).
  - Manual live browser and multi-account acceptance testing for Phases 4–7 (awaiting user verification).
  - Uncommitted Phase 5, Phase 6, Phase 7, and stabilization changes remain unstaged in the working tree; no Git staging/commits performed.
- **Next proposed phase:** Phase 8 — UI completion, `/settings`, and mandatory Coming Soon placeholders (completed below).

## Phase 8 — Settings, Account Management, Placeholders, and Essential UI Corrections

**Status: Phase 8A–8F implemented; frontend checks (`npm run lint`, `npx tsc --noEmit`, `npm run build`, 17 proxy tests) passed; manual browser acceptance testing pending; no backend or database schema changes made.**

### Checkpoint status

- **Phase 8A — Settings interface (implemented; frontend build/lint verified; manual browser verification pending):**
  - Connected Settings rail navigation (`Settings` button, `Linked devices` rail button, rail hamburger menu, account popover shortcuts, and sidebar `More chat options` menu) to `SettingsModal` in `frontend/src/app/chats/chat-frame.tsx` (preserving active conversations on `/chats/[id]`), plus added protected route `frontend/src/app/settings/page.tsx` with `sessionStorage` return path tracking (`signal:last-chat-path`) so `/settings` returns to the last active conversation.
  - Built Signal Desktop–inspired light-mode `SettingsPanel` (`frontend/src/app/chats/settings-panel.tsx`) with `Profile`, `Account`, `Privacy`, `Notifications`, `Appearance`, `Linked Devices`, and `About` categories, selected-tab highlight, Escape/outside-click handling, independent scroll region (`.settings-detail-scroll`), and responsive mobile detail/back navigation.
- **Phase 8B — Profile and account management (implemented; frontend build/lint verified; manual browser verification pending):**
  - Connected `ProfileSection` to authenticated `useAuth()` user state (`display_name`, `phone_number`, `avatar_url`) and existing `PATCH /api/v1/users/me` with `getCsrfToken()`, trimmed `1–100` character validation, avatar selector (`/avatars/avatar-01.svg` through `/avatars/avatar-08.svg`), duplicate-submit guard (`pending` ref + `saving` state), cancel reset, shared session refresh (`refreshSession()`), and `signal:profile-updated` / `signal:conversations-refresh` synchronization events.
  - Connected `AccountSection` and the rail account popover to confirmed session revocation via `ConfirmationDialog` + `logout()`, displaying the registered phone number alongside clearly marked unsupported placeholders (`Change phone number`, `Delete account`).
- **Phase 8C — Privacy, notifications, and appearance (implemented; frontend build/lint verified; manual browser verification pending):**
  - Implemented `PrivacySection` querying authoritative `GET /api/v1/conversations` to list conversations blocked by the user (`message_request_blocked_by_me === true`) without fake unblocking, plus presentation-only rows for Read receipts and Typing indicators clearly labeled as preview-only without claiming live runtime changes.
  - Implemented `NotificationsSection` (presentation-only toggles without calling `Notification.requestPermission()`) and `AppearanceSection` (active light mode, plus `Coming Soon` theme/wallpaper rows without functional dark mode).
- **Phase 8D — Required placeholder features (implemented; frontend build/lint verified; manual browser verification pending):**
  - Created `PlaceholderFeatureDialog` in `frontend/src/app/chats/placeholder-panels.tsx` for `Calls` and `Stories` navigation rail actions without fake call history, fake story records, WebRTC, or media device access; preserved existing direct/group header call icons and `ComingSoonDialog`.
  - Connected `LinkedDevicesSection` in `SettingsPanel` and the rail `Linked devices` button to a clean unavailable/placeholder state without fake device lists or nonfunctional QR codes.
- **Phase 8E — Mock encryption and identity presentation (implemented; frontend build/lint verified; manual browser verification pending):**
  - Preserved `message-request-profile` card and `Name not verified` badge in `frontend/src/app/chats/conversation-route.tsx`.
  - Added accurate simulated encryption / safety-number disclosures (explicitly noting end-to-end encryption is not implemented and no cryptographic keys/safety numbers are fabricated) in `PrivacySection`, `AboutSection`, and direct `ConversationInfoPanel` (`frontend/src/app/chats/conversation-dialogs.tsx`).
- **Phase 8F — Essential UI and functionality corrections (implemented; frontend build/lint verified; manual browser verification pending):**
  - Enabled previously dead/disabled controls: rail hamburger menu (`Open menu` popover), account popover (`Edit profile`, `Account settings`, confirmed `Sign out`), `Calls` / `Linked devices` / `Stories` / `Settings` rail buttons, and sidebar `More chat options` (`•••`) menu (`New message`, `Unread chats`, `Refresh chats`, `Settings`).
  - Added `/settings` to incomplete-profile route protection in `frontend/src/auth/auth-provider.tsx`.
  - Synced active conversation participant display on `signal:profile-updated` in `frontend/src/app/chats/conversation-route.tsx`.
  - Fixed `.compose-group-button` cursor/color in `frontend/src/app/chats/chats.css` (active `#315dde` + `pointer` vs disabled state) and added responsive layout/scroll styles for Settings and placeholder dialogs.

### Files created and modified (Phase 8)

- **Created:**
  - `frontend/src/app/chats/settings-panel.tsx`
  - `frontend/src/app/chats/placeholder-panels.tsx`
  - `frontend/src/app/settings/page.tsx`
- **Modified:**
  - `frontend/src/auth/auth-provider.tsx`
  - `frontend/src/app/chats/chat-frame.tsx`
  - `frontend/src/app/chats/conversation-dialogs.tsx`
  - `frontend/src/app/chats/conversation-sidebar.tsx`
  - `frontend/src/app/chats/conversation-route.tsx`
  - `frontend/src/app/chats/chats.css`
- **Backend / Schema:** None modified (`alembic` schema and `backend/` untouched; existing 106-test backend baseline unchanged).

### Verification results (Phase 8)

- **Agent-verified frontend checks (after final edit):**
  - `npm run lint` (`eslint`): passed (0 errors, 0 warnings).
  - `npx tsc --noEmit`: passed (exit code 0).
  - `npm run build` (`next build`, Next.js 16.5.1 Turbopack): passed; generated static/dynamic/partial-prerender routes including `/settings`, `/chats`, and `/chats/[id]` (`10/10` pages).
  - `node --test tests/*.test.mjs`: passed (**17 passed, 0 failed**).
- **Pending / user-side verification:**
  - Full backend verification suite (unchanged baseline: 106 passed prior to Phase 8).
  - Live browser & multi-account acceptance testing for Phase 8A–8F plus direct/group messaging regressions.
- **Next proposed phase:** Phase 9 — Repeatable SQLite database seeding, final end-to-end verification, README/architecture documentation, and deployment.

## Phase 9A + Phase 9C — Database Seeding and Project Documentation

**Status: Phase 9A and Phase 9C implemented; backend Ruff lint/format passed (58 files); seed pytest suite (`backend/tests/test_seed.py`), manual seeding (`python -m app.seed`), and multi-browser verification awaiting user terminal execution.**

### Checkpoint status

- **Phase 9A — Repeatable database seeding (implemented; Ruff lint/format verified; pytest run awaiting user execution):**
  - Created `backend/app/seed.py` runnable via `python -m app.seed` against the configured async SQLite database (`AsyncSessionLocal` / `get_settings()`).
  - Verifies Alembic schema migration to `0004_group_avatar` before seeding (`SeedMigrationError`).
  - Seeds 8 completed demo accounts (`+12025550101`–`+12025550108`, avatars `/avatars/avatar-01.svg`–`/avatars/avatar-08.svg`, no pre-created sessions or OTP challenges — compatible with mock OTP `123456`), 24 directional contacts (mutual, one-way, and unsaved pairs), 9 direct conversations (6 accepted, 2 pending incoming requests for primary accounts Aarav & Riya, 1 blocked thread between Kabir & Meera), 3 group conversations (`College Friends`, `Project Team` with Kabir joining mid-history after setup messages, `Weekend Plans`), 104 deterministic UUIDv5 messages, and eligible `MessageReceipt` rows (`sent`, `delivered`, `read`, with pending/blocked requests never marked read).
  - Enforces full idempotency (`inserted`/`reused` counts, zero duplicates on repeat runs), preserves existing timestamps and unrelated records, and rolls back safely on profile/conversation conflicts (`SeedConflictError`).
  - Created `backend/tests/test_seed.py` (5 isolated temporary-DB tests covering migration gate, full seed + idempotency + `PRAGMA integrity_check`/`foreign_key_check`, unrelated-data preservation, conflict rollback safety, and OTP login + conversation/unread/group-history API checks).
- **Phase 9C — Project documentation & safe env example (implemented):**
  - Replaced root `README.md` with complete 15-section technical documentation: project overview, implemented vs placeholder features, exact dependency versions from manifests, Mermaid architecture and ER diagrams matching models/migrations, project directory tree, Windows CMD & macOS/Linux setup commands, environment variable reference, demo account table & evaluator walkthrough, REST API reference, WebSocket frame/event protocol, security controls, testing commands/status, limitations, and deployment requirements (no live URL fabricated prior to Phase 9D).
  - Updated `backend/.env.example` with explicit non-production 32+ byte placeholder values for `JWT_SECRET_KEY` and `CSRF_SECRET_KEY` so fresh clones copying `.env.example` to `.env` boot without `503` key-length failures.

### Files created and modified (Phase 9A + 9C)

- **Phase 9A (Database Seeding):**
  - Created `backend/app/seed.py`
  - Created `backend/tests/test_seed.py`
- **Phase 9C (Documentation & Fresh-Setup Config Example):**
  - Modified `README.md`
  - Modified `backend/.env.example`
  - Modified `docs/PROGRESS.md`

### Verification results (Phase 9A + 9C)

- **Agent-verified backend checks:**
  - `.venv\Scripts\ruff.exe check .`: passed (0 errors across `backend/` including `app/seed.py` and `tests/test_seed.py`).
  - `.venv\Scripts\ruff.exe format --check .`: passed (58 Python files formatted).
- **Blocked in sandbox / awaiting user terminal execution:**
  - `.venv\Scripts\python.exe -m pytest -vv tests/test_seed.py -o faulthandler_timeout=20`: sandbox denied launching `.venv\Scripts\python.exe` (`The file cannot be accessed by the system.`); pending user verification in local CMD.
  - Development database seeding (`python -m app.seed` against `backend/signal.db`): intentionally not executed automatically; pending user execution.
  - Live multi-browser acceptance testing and Phase 9D deployment: pending.
- **Unchanged previously verified baseline:**
  - Backend pytest suite prior to Phase 9: 106 passed; Alembic schema consistency check (`0004_group_avatar`) passed; Phase 8 frontend lint, TypeScript, production build, and 17 proxy tests passed.
- **Next proposed phase:** User executes `tests/test_seed.py`, full backend suite, and `python -m app.seed`, followed by Phase 9B manual verification and Phase 9D deployment.

## Phase 9B — Final Functional Corrections Before Deployment

**Status: Implemented (all 5 corrections); frontend `npm run lint`, `npx tsc --noEmit`, `npm run build`, 17 proxy tests, and backend Ruff checks passed; backend pytest suite (`tests/test_messages.py`, `tests/test_seed.py`) and live browser acceptance testing awaiting user execution.**

### Corrections implemented

1. **Real-time typing indicators:**
   - Root causes: `MessageList` auto-scroll effect did not include `typingUsers`, leaving the `.typing-indicator` mounted below the scroll fold on scrollable threads; `ConversationRoute` tore down `window` event listeners whenever `currentLoad?.data` changed and relied strictly on `currentLoad?.data?.participants`; `useMessageSocket` reconnected on `user` object identity updates and did not gate outbound frames on `authenticated === true`; `MessageComposer` could drop quick restarts within the backend `0.75s` rate window and did not clear/stop smoothly on cached conversation changes.
   - Fixes: updated `frontend/src/app/chats/message-list.tsx` to reset scroll position per conversation and scroll `bottomRef` into view when typing indicators appear near bottom; updated `frontend/src/app/chats/conversation-route.tsx` to use stable refs for `window` listeners, resolve participant names from active metadata or sidebar list, clear a sender's typing state immediately on `message.created`, and key `MessageComposer` by `currentConversation.id`; updated `frontend/src/app/chats/message-composer.tsx` with `800ms` restart scheduling and `2500ms` idle/heartbeat intervals; updated `frontend/src/app/chats/use-message-socket.ts` to depend on `user?.id` and require `authenticated === true` before sending; added typing dot bounce animation in `frontend/src/app/chats/chats.css`.
2. **Composer viewport overflow:**
   - Root cause: `.signal-desktop` omitted `grid-template-rows: minmax(0, 1fr)` and `.conversation-sidebar` / `.signal-rail` omitted `min-height: 0`, so long conversation lists stretched the CSS Grid row past `100dvh` while `.signal-desktop { overflow: hidden; }` clipped `.message-composer` at the bottom.
   - Fix: updated `frontend/src/app/chats/chats.css` to enforce `grid-template-rows: minmax(0, 1fr)`, `min-height: 0` on `.signal-desktop`, `.signal-rail`, `.conversation-sidebar`, and `.chat-workspace`, internal rail/list/message scrolling, and non-shrinking composer/header containers.
3. **Settings modal width & layout:**
   - Root causes: `chats.css` targeted `.dialog-panel.settings-dialog` (and `.dialog-panel.placeholder-dialog`) while `DialogFrame` renders class `.conversation-dialog`, causing the Settings modal to fall back to `440px` generic dialog width; `.settings-card-header` and `.settings-muted` lacked CSS rules, causing `Blocked conversations` and `Encryption & safety numbers` titles to concatenate with descriptions; `.settings-row span` used `word-break: break-word` without `white-space: nowrap` on pills.
   - Fix: updated `frontend/src/app/chats/chats.css` to target `.conversation-dialog.settings-dialog` (`min(900px, calc(100vw - 32px))`), added `.settings-card-header` and `.settings-muted` styling, fixed `.settings-row` flex/wrapping behavior, and updated `.conversation-dialog.placeholder-dialog`.
4. **Functional unblock workflow (no database migration required):**
   - Design & schema check: existing `conversations` columns (`message_request_status`, `message_requester_id`, `message_request_blocked_by_id`, `message_request_accepted_at`) already track blocker ownership and acceptance timestamps; combined with saved `contacts` and prior blocker reply history (`_restored_unblock_status`), accepted vs unaccepted pre-block state is restored reliably without adding columns or requiring a migration.
   - Backend: added `unblock_conversation` in `backend/app/features/conversations/service.py` and `POST /api/v1/conversations/{conversation_id}/unblock` in `backend/app/features/conversations/router.py` enforcing active direct membership, blocker-only authorization (`403` for blocked peer), CSRF + exact Origin validation, atomic commit, idempotent repeat behavior, and post-commit `conversation.updated` WebSocket broadcast.
   - Proxy & Frontend UI: allowlisted `conversations/{id}/unblock` (`POST`) in `frontend/src/app/api/v1/[...path]/route.ts`, updated `frontend/tests/api-proxy.test.mjs`, and added confirmation-gated functional **Unblock** controls in `frontend/src/app/chats/settings-panel.tsx` (Settings -> Privacy), `frontend/src/app/chats/conversation-route.tsx` (blocked conversation banner), and `frontend/src/app/chats/conversation-dialogs.tsx` (`ConversationInfoPanel`).
   - Backend regression tests: added `test_unblock_pending_request_restores_pending_and_enforces_authorization` and `test_unblock_accepted_conversation_restores_messaging_and_keeps_groups_unaffected` in `backend/tests/test_messages.py`.
5. **Persistent chat shell & smooth conversation switching:**
   - Root cause: `ChatFrame` and `ConversationSidebar` rendered inside `chats/page.tsx` and `chats/[id]/page.tsx`, unmounting and resetting `loadConversations()` to `Loading chats…` on every route transition; `ConversationRoute` held non-shared message state and fetched metadata before messages sequentially.
   - Fixes: created `frontend/src/app/chats/chat-store-provider.tsx` (user-scoped bounded LRU cache for up to 25 conversations × 200 messages, silent background sidebar refreshes, WebSocket updates for cached inactive chats, hover/focus prefetching, full eviction on logout/account switch) and `frontend/src/app/chats/chats-shell.tsx` (`<Suspense>`-safe persistent shell mounted in `frontend/src/app/chats/layout.tsx`); updated `frontend/src/app/chats/page.tsx`, `frontend/src/app/chats/[id]/page.tsx`, `frontend/src/app/settings/page.tsx`, `frontend/src/app/chats/conversation-sidebar.tsx`, `frontend/src/app/chats/conversation-row.tsx`, and `frontend/src/app/chats/conversation-route.tsx`.

### Verification results (Phase 9B)

- **Agent-verified frontend checks (after final edit):**
  - `npm run lint`: passed (0 errors, 0 warnings).
  - `npx tsc --noEmit`: passed (exit code 0).
  - `npm run build` (`next build`, Next.js 16.5.1 Turbopack): passed (`10/10` pages including `/chats`, `/chats/[id]`, `/settings`).
  - `node --test tests/*.test.mjs`: passed (**17 passed, 0 failed**).
- **Agent-verified backend static checks:**
  - `.venv\Scripts\ruff.exe check .`: passed (0 errors).
  - `.venv\Scripts\ruff.exe format --check .`: passed (58 Python files formatted).
- **User-verified backend runtime results:**
  - Full backend pytest suite: **117 passed, 0 failed** in `34.75s` (1 Pydantic `UnsupportedFieldAttributeWarning` regarding `X-CSRF-Token` alias metadata).
  - Includes all **23** messaging/WebSocket tests (including both unblock regression tests), all **7** database seed tests, **2** deployment configuration tests, and all **5** migration regression tests.
- **Pending / user-side execution:**
  - Manual multi-browser acceptance testing across all 5 Phase 9B fixes (and Phases 4–9).
  - Live Railway + Vercel deployment rollout.
- **Profile popover rail clipping fix (Post-Phase 9B follow-up):** Removed `overflow-y: auto` from `.signal-rail` in `frontend/src/app/chats/chats.css` (restoring `overflow: visible` with `z-index: 20` and compact short-height spacing) so `.account-popover` and `.rail-popover` render cleanly above `.conversation-sidebar` without clipping or horizontal rail scrollbars.
- **Next proposed phase:** Live multi-browser verification and **Phase 9D** cloud rollout on Railway and Vercel.

## Phase 9D — Production Deployment Preparation

**Status: Deployment configuration and documentation complete; full backend pytest suite (117 passed, 0 failed), backend Ruff checks (60 files), and frontend lint/tsc/build/proxy checks passed; live Railway/Vercel cloud rollout and manual multi-browser verification awaiting user execution.**

### Deployment artifacts created and verified

1. **Backend Railway configuration (`backend/`):**
   - Created `backend/.python-version` (`3.13`).
   - Created `backend/app/start.py` to validate `PORT`, run `python -m alembic upgrade head` after the persistent `/data` volume is mounted, and `os.execvp` single-worker Uvicorn (`--host 0.0.0.0 --port <PORT> --workers 1`, no `--reload`).
   - Created `/backend/railway.toml` configuring `startCommand = "python -m app.start"`, `healthcheckPath = "/health"`, `healthcheckTimeout = 60`, and restart policy (`ON_FAILURE`, max 5 retries).
   - Verified compatibility of `sqlite+aiosqlite:////data/signal.db` with `backend/app/database/connection.py` (`Path("/data/signal.db")`, WAL mode, `busy_timeout = 5000`, `PRAGMA foreign_keys = ON`) and `backend/alembic/env.py`.
   - Added `backend/tests/test_deployment_config.py` checking `.python-version`, `/backend/railway.toml`, `start.py` single-worker command & port validation, `/data/signal.db` URL parsing, and `APP_ENV=production` + `AUTH_COOKIE_SECURE` security rules.
2. **Documentation & security boundaries:**
   - Created `docs/DEPLOYMENT.md` with cryptographically secure secret-generation commands, complete Railway & Vercel environment-variable tables, step-by-step setup instructions referencing `/backend/railway.toml`, circular domain-origin resolution order, one-time initial remote seeding inside the deployed container via `railway ssh` + `python -m app.seed` (noting `railway run` executes locally), and post-deployment verification checklist.
   - Updated Section 15 of `README.md` to reference `docs/DEPLOYMENT.md`, `/backend/railway.toml`, `railway ssh` + `python -m app.seed`, and `python -m app.start` without inventing deployed URLs.
   - Confirmed `frontend/` deploys natively as a standalone Next.js 16 project on Vercel (`Root Directory: frontend`) with no extra `vercel.json` required.

### Verification results (Phase 9D)

- **User-verified backend runtime suite:** `117 passed, 0 failed` in `34.75s` (all 7 seed tests, all 23 messaging/WebSocket tests including both unblock tests, both deployment configuration tests, and all 5 migration tests passed; 1 Pydantic `UnsupportedFieldAttributeWarning` on `X-CSRF-Token` alias metadata).
- **Backend static checks:** `.venv\Scripts\ruff.exe check .` passed; `.venv\Scripts\ruff.exe format --check .` passed (`60 files already formatted`).
- **Frontend checks (latest run):** `node --test tests/*.test.mjs` (**17 passed, 0 failed**), `npm run lint`, `npx tsc --noEmit`, and `npm run build` (`10/10` pages) verified.
- **Pending user execution:** Live Railway + Vercel deployment rollout and manual multi-browser verification.

## Final Production Corrections — Sidebar Dropdown Menu & Clear Conversation

**Status: Implemented; backend Ruff checks (61 files) and frontend checks (`node --test tests/*.test.mjs` 17/17, `npm run lint`, `npx tsc --noEmit`, `npm run build` 10/10) passed; updated backend `pytest` (`0005` migration + clear-conversation tests), `alembic check`, and live hosted UI verification awaiting user execution.**

### Root causes & corrections implemented

1. **Sidebar three-dot dropdown menu (`frontend/src/app/chats/chats.css`, `conversation-sidebar.tsx`):**
   - **Root cause:** `.sidebar-actions button` and `.sidebar-actions button:last-child` used descendant selectors that matched `<button role="menuitem">` inside `.sidebar-dropdown`, forcing `34px × 34px` circular icon sizing and letter-spaced `Settings` styling onto menu items.
   - **Fix:** Scoped icon-button styles to `.sidebar-actions > button, .sidebar-more-root > button`, unified `.conversation-dropdown, .sidebar-dropdown` (`display: flex; flex-direction: column; width: 224px; max-width: calc(100vw - 36px); box-sizing: border-box;`) and shared `[role="menuitem"]` rules (`width: 100%; height: auto; min-height: 38px; padding: 9px 12px; font-size: 14px; font-weight: 400; letter-spacing: normal; white-space: nowrap; text-align: left;`), and added `ArrowDown`/`ArrowUp`/`Home`/`End`/`Escape` keyboard focus management while preserving existing outside-click and menu actions.
2. **Persistent per-user Clear conversation (`0005_conversation_clear_watermark`, backend + frontend):**
   - **Schema & Migration:** Added nullable integer column `cleared_through_message_id` to `conversation_members` (`backend/app/features/conversations/models.py`, Alembic `backend/alembic/versions/0005_conversation_clear_watermark.py`, and `EXPECTED_ALEMBIC_HEAD = "0005_conversation_clear_watermark"` in `backend/app/seed.py`). Additive column requires no table rewrite during upgrade and supports SQLite batch `downgrade()`.
   - **Backend queries & endpoint:** Added `POST /api/v1/conversations/{conversation_id}/clear` (`clear_conversation` service + router with `require_csrf_protection`, `Cache-Control: no-store`, atomic transaction setting the member's watermark to the latest conversation message ID, idempotent repeat handling, and targeted `conversation.updated` WebSocket broadcast to `auth.user.id` only). Filtered `get_message_page`, `list_conversations` `latest_message`, and `unread_count` queries by `Message.id > cleared_through_message_id` without deleting shared messages or altering other participants' histories or receipts.
   - **Frontend integration & cache safety:** Allowlisted `POST conversations/{id}/clear` in `frontend/src/app/api/v1/[...path]/route.ts`, wired `ConfirmationDialog` (`Clear conversation?` / `This will clear all existing messages in this conversation for you. Other participants will retain their messages.` / `Cancel` & `Clear conversation`) and duplicate-submit guards in `conversation-menu.tsx` & `conversation-header.tsx` (removing the old placeholder `ComingSoon` fallback), added `markConversationCleared` + watermark pruning (`clearedWatermarkRef`) in `chat-store-provider.tsx`, and added `performClearConversation` + `.conversation-status-banner` feedback in `conversation-route.tsx`. Note: `HEAD` (`023dc0e`) on GitHub still contained the old placeholder and CSS; the hosted Vercel/Railway deployment requires committing and pushing these workspace changes.

### Verification results (Final Production Corrections)

- **Backend runtime & migration run (user-executed prior to test-helper fix):** `120` tests collected, **119 passed, 1 failed** in `14.88s`; all migration tests and group conversation clear tests passed; Alembic upgraded from `0004_group_avatar` to `0005_conversation_clear_watermark`. The single failure at `tests/test_messages.py:1677` (`test_clear_direct_conversation_persists_per_user_and_keeps_new_messages`) occurred because authenticating User 2's WebSocket (`ws_b`) queued a legitimate `presence.updated` (`user_id: 2, online: true, last_seen_at: null`) event onto `ws_a` before `conversation.updated`. Fixed in `backend/tests/test_messages.py` via bounded `receive_expected_event` allowing only authorized peer `presence.updated` frames ahead of expected `conversation.updated` and `message.created` assertions.
- **Backend static & isolated DB checks:** `.venv\Scripts\ruff.exe check .` passed (`All checks passed!`); `.venv\Scripts\ruff.exe format --check .` passed (`61 files already formatted`); `alembic upgrade head` (`0001 -> 0005_conversation_clear_watermark`) and `python -m app.seed` passed against an isolated temporary scratch SQLite database without touching local `signal.db`.
- **Frontend checks (latest run):** `node --test tests/*.test.mjs` (**17 passed, 0 failed**), `npm run lint` passed, `npx tsc --noEmit` passed, and `npm run build` passed (`10/10` pages).
- **Awaiting user execution:** Re-run `tests/test_messages.py::test_clear_direct_conversation_persists_per_user_and_keeps_new_messages` and full `pytest` suite, commit and push changes to GitHub so Vercel/Railway redeploy, and complete live visual/functional verification in a browser (agent Chrome DevTools connection was unavailable because Chrome remote debugging `DevToolsActivePort` was not active).

## Phase 10 — Final Feature Enhancements (10A–10E)

**Status: Implemented (10A–10E); frontend unit tests (21/21), ESLint (0 warnings), TypeScript (`tsc --noEmit`), Next.js production build (10/10 pages), backend Ruff lint/format (66 files), isolated Alembic roundtrip (`0001 -> 0007_message_attachments -> check -> seed -> downgrade -> upgrade -> check`), and targeted backend pytest suites (12/12 across `test_migrations.py`, `test_account_deletion.py`, `test_attachments.py`) passed; full backend `pytest` suite and live Vercel/Railway browser verification awaiting user execution.**

### Checkpoints implemented

1. **Phase 10A — Signal favicon & browser tab title:**
   - Updated `frontend/src/app/layout.tsx` (`title: "Signal"`) and replaced the `SC` tile in `frontend/src/app/icon.svg` with a Signal ultramarine (`#3A76F0`) rounded badge + white Signal dashed-halo chat bubble while keeping non-affiliation disclosures intact in About and `README.md`.
2. **Phase 10B — Functional emoji picker:**
   - Added zero-dependency searchable categorized emoji catalog & cursor-preserving insertion helper (`frontend/src/app/chats/emoji-data.ts`) and popover component (`frontend/src/app/chats/emoji-picker.tsx`), wired into `message-composer.tsx` and `conversation-route.tsx` with theme tokens, Escape/outside-click close, and emoji+text SQLite/WebSocket persistence.
3. **Phase 10C — Functional account deletion:**
   - Added `users.deleted_at` (`backend/app/features/users/models.py`, migration `0006_account_deletion`), `POST /api/v1/users/me/delete-challenge`, and `DELETE /api/v1/users/me` (`users/{schemas,service,router}.py`).
   - Enforces CSRF, trusted origin, `"DELETE"` confirmation, and atomic `OTPChallenge` mock-OTP verification; removes contacts, revokes all sessions, invalidates WS & attachment tickets (`ticket_store.revoke_user`, `attachment_ticket_store.revoke_user`), disconnects active WS sockets (`connection_manager.disconnect_user`), deterministically promotes earliest-joined active group member if sole admin, and tombstones the user (`phone_number = f"del:{id}"`, `display_name = "Deleted account"`, `avatar_url = None`) so shared histories retain FK integrity.
   - Proxy allowlisted `users/me/delete-challenge` (`POST`) & `users/me` (`DELETE`), updated `AuthProvider.clearAuthenticatedState`, `SettingsPanel` (`AccountSection`), `chat-store-provider.tsx`, and `conversation-route.tsx` deleted-peer state.
4. **Phase 10D — Functional dark mode:**
   - Added `ThemeProvider` (`frontend/src/theme/theme-provider.tsx`, `useSyncExternalStore` over `localStorage["signal_theme"]`), zero-flash `<head>` theme init script in `layout.tsx`, activated `Light` / `Dark` / `System default` controls in `SettingsPanel` (`AppearanceSection`), and styled `[data-theme="dark"]` across all chat, rail, sidebar, bubble, composer, picker, attachment, modal, dialog, and login surfaces in `chats.css` and `login.css`.
5. **Phase 10E — Persistent photo and file attachments:**
   - Added `Message.has_attachment` + `Attachment` metadata table (`backend/app/features/messages/models.py`, migration `0007_message_attachments`, `seed.py` updated to `0007_message_attachments`), config settings (`upload_dir`, `max_attachment_bytes = 10 MB`), and `.gitignore` rules (`backend/uploads/`, `uploads/`).
   - Implemented single-use upload/download tickets (`POST /conversations/{id}/attachments/ticket`, `POST /attachments/{id}/ticket`), direct-to-backend binary upload (`POST /conversations/{id}/attachments` with `CORSMiddleware` restricted to `TRUSTED_ORIGINS`, magic-byte/OOXML/UTF-8 content verification, opaque UUID filenames, atomic DB+file cleanup), and ticket/cookie download (`GET /attachments/{id}/content` enforcing `joined_at`, `cleared_through_message_id`, `X-Content-Type-Options: nosniff`, `inline` for images vs `attachment` for documents).
   - Wired paperclip file picker, composer preview strip, `"Photo"` / filename sidebar previews, `AttachmentView` image preview + lightbox modal + document download (`frontend/src/app/chats/{attachment-view,backend-origin,message-bubble,message-composer,conversation-route,chat-store-provider,use-message-socket}.ts(x)`).

### Verification results (Phase 10)

- **Backend Ruff:** `.venv\Scripts\ruff.exe check .` (`All checks passed!`) and `ruff format --check .` (`66 files already formatted`).
- **Backend targeted pytest:** `12 passed in 8.90s` (`tests/test_migrations.py`, `tests/test_account_deletion.py`, `tests/test_attachments.py`).
- **Isolated Alembic verification:** `alembic upgrade head` (`0001 -> 0007_message_attachments`), `alembic check` (`No new upgrade operations detected.`), `python -m app.seed`, `alembic downgrade 0001_core_schema`, `alembic upgrade head`, and `alembic check` all succeeded against a scratch SQLite DB.
- **Frontend verification:** `node --test tests/*.test.mjs` (**21 passed, 0 failed**), `npm run lint` (0 warnings/errors), `npx tsc --noEmit`, and `npm run build` (`10/10` pages) all passed.
- **Awaiting user execution:** Full backend `pytest -q` run, pushing commits to GitHub, adding `UPLOAD_DIR=/data/uploads` (and optional `MAX_ATTACHMENT_BYTES=10485760`) on Railway, and live browser verification of Phase 10A–10E.

## Custom Profile Picture Upload & Read All Enhancements

**Status: Verified locally; user confirmed manual local browser testing of both Custom Profile Picture Upload and Read All plus full backend verification (`134 passed in 76.71s`, Ruff, `alembic check`), and subsequent retired-avatar catalog cleanup passed all frontend checks (`24/24` tests, `eslint`, `tsc --noEmit`, `next build`), Ruff (`69` files), `alembic check`, and `29/29` targeted backend user/avatar/seed tests.**

### Implemented work

1. **Custom profile picture upload (no schema migration required):**
   - **Backend config & dependency:** Added `pillow==13.0.0` to `backend/requirements.txt` (needed for full image decoding, decompression-bomb pixel enforcement, EXIF orientation transpose, metadata stripping, and `<= 512×512` WebP conversion) and `AVATAR_UPLOAD_DIR` (`backend/uploads/avatars` locally, `/data/avatars` in Railway) + `MAX_AVATAR_BYTES=5242880` (`5 MB`) in `backend/app/core/config.py` and `backend/.env.example`. Ignored `backend/avatars/` alongside `backend/uploads/` in `.gitignore`.
   - **Endpoints & cleanup (`backend/app/features/users/{avatars,schemas,service,router}.py`, `backend/app/main.py`):** Added CSRF/Origin-protected `POST /api/v1/users/me/avatar/ticket` (`60s` single-use ticket), direct-to-backend `POST /api/v1/users/me/avatar` (`X-Upload-Ticket` + `require_trusted_origin`, storing opaque `32`-hex `.webp` files and versioned URLs `/api/v1/users/avatars/{hex}` in existing `users.avatar_url`), and authenticated `GET /api/v1/users/avatars/{avatar_id}` (verifies active DB owner row, returns `image/webp` with `X-Content-Type-Options: nosniff` and `private, max-age=31536000, immutable`). Updated `PATCH /api/v1/users/me` and `DELETE /api/v1/users/me` to clean up replaced/removed/deleted custom avatar files post-commit, reject spoofed/foreign custom avatar URLs, and broadcast `conversation.updated` to active peers/sessions.
   - **Frontend (`route.ts`, `avatar-image.tsx`, `avatars.ts`, `avatar-upload.ts`, `avatar-upload-controls.tsx`, `setup-profile/profile-form.tsx`, `setup-profile.css`, `chats/settings-panel.tsx`, `chats.css`):** Allowlisted `POST users/me/avatar/ticket` and `GET users/avatars/{32hex}` in the Next.js proxy; added client-side validation + immediate square/circular crop preview + Replace/Cancel/Remove controls in both `/setup-profile` and `Settings > Profile` in light and dark modes; preserved existing predefined choices and `AvatarImage` initials fallback.
   - **Predefined avatar catalog cleanup (post commit `74140a55`):** Removed intentionally deleted portraits (`avatar-14.webp`, `15`, `16`, `22`, `24`) from selectable `USER_AVATARS` (`frontend/src/app/avatars.ts`), `PORTRAIT_AVATAR_PATHS` (`backend/app/features/users/schemas.py`), `ATTRIBUTION.md`, and test expectations (`frontend/tests/avatars.test.mjs`, `backend/tests/test_users.py`), while adding `RETIRED_USER_AVATAR_FALLBACKS` in `resolveUserAvatarUrl` so existing accounts with retired IDs render active fallback portraits without DB changes.
2. **Read All conversations (`POST /api/v1/conversations/read-all`, no schema migration required):**
   - **Backend (`backend/app/features/conversations/{schemas,service,router}.py`):** Implemented atomic bulk `read_all_conversations` inside `BEGIN IMMEDIATE` marking all eligible unread `MessageReceipt` rows as read (`delivered_at` initialized if `None`, monotonic `read_at`) across direct and group chats while excluding incoming pending message requests, blocked chats, pre-`joined_at` group history, and cleared-through messages; emits post-commit `receipt.updated` WebSocket broadcasts only for changed receipts.
   - **Frontend (`route.ts`, `chat-store-provider.tsx`, `conversation-sidebar.tsx`, `chats.css`):** Allowlisted `POST conversations/read-all`, added in-flight guarded `markAllConversationsRead` + background refresh reconciliation, inserted `Read All` as item 3 in `.sidebar-dropdown` (disabled when no eligible unread messages exist), updated `ArrowDown`/`ArrowUp` focus skipping for disabled items, and added dismissible `.sidebar-status-banner` feedback (`"All chats marked as read."` or pending-request qualification).

### Verification results

- **User-verified full backend suite & manual browser checks:**
  - Full `pytest` suite: **134 passed in 76.71s**.
  - Ruff lint (`All checks passed!`), Ruff formatting (`69 files already formatted`), and `alembic check` (`No new upgrade operations detected.`) passed.
  - Manual local browser testing: both **Custom Profile Picture Upload** and **Read All** confirmed working properly.
- **Post-avatar-catalog-cleanup checks (agent-verified):**
  - **Backend Ruff & Alembic:** `.venv\Scripts\python.exe -m ruff check .` (`All checks passed!`), `ruff format --check .` (`69 files already formatted`), `alembic check` (`No new upgrade operations detected.`).
  - **Backend targeted pytest:** **29 passed in 54.69s** (`tests/test_users.py` `18/18`, `tests/test_custom_avatars.py` `3/3`, `tests/test_seed.py` `8/8`).
  - **Frontend checks:** `node --test tests/*.test.mjs` (**24 passed, 0 failed**: `api-proxy.test.mjs` `20/20`, `avatars.test.mjs` `2/2`, `composer-helpers.test.mjs` `2/2`), `npm run lint` (`0` errors), `npx tsc --noEmit` (`0` errors), and `npm run build` (`10/10` pages).
- **Remaining deployment steps:** Set `AVATAR_UPLOAD_DIR=/data/avatars` (and optional `MAX_AVATAR_BYTES=5242880`) on Railway, commit and push changes to GitHub, and verify hosted deployment.

---

## Custom Group Picture Upload (2026-12-17)

**Status: Implemented and verified via targeted backend pytest (14/14), Ruff (71 files), Alembic check, and full frontend lint/tsc/build/unit checks (25/25); full backend `pytest` suite and manual browser verification awaiting user execution.**

### Implemented work

1. **Backend storage, tickets, and staged upload cleanup (`backend/app/features/conversations/avatars.py`):**
   - Added `GroupAvatarTicketStore` supporting purpose-scoped single-use `60s` tickets (`group_create` and `group_update`) bound to `(user_id, session_id)` (and `conversation_id` for existing group updates), plus `120s` single-claim `staged_uploads` for new group creation with automatic sweep of expired `.webp` files and `revoke_staged_for_user` cleanup when deleting an account.
   - Reused `process_and_sanitize_avatar`, `resolve_avatar_storage_path`, `write_avatar_file`, and `remove_avatar_file` from `backend/app/features/users/avatars.py` (no duplicate Pillow processing or new dependencies), storing custom group WebP images in isolated `<AVATAR_UPLOAD_DIR>/groups/{32hex}.webp` (`/data/avatars/groups/` in Railway).
2. **Backend schemas, services, endpoints, and middleware (`backend/app/features/conversations/{schemas,service,router}.py`, `backend/app/features/users/router.py`, `backend/app/main.py`):**
   - Added `POST /api/v1/conversations/groups/avatar/ticket`, `POST /api/v1/conversations/groups/avatar` (staged upload during group creation with `staged_avatar_token` atomic claim on `POST /api/v1/conversations/groups` and immediate file cleanup if creation fails), `POST /api/v1/conversations/{conversation_id}/avatar/ticket`, `POST /api/v1/conversations/{conversation_id}/avatar` (admin-only replacement with prior custom file cleanup and post-commit `conversation.updated` WebSocket broadcast), and authenticated `GET /api/v1/conversations/avatars/{avatar_id}` (active group members only; `404` for non-members/removed members; `private, max-age=31536000, immutable` with `X-Content-Type-Options: nosniff`).
   - Updated `PATCH /api/v1/conversations/{conversation_id}` (`GroupNameUpdate.valid_avatar`) to preserve current custom group URLs, allow switching to predefined group icons (`avatar-01.svg`–`avatar-08.svg`) or `group-default.svg` while removing unreferenced custom files, and reject spoofed/foreign custom URLs. Active custom group pictures remain intact if the uploader leaves or deletes their account.
3. **Frontend proxy, upload helper, and UI (`frontend/src/app/api/v1/[...path]/route.ts`, `avatars.ts`, `avatar-upload.ts`, `chats/conversation-sidebar.tsx`, `chats/conversation-dialogs.tsx`, `chats/chats.css`):**
   - Allowlisted `POST conversations/groups/avatar/ticket`, `POST conversations/{id}/avatar/ticket`, and `GET conversations/avatars/{32hex}` (with immutable cache header preservation) in the same-origin Next.js REST proxy.
   - Extracted shared `postTicketedBinaryUpload` in `avatar-upload.ts` and added `uploadStagedGroupAvatarFile` and `uploadExistingGroupAvatarFile`.
   - Integrated `AvatarUploadControls` (camera `Upload photo` button, instant local square/circular crop preview, `Replace photo`, `Cancel`, and `Restore default`) into both the **New group** creation step (`conversation-sidebar.tsx`) and **Group info / settings** (`conversation-dialogs.tsx`) with duplicate-submit guards, light/dark styling, and cancel restoration while preserving all predefined group avatars.
4. **Tests & documentation:**
   - Added `backend/tests/test_group_avatars.py` (3 end-to-end regression tests covering staged creation/failure cleanup/replay/foreign-claim isolation, admin-only upload/replacement/predefined switch/restore-default/account-deletion preservation/WebSocket sync, and expired staged upload cleanup).
   - Extended `frontend/tests/api-proxy.test.mjs` with group avatar proxy allowlist checks and verified `README.md` + `docs/PROGRESS.md`.

### Verification results

- **Backend Ruff & Alembic (agent-verified):**
  - `.venv\Scripts\python.exe -m ruff check .`: `All checks passed!`
  - `.venv\Scripts\python.exe -m ruff format --check .`: `71 files already formatted`
  - `.venv\Scripts\python.exe -m alembic check`: `No new upgrade operations detected.`
- **Targeted backend pytest (agent-verified):**
  - `.venv\Scripts\python.exe -m pytest -vv tests/test_group_avatars.py tests/test_conversations.py tests/test_custom_avatars.py tests/test_account_deletion.py`: **14 passed in 8.57s** (`test_group_avatars.py` `3/3`, `test_conversations.py` `5/5`, `test_custom_avatars.py` `3/3`, `test_account_deletion.py` `3/3`).
- **Frontend checks (agent-verified):**
  - `node --test tests/*.test.mjs`: **25 passed, 0 failed** (`api-proxy.test.mjs` `21/21`, `avatars.test.mjs` `2/2`, `composer-helpers.test.mjs` `2/2`).
  - `npm run lint`: passed (`0` errors).
  - `npx tsc --noEmit`: passed (`0` errors).
  - `npm run build`: passed (`10/10` pages).
- **Pending user execution:** Full backend `pytest` suite (`backend\.venv\Scripts\python.exe -m pytest -q`) and manual local/hosted browser testing of creating a group with a custom photo, replacing/restoring group avatars, non-admin restrictions, and member-vs-non-member visibility.

## Roadmap

1. Phase 0 — Project/database foundation
2. Phase 1A — OTP request API
3. Phase 1B — Internal OTP verification service
4. Phase 1C — JWT, HttpOnly cookies, persistent sessions, and public OTP verification
5. Phase 1D — CSRF, profile, and logout
6. Phase 2A — Same-origin REST proxy and live verification (complete)
7. Phase 2B.1 — Build the Signal-inspired educational marketing landing page
8. Phase 2C — Combined phone login/registration, OTP, session restoration,
   and profile setup using the approved routes
9. Phase 3 — Signal Desktop-inspired responsive chat and settings layout
10. Phase 4 — Contacts and conversations (backend tests passing; browser verification pending)
11. Phase 5 — Direct messaging and WebSockets (including Phase 5F message requests; backend tests passing; browser verification pending)
12. Phase 6 — Receipts, typing, presence, and unread state (backend tests passing; browser verification pending)
13. Phase 7 — Group messaging (backend tests and Alembic migration `0004_group_avatar` verified; multi-browser verification pending)
14. Phase 8 — UI completion, settings, and mandatory Coming Soon placeholders
    for voice/video calls, stories, and linked devices; disclose simulated or
    placeholder end-to-end encryption (implemented; frontend checks passed;
    manual browser verification pending).
15. Phase 9A — Mandatory repeatable, duplicate-safe seeding of the actual SQLite
    database with multiple users, contacts, direct/group conversations, and messages
    (implemented; 7 seed pytest tests and Ruff passed).
16. Phase 9B — Mandatory final testing, bug fixes, and usable setup/deployed demo
    (functional corrections implemented; 117 backend pytest tests, frontend
    lint/tsc/build/proxy tests, and backend Ruff passed; multi-browser verification pending).
17. Phase 9C — Mandatory README: demo credentials, setup, stack, architecture,
    database schema and ER diagram, assumptions, mock OTP, simulated encryption,
    and placeholders (implemented).
18. Phase 9D — Mandatory deployment of the working website
    (deployment configs, `/backend/railway.toml`, and `docs/DEPLOYMENT.md` prepared;
    both deployment tests passed; live cloud rollout pending user execution).
19. Phase 10 — Optional work only after mandatory features and deployment:
    attachments, reactions, quoted replies, disappearing messages, dark mode,
    responsive design refinement, and keyboard shortcuts.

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
