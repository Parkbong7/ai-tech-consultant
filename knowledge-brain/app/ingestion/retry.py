import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

import httpx

T = TypeVar("T")


@dataclass(frozen=True)
class RetryConfig:
    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 5.0


def default_is_retryable(exc: Exception) -> bool:
    if isinstance(exc, (httpx.TimeoutException, httpx.TransportError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500 or exc.response.status_code == 429
    return False


async def retry_async(
    operation: Callable[[], Awaitable[T]],
    *,
    config: RetryConfig | None = None,
    is_retryable: Callable[[Exception], bool] = default_is_retryable,
) -> T:
    """Execute an async operation with exponential backoff for transient errors."""
    cfg = config or RetryConfig()
    if cfg.max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")

    last_error: Exception | None = None
    for attempt in range(1, cfg.max_attempts + 1):
        try:
            return await operation()
        except Exception as exc:  # noqa: BLE001 - filtered by is_retryable
            last_error = exc
            if attempt >= cfg.max_attempts or not is_retryable(exc):
                raise
            delay = min(cfg.base_delay_seconds * (2 ** (attempt - 1)), cfg.max_delay_seconds)
            if delay > 0:
                await asyncio.sleep(delay)

    assert last_error is not None
    raise last_error
