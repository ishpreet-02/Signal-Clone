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
| Same-origin Next.js Route Handler REST proxy | Future | Simplifies cookie handling; adds proxy layer. |
| Session-bound HMAC CSRF + exact Origin | Origin check partly implemented | Cookie flows need CSRF; exact Origin is intentionally strict. |
| REST writes for durable operations | Future | Clear request/response semantics for persisted actions. |
| Native WebSocket real-time events | Future | Direct event delivery without polling. |
| Short-lived single-use WebSocket tickets | Future | Avoids sending a primary cookie/token over WebSocket auth. |
| Single backend worker/instance initially | Future deployment constraint | Fits SQLite; limits horizontal scale. |
| No Redis or microservices initially | Approved | Keeps take-home scope manageable. |
| Signal Desktop-inspired responsive website | Future UI | Browser website, not a native application. |
| Phase-wise work with user-controlled Git | Ongoing | Keeps scope and history user-controlled. |

## Deployment

Unresolved. Vercel, Railway, and Alwaysdata have been discussed, but no provider
is selected. Deployment must account for SQLite filesystem and WAL compatibility.
