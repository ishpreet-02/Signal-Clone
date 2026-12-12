from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return the current UTC time for database storage."""
    return datetime.now(UTC).replace(tzinfo=None)
