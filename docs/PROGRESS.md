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

**Phase 2D — Authentication integration: implemented; browser verification pending.**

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
  each attempt, reconnects with capped exponential delays and a 10-attempt
  bound, stops when authentication is invalidated, and synchronizes gaps using
  the `after_id` REST cursor after every successful reconnect. It refreshes the
  sidebar, merges events with history without duplicates, and ignores stale
  conversation responses.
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
  backend coverage is in `backend/tests/test_messages.py`.
- **Actual checks in this environment:** frontend `npm run lint`,
  `npx tsc --noEmit`, and `npm run build` passed. The Node proxy suite passed
  (15 tests; Node emitted the existing module-type warning). Backend Ruff lint
  passed and Ruff format check passed (52 Python files). The
  baseline before implementation also passed these frontend checks and the
  original 14 proxy tests. The backend `.venv` Python executable cannot be
  launched by Windows (`Unable to create process ... The file cannot be
  accessed by the system`); therefore backend pytest, pip check, Alembic check,
  actual SQLite row inspection, and backend runtime/API tests remain pending.
  The browser automation host is unavailable here, so two-browser delivery,
  reconnect, refresh/history, authorization, and logout behavior remain
  awaiting manual verification. No backend behavior is reported as runtime
  verified from the authored tests alone.
- **Manual verification when Python/browser access is available:** from
  `backend`, run `python -m alembic upgrade head`, then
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
  Phase 5 work, including message requests, before continuing the remaining
  Phase 5 scope. Delivery/read updates, presence, and typing remain deferred.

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
- Actual frontend checks: `npm run lint`, `npx tsc --noEmit`, and
  `npm run build` passed. The Node proxy suite passed (16 tests); Node printed
  the existing module-type warning. Backend checks were attempted separately,
  but `python.exe` at the WindowsApps alias and the backend `.venv` interpreter
  are inaccessible in this environment. Therefore pytest, Ruff lint/format,
  pip check, Alembic check, migration application, and backend API/database
  behavior remain pending; no backend runtime result is claimed. Browser
  automation was unavailable, so visual comparison and the two-account flow
  remain awaiting manual verification.
- Manual verification: apply `python -m alembic upgrade head` in `backend`,
  start FastAPI and Next.js, then sign in as User A and User B in separate
  browser profiles. Have A create/open a direct conversation and send its first
  message. Confirm B sees the request panel and cannot reply; accept as B,
  confirm the panel disappears and composer becomes available, then send B's
  reply. Refresh and confirm the accepted state persists. Repeat with a new
  conversation and choose Block; confirm sends from both sides are rejected,
  history remains, and the blocked state persists after refresh. Verify Report
  opens its placeholder without claiming success.
- **Next proposed task:** Resume the remaining Phase 5 work and verification;
  do not proceed to Phase 6 until instructed.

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
10. Phase 4 — Contacts and conversations (implementation present; runtime and browser verification pending)
11. Phase 5 — Direct messaging and WebSockets (including Phase 5F message requests; backend runtime and browser verification pending)
12. Phase 6 — Indicators, presence, and typing (deferred until Phase 5 verification and remaining scope are complete)
13. Phase 7 — Group messaging
14. Phase 8 — UI completion, settings, and mandatory Coming Soon placeholders
    for voice/video calls, stories, and linked devices; disclose simulated or
    placeholder end-to-end encryption.
15. Phase 9A — Mandatory repeatable, duplicate-safe seeding of the actual SQLite
    database with multiple users, contacts, direct/group conversations, and messages.
16. Phase 9B — Mandatory final testing and a usable setup/deployed demo.
17. Phase 9C — Mandatory README: demo credentials, setup, stack, architecture,
    database schema and ER diagram, assumptions, mock OTP, simulated encryption,
    and placeholders.
18. Phase 9D — Mandatory deployment of the working website.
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
