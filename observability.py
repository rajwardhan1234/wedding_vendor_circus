"""
Observability Helper
Provides structured step tracing (module, duration_ms, status, summary)
for Legislature, Obs, Judiciary, HITL, Executor, and The Speaker.
"""

import functools
import json
import logging
import time
from typing import Any, Callable

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("wedding_circus")


def trace_step(module_name: str) -> Callable:
    """Decorator to log start, duration_ms, and outcome of any pipeline step."""
    def decorator(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs) -> Any:
            t0 = time.perf_counter()
            try:
                result = fn(*args, **kwargs)
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                count = len(result) if isinstance(result, (list, dict)) else 1
                logger.info(
                    json.dumps({
                        "module": module_name,
                        "fn": fn.__name__,
                        "status": "ok",
                        "duration_ms": elapsed_ms,
                        "output_count": count,
                    })
                )
                return result
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                logger.error(
                    json.dumps({
                        "module": module_name,
                        "fn": fn.__name__,
                        "status": "error",
                        "duration_ms": elapsed_ms,
                        "error": str(exc),
                    })
                )
                raise
        return wrapper
    return decorator
