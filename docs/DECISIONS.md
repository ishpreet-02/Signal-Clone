# Architectural Decisions

All items below are approved architecture. Items marked **future** are not
claims of implemented functionality.

| Decision | Status | Rationale and trade-off |
| --- | --- | --- |
| Feature-based modular monolith | Implemented foundation | Keeps related endpoint code together without early service fragmentation. |
| Next.js frontend + FastAPI backend | Implemented foundation | Separates browser UI and Python API responsibilities. |
| SQLite persistent database | Implemented | Mandatory lightweight persistence; limited concurrent writers require short transactions. |
| Async SQLAlchemy + Alembic | Implemented | Async data access with versioned schema migrations. |
| Phone + mock OTP, no passwords | Partly implemented | Request endpoint exists; mock OTP does not prove ownership. |
| HS256 JWT | Future | Simple initial signing model; secret rotation must be handled later. |
| HttpOnly primary JWT cookie | Future | Reduces JavaScript token exposure; requires CSRF protections. |
| Database-backed session revocation | Schema implemented, behavior future | Supports logout/revocation at the cost of a database lookup. |
| Same-origin Next.js Route Handler REST proxy | Implemented | Simplifies cookie handling; adds proxy layer. |
| Session-bound HMAC CSRF + exact Origin | Origin check partly implemented | Cookie flows need CSRF; exact Origin is intentionally strict. |
| REST writes for durable operations | Implemented | Clear request/response semantics for persisted actions. |
| Native WebSocket real-time events | Implemented for direct and group messaging | Direct event delivery without polling; group events require active membership. |
| Short-lived single-use WebSocket tickets | Implemented | Avoids sending a primary cookie/token over WebSocket auth. |
| Single backend worker/instance initially | Future deployment constraint | Fits SQLite; limits horizontal scale. |
| No Redis or microservices initially | Approved | Keeps take-home scope manageable. |
| Signal Desktop-inspired responsive website | Future UI | Browser website, not a native application. |
| Phase-wise work with user-controlled Git | Ongoing | Keeps scope and history user-controlled. |

## Approved frontend direction

These decisions are approved for future implementation; they do not indicate
that the corresponding screens are complete.

- The marketing landing page will closely follow the visual layout, typography,
  spacing, colors, and overall appearance of [Signal's website](https://signal.org/).
  Identify the site as an educational clone and avoid unsupported encryption
  claims. Replace the primary download action with **Get Started**.
- Get Started leads to a single phone-number registration and login flow using
  the existing mock OTP backend. There is no separate signup, password, or QR
  device-linking flow.
- Restore authenticated sessions without another OTP. After authentication,
  incomplete profiles proceed to setup; completed profiles proceed to chats.
- The messaging UI follows Signal Desktop, with desktop and mobile browser
  layouts. Approved routes are `/`, `/login`, `/verify`, `/setup-profile`,
  `/chats`, `/chats/[id]`, and `/settings`.

## Group membership and history policy

- Group conversations use the existing conversation/member/message/receipt
  tables. User-approved migration `0004_group_avatar` adds only nullable
  `conversations.avatar_url` for supported group avatars.
- Group creators are admins; initial and newly added members receive the member
  role. Admins can edit group info and add/remove saved contacts. Members can
  leave. A sole admin cannot leave or be removed while other active members
  remain because administrator transfer is not implemented.
- A new or re-added member sees only messages created at or after that active
  membership's `joined_at`. Receipts and unread state are not backfilled for
  earlier messages. Empty groups retain their history and membership records.
- Group creation/addition is limited to the acting user's saved contacts and
  groups have a maximum of 100 active members. Adding a group member does not
  create or accept any direct conversation/contact relationship.

## Deployment

Unresolved. Vercel, Railway, and Alwaysdata have been discussed, but no provider
is selected. Deployment must account for SQLite filesystem and WAL compatibility.

## Assignment delivery decisions

- Independently implement application code while closely reproducing the approved
  Signal-inspired visual design; do not copy Signal's application implementation
  or plagiarize other repositories.
- Voice/video calls, stories, and linked devices are mandatory **Coming Soon**
  placeholders. Clearly disclose that actual end-to-end encryption is simulated
  or unimplemented; do not imply real Signal Protocol protection.
- Seed the actual SQLite database with multiple users, contacts, direct/group
  conversations, and messages using a repeatable process that avoids duplicates.
  Provide demo login credentials and a usable application after setup/deployment.
- Mandatory delivery includes final testing, deployment, and README documentation
  of setup, stack, architecture, schema, assumptions, mock OTP, simulated
  encryption, and placeholders, plus a proper database ER diagram.
- Phase 10 enhancements (approved post-deployment):
  - **Branding metadata (10A):** Browser tab uses title `Signal` and Signal-inspired
    blue/white icon (`frontend/src/app/icon.svg`), while retaining project
    educational/non-affiliation disclosures in About and README.
  - **Emoji picker (10B):** Built-in curated zero-dependency category/search emoji
    picker in the composer (`emoji-picker.tsx`) preserving cursor selection and
    SQLite/WebSocket delivery with no extra database tables.
  - **Account deletion tombstone (10C):** `DELETE /api/v1/users/me` requires CSRF,
    trusted origin, `"DELETE"` text confirmation, and mock-OTP challenge verification.
    Because `messages.sender_id` is non-nullable and shared histories must remain
    intact, the user record is tombstoned (`deleted_at` via `0006_account_deletion`,
    `phone_number = f"del:{user_id}"`, `display_name = "Deleted account"`, `avatar_url = None`),
    all sessions/WS tickets/sockets and contacts are revoked/removed immediately, and
    groups where the deleting user was sole active admin deterministically promote the
    earliest-joined active member (`ORDER BY joined_at ASC, user_id ASC`).
  - **Dark mode (10D):** Root `[data-theme="dark"]` CSS tokens driven by `ThemeProvider`
    (`Light`, `Dark`, `System default`) using non-sensitive `localStorage` (`signal_theme`)
    and a pre-paint `<head>` script to prevent theme flash or hydration mismatch.
  - **Persistent attachments (10E):** Supports 10 MB JPEG/PNG/WebP/GIF/PDF/TXT/DOCX/XLSX/PPTX
    uploads (`0007_message_attachments`, `attachments` table, `messages.has_attachment`)
    using single-use tickets over the same-origin proxy followed by direct-to-Railway
    binary upload (`POST /conversations/{id}/attachments`) and ticketed download
    (`GET /attachments/{id}/content`), avoiding Vercel's 4.5 MB serverless payload limit
    while validating magic bytes/OOXML structure, preventing path traversal, and storing
    opaque UUID files under `UPLOAD_DIR` (`/data/uploads` on Railway's persistent volume).
  - Message reactions, quoted replies, disappearing messages, voice/video calls,
    stories, and linked devices remain out of scope / placeholder.
  - **Custom profile picture upload & Read All (post-Phase 10):**
    - Custom avatars support JPEG, PNG, and WebP up to 5 MB (`MAX_AVATAR_BYTES=5242880`),
      using CSRF-protected single-use upload tickets (`POST /api/v1/users/me/avatar/ticket`)
      and direct-to-backend upload (`POST /api/v1/users/me/avatar`) to avoid Vercel's 4.5 MB
      proxy limit. Images are decoded with Pillow (`pillow`), protected against decompression
      bombs (`25M` pixels / `8192×8192` max source), EXIF-transposed, stripped of EXIF/GPS/XMP
      metadata, resized to `<= 512×512` WebP with opaque UUID keys under `AVATAR_UPLOAD_DIR`
      (`/data/avatars` on Railway), stored in existing `users.avatar_url` as versioned URLs
      (`/api/v1/users/avatars/{hex}`), and served only to authenticated users when referenced
      by an active user row. Replaced/removed avatars and deleted accounts clean up orphaned
      custom files without disturbing predefined assets or requiring a DB migration.
    - `Read All` (`POST /api/v1/conversations/read-all`) atomically marks eligible unread direct
      and group receipts read for the actor while excluding incoming pending requests, blocked
      conversations, pre-`joined_at` group history, and cleared-through messages, broadcasting
      post-commit `receipt.updated` events over existing WebSockets.
