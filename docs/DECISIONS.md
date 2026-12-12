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
| Native WebSocket real-time events | Implemented for direct messaging | Direct event delivery without polling. |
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
- Defer attachments, reactions, quoted replies, disappearing messages, dark mode,
  responsive design refinement, and keyboard shortcuts until mandatory features
  and deployment are complete. Basic desktop/mobile browser support remains required.
