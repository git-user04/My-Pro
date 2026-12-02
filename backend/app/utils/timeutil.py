from datetime import datetime, timezone


def utcnow():
    """Naive UTC datetime (all DATETIME columns are stored in UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
