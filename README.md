
# Signal Clone

A full-stack messaging platform inspired by Signal Messenger,
developed for the Scaler AI Labs SDE Fullstack assignment.

## Overview

The project aims to recreate Signal's interface, user experience,
and core messaging workflows through a modular full-stack
architecture.

The application will support user onboarding, contact management,
real-time direct messaging, group conversations, and persistent
message history.

## Planned Features

- User registration and authentication
- Profile and contact management
- Real-time one-on-one messaging
- Group messaging and member administration
- Message delivery and read receipts
- Typing indicators and unread message counts
- Signal-inspired user interface
- Persistent SQLite database

## Technology Stack

| Layer | Technology |
| --- | --- |
| Frontend | Next.js, TypeScript |
| Backend | Python, FastAPI |
| API Communication | REST |
| Real-time Communication | WebSockets |
| Database | SQLite |
| ORM | SQLAlchemy |
| Authentication | JWT |

## Repository Structure

- `frontend/` - Next.js frontend application.
- `backend/` - FastAPI backend application.
- `docs/` - Technical documentation and architecture decisions.

## Development Status

The project is currently under active development.

## Disclaimer

This is an independent educational project inspired by Signal
Messenger. It is not affiliated with Signal or the Signal Foundation.

The project does not implement Signal's actual end-to-end
encryption protocol. Verification and encryption-related
functionality will be simulated where permitted by the assignment.
