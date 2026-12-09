"""One tiny JSON file per session recording that the nudge already fired."""

import json
import re
import tempfile
from pathlib import Path

_SAFE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def state_path(session_id: str) -> Path:
    if not isinstance(session_id, str) or not _SAFE_ID.fullmatch(session_id):
        raise ValueError("unsafe session id")
    return Path(tempfile.gettempdir()) / "aus" / f"{session_id}.json"


def has_fired(session_id: str) -> bool:
    """True only when the state file is readable and says fired. Any failure is 'not fired'."""
    try:
        return json.loads(state_path(session_id).read_text(encoding="utf-8")).get("fired") is True
    except (OSError, ValueError, AttributeError):
        return False


def mark_fired(session_id: str) -> None:
    """Record the firing. Raises OSError when state cannot be written; callers must allow then."""
    path = state_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"fired": True}), encoding="utf-8")
