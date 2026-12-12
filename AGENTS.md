# Signal Clone Agent Instructions

## Project overview

Signal Clone is a Signal-inspired messaging website for the Scaler AI Labs SDE
Fullstack take-home assignment. The target is a Signal Desktop-inspired desktop
browser interface with responsive mobile-browser behavior. It is not a native
Android, iOS, or Electron application.

## Required stack

- Next.js, TypeScript, Tailwind CSS
- FastAPI
- SQLite, async SQLAlchemy, aiosqlite, Alembic

## Development workflow

- Implement only the user-requested phase; never build the whole app at once.
- Inspect existing code before changing it. Reuse working implementations and
  keep changes small, understandable, and testable.
- Do not proceed to later phases automatically. Discuss major architecture,
  security, dependency, or UI choices before implementing them.
- Make routine choices only when consistent with approved architecture. Report
  genuine blockers instead of silently changing architecture.
- Complete mandatory requirements before optional features.

## Git ownership

The user exclusively stages, commits, pushes, creates/switches branches, and
rewrites history. Agents may inspect Git read-only, but must not run `git add`,
stage/unstage changes, commit, push, branch, rewrite history, or revert
unrelated user changes. Provide a changed-file summary and recommended commit
message at task completion.

## Backend conventions

- Use the feature-based modular monolith: HTTP handling in routers, business
  rules in services, Pydantic schemas for validation, SQLAlchemy models for
  persistence.
- Use async database operations, short explicit transactions, and existing
  naive-UTC timestamps.
- Preserve SQLite foreign-key enforcement and the configured busy timeout.
- Use Alembic for schema changes; never create tables automatically on startup.
- Avoid unnecessary dependencies and repository abstractions. Follow Ruff.

## Frontend conventions

- Use Next.js App Router with strict TypeScript and focused reusable components.
- Avoid needless state-management libraries. Follow agreed Signal Desktop visual
  references; do not invent major UI decisions without user approval.
- Support desktop and responsive mobile browsers. Do not build native apps or
  simulate backend functionality with hardcoded frontend data.

## Security conventions

- Follow the approved future authentication architecture in
  `docs/DECISIONS.md`.
- Never expose or commit secrets or authentication tokens, weaken checks to
  pass tests, or delete/reset the SQLite database without approval.
- Keep environment configuration outside source code and use isolated temporary
  databases for tests.

## Verification

Before reporting completion, run relevant tests and lint/format/build checks,
preserving previously passing tests. Report actual results and distinguish
implemented, tested, and manually verified behavior. Never fabricate results.
If the virtual environment is inaccessible, report that and give user commands;
do not recreate it without approval.

## Context and handover

At the start of each task, read this file, `docs/PROGRESS.md`, then the relevant
parts of `docs/PROJECT_CONTEXT.md` and `docs/DECISIONS.md`; inspect source and
read-only Git status before implementing the explicit request. Investigate any
documentation/source mismatch.

Before handover, update `docs/PROGRESS.md` with phase, files, actual test
results, unresolved issues, and next proposed phase. Mark unrun tests as
pending and user-side verification as awaiting verification. Update
`docs/DECISIONS.md` only for user-approved architecture decisions.

## Strict UI Replication Rules

- The objective is to reproduce Signal's original UI as closely as possible.
- Preserve original branding references, headings, descriptions, colors, typography, icons, layouts and visual elements.
- Do not independently rewrite text or introduce alternative branding.
- Do not add repeated educational-purpose notices, banners or labels to the UI. Project disclosures belong in the README.
- Follow the user-approved authentication and navigation workflow.
- Ask the user before making significant design, content or workflow deviations.
- Preserve changes manually made by the user.
- Implement application code independently without plagiarizing existing repositories.
- Do not represent unimplemented security functionality as operational.
- Prioritize visual fidelity over creative redesign.