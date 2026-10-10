"""Small helpers shared by the routes."""
from __future__ import annotations

import math
from typing import Any

from fastapi.responses import JSONResponse


def json_safe(obj: Any) -> Any:
    """Replace non-finite floats with None so the JSON encoder (allow_nan=False) never fails; the engine clamps, this is the belt."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    return obj


def respond(model_or_dict: Any, status_code: int = 200) -> JSONResponse:
    data = model_or_dict.model_dump(mode="json") if hasattr(model_or_dict, "model_dump") else model_or_dict
    return JSONResponse(json_safe(data), status_code=status_code)
