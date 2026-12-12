"""
Milestone: M7 - Retries with Exponential Backoff and Jitter
Author: Ashish Srivastava
Date: 2026-12-12

Encapsulates outbound HTTP retry rules independently from business endpoints in
client.py. Distinguishes transient server/network failures (429, 502, 503, 504,
timeouts, connection drops) from non-retryable client errors, honors Retry-After,
enforces Idempotency-Key safety before retrying POST calls, and accepts an injected
sleep function so pytest verifies backoff timing without real wall-clock delays.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from typing import Any

import requests

from .errors import UpstreamTimeout, UpstreamUnavailable

RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
RETRYABLE_METHODS = {"GET", "PUT", "DELETE"}
MAX_ATTEMPTS = 3
# Exponential base delays (seconds) between attempt 1->2 and attempt 2->3.
BACKOFF_DELAYS = (0.5, 1.0)


def is_retryable_method(method: str, headers: dict[str, str] | None) -> bool:
    """Return True when repeating the HTTP method cannot create duplicate bookings.

    GET, PUT, and DELETE are naturally idempotent. POST is only safe to replay
    when the caller supplies an Idempotency-Key header to deduplicate on the server.
    """
    upper_method = method.upper()
    if upper_method in RETRYABLE_METHODS:
        return True
    if upper_method == "POST" and headers:
        return any(k.lower() == "idempotency-key" and v for k, v in headers.items())
    return False


def get_retry_after(response: requests.Response) -> float | None:
    """Parse numeric Retry-After header seconds when FastShip returns 429/503."""
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        delay = float(value)
    except ValueError:
        return None
    return max(0.0, delay)


def compute_backoff_delay(
    attempt_index: int,
    *,
    retry_after: float | None = None,
    jitter_fn: Callable[[], float] = random.random,
) -> float:
    """Calculate sleep duration in seconds combining Retry-After or backoff + jitter.

    Adding up to 20% random jitter spreads simultaneous retries across clients so
    recovering servers avoid thundering-herd spikes.
    """
    if retry_after is not None:
        return retry_after
    base_delay = BACKOFF_DELAYS[min(attempt_index, len(BACKOFF_DELAYS) - 1)]
    # Jitter spans 0%..20% above the base delay via injectable jitter_fn().
    return base_delay + (base_delay * 0.2 * jitter_fn())


def request_with_retry(
    session: requests.Session,
    method: str,
    url: str,
    *,
    timeout: float | tuple[float, float],
    headers: dict[str, str] | None = None,
    sleep_func: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> requests.Response:
    """Execute one HTTP request with bounded retries, backoff, and domain error wrapping.

    Called by FastShipClient._request() (`client.py`). Delegates the actual network
    call to `session.request()`, inspects status codes and transport exceptions, and
    either sleeps via `sleep_func` before retrying or maps exhausted failures to
    `UpstreamTimeout` / `UpstreamUnavailable` (`errors.py`) using `raise ... from exc`.
    """
    can_retry = is_retryable_method(method, headers)
    last_exc: Exception | None = None

    for attempt in range(MAX_ATTEMPTS):
        try:
            response = session.request(
                method=method,
                url=url,
                timeout=timeout,
                headers=headers,
                **kwargs,
            )
        except requests.Timeout as exc:
            last_exc = exc
            if can_retry and attempt < MAX_ATTEMPTS - 1:
                sleep_func(compute_backoff_delay(attempt))
                continue
            # Preserve the original traceback chain using `raise ... from exc`.
            raise UpstreamTimeout("FastShip request timed out") from exc
        except requests.ConnectionError as exc:
            last_exc = exc
            if can_retry and attempt < MAX_ATTEMPTS - 1:
                sleep_func(compute_backoff_delay(attempt))
                continue
            raise UpstreamUnavailable("Unable to connect to FastShip API") from exc
        except requests.RequestException as exc:
            # Never leak raw requests exceptions outside the client boundary.
            raise UpstreamUnavailable(f"Unexpected HTTP failure: {exc}") from exc

        # Retry only transient status codes (429/502/503/504) on safe methods.
        if (
            response.status_code in RETRYABLE_STATUS_CODES
            and can_retry
            and attempt < MAX_ATTEMPTS - 1
        ):
            delay = compute_backoff_delay(
                attempt, retry_after=get_retry_after(response)
            )
            sleep_func(delay)
            continue

        return response

    raise UpstreamUnavailable("FastShip request failed after retries") from last_exc
