from __future__ import annotations

import json
from typing import Optional

MAX_ARGS_LENGTH = 2048


def encode_args(args) -> Optional[str]:
    if args is None:
        return None
    try:
        encoded = json.dumps(args)
    except (TypeError, ValueError):
        return None
    if len(encoded) <= MAX_ARGS_LENGTH:
        return encoded
    return f"{encoded[:MAX_ARGS_LENGTH]}...(truncated)"
