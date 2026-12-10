"""One tiny JSON file per session recording that the nudge already fired.

Minimum Python is 3.7 (`from __future__ import annotations`).
"""

from __future__ import annotations

import json
import os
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


def mark_fired(session_id: str) -> bool:
    """Atomically claim the one firing. True only for the single caller that created the file.

    Parallel tool calls run their hooks concurrently, so check-then-write would let
    every one of them fire. O_EXCL succeeds for exactly one creator; the rest get
    False. Raises OSError when state cannot be written; callers must allow then.
    """
    path = state_path(session_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps({"fired": True}))
    return True
