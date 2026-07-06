from datetime import datetime, timezone
from pathlib import Path
from fastapi.templating import Jinja2Templates

BASE_DIR = Path(__file__).resolve().parent.parent.parent.parent
TEMPLATES_DIR = BASE_DIR / "frontend" / "templates"

def timesince(dt: datetime) -> str:
    if dt is None:
        return ""
    now = datetime.now(timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return f"{seconds}s ago"
    elif seconds < 3600:
        return f"{seconds // 60}m ago"
    elif seconds < 86400:
        return f"{seconds // 3600}h ago"
    elif seconds < 604800:
        return f"{seconds // 86400}d ago"
    elif seconds < 2592000:
        return f"{seconds // 604800}w ago"
    elif seconds < 31536000:
        return f"{seconds // 2592000}mo ago"
    else:
        return f"{seconds // 31536000}y ago"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["timesince"] = timesince