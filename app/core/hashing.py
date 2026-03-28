from __future__ import annotations

import hashlib
import json
from typing import Any


def stable_hash(payload: str | bytes | dict[str, Any] | list[Any]) -> str:
    if isinstance(payload, bytes):
        raw = payload
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
