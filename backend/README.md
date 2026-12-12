# Signal Clone Backend

REST API and real-time communication backend for the Signal Clone messaging
platform.

## Technology Stack

- Python 3.13
- FastAPI
- Uvicorn
- SQLAlchemy
- SQLite
- JWT
- WebSockets

## Local Setup

Create a virtual environment:

```bash
python -m venv .venv
```

Activate the virtual environment and install dependencies:

```bash
python -m pip install -r requirements-dev.txt
```

Start the development server:

```bash
python -m uvicorn app.main:app --reload
```

## API Documentation

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Health check: http://localhost:8000/health

## Development Checks

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
```
