# backend/fastapi_app/utils/timesince.py
from datetime import datetime

def timesince(dt: datetime):
    """
    Return a human-readable time difference string
    """
    now = datetime.utcnow()
    diff = now - dt
    seconds = diff.total_seconds()

    if seconds < 60:
        return f"{int(seconds)}s"
    elif seconds < 3600:
        return f"{int(seconds // 60)}m"
    elif seconds < 86400:
        return f"{int(seconds // 3600)}h"
    elif seconds < 604800:
        return f"{int(seconds // 86400)}d"
    else:
        return dt.strftime("%b %d")
