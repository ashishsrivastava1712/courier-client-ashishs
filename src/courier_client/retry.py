"""
Milestone: M9 - Retries with Exponential Backoff, Jitter, and Safe Logging
Author: Ashish Srivastava
Date: 2026-12-12

This file sends one HTTP request and, when it is safe, tries again if the first try
fails for a short-lived reason. Networks and servers fail now and then: a 503 may
vanish a second later, and a 429 means "too busy, wait". Retrying hides these small
problems from the user. The rules are all here: which requests may be retried, how
long to wait, and what to write in the log.

It is a separate file so that client.py stays about FastShip's endpoints, while this
file deals only with the "send, wait, send again" mechanics. That also makes it easy to
test, because the waiting function (`sleep_func`) can be replaced by a fake one.
FastShipClient._request() in client.py calls request_with_retry() below.
"""

from __future__ import annotations

# `logging` is Python's built-in way to write messages about what the program is doing,
# with a level (DEBUG, INFO, WARNING, ERROR). A program can decide later where the
# messages go (screen, file) and which levels to show, without changing this code.
import logging
import random
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

import requests

from .errors import UpstreamTimeout, UpstreamUnavailable

# A logger named after this module. It prints nothing until the program (for example
# cli.configure_logging()) sets up a handler that decides where the text goes.
logger = logging.getLogger(__name__)

# Statuses that usually fix themselves: 429 too many requests, 502/503/504 gateway
# or server trouble.
RETRYABLE_STATUS_CODES = {429, 502, 503, 504}
# Methods that are idempotent: doing them twice has the same effect as once.
RETRYABLE_METHODS = {"GET", "PUT", "DELETE"}
# Total tries including the first one, so at most 2 retries.
MAX_ATTEMPTS = 3
# Base waits in seconds: 0.5 before the second try, 1.0 before the third.
BACKOFF_DELAYS = (0.5, 1.0)


def is_retryable_method(method: str, headers: dict[str, str] | None) -> bool:
    """Decide whether sending this request a second time is safe.

    Called once at the start of request_with_retry(). It does not call anything else
    in this package. It exists because a retry after a lost answer could book the same
    parcel twice. GET, PUT and DELETE are idempotent, which means repeating them gives
    the same result. POST is not, unless the caller sent an `Idempotency-Key` header.
    That header is a unique text, and FastShip uses it to recognise a repeated booking
    and return the first result instead of creating a second parcel.
    """
    upper_method = method.upper()
    if upper_method in RETRYABLE_METHODS:
        return True
    if upper_method == "POST" and headers:
        # Header names are not case sensitive, so we compare them in lower case.
        return any(k.lower() == "idempotency-key" and v for k, v in headers.items())
    return False


def get_retry_after(response: requests.Response) -> float | None:
    """Read the `Retry-After` header and return the seconds to wait, or None.

    Called by request_with_retry() after a retryable status such as 429 or 503.
    Its result goes to compute_backoff_delay(). Retry-After is a header where the
    server says how many seconds to wait. It can also hold a date, which we do not
    handle, so any text that is not a number gives None.
    """
    value = response.headers.get("Retry-After")
    if value is None:
        return None
    try:
        delay = float(value)
    except ValueError:
        return None
    # A negative wait makes no sense, so the smallest allowed value is zero.
    return max(0.0, delay)


def compute_backoff_delay(
    attempt_index: int,
    *,
    retry_after: float | None = None,
    jitter_fn: Callable[[], float] = random.random,
) -> float:
    """Work out how many seconds to sleep before the next try.

    Called by request_with_retry() just before it sleeps. If the server gave a
    Retry-After value, that is used as it is, because the server knows best.
    Otherwise we use exponential backoff: each wait is longer than the one before
    (here 0.5 s, then 1.0 s), so we do not hammer a server that is struggling.
    Jitter adds a small random extra, up to 20 percent. Without it many clients that
    failed together would all retry at the same moment and overload the server again.
    `jitter_fn` returns a number from 0 to 1 and tests can replace it with a fixed one.
    """
    if retry_after is not None:
        return retry_after
    # min() keeps the index inside the tuple if there are more attempts than delays.
    base_delay = BACKOFF_DELAYS[min(attempt_index, len(BACKOFF_DELAYS) - 1)]
    return base_delay + (base_delay * 0.2 * jitter_fn())


def request_with_retry(
    session: requests.Session,
    method: str,
    url: str,
    *,
    timeout: float | tuple[float, float],
    headers: dict[str, str] | None = None,
    request_id: str | None = None,
    sleep_func: Callable[[float], None] = time.sleep,
    **kwargs: Any,
) -> requests.Response:
    """Send the request and retry short-lived failures, logging each attempt.

    Called by FastShipClient._request() in client.py. It calls is_retryable_method(),
    then session.request() for each attempt, and when it must wait it calls
    get_retry_after() and compute_backoff_delay() and then `sleep_func`. It returns the
    last requests.Response, and the caller (_request) checks if it was an error status.
    If the network fails, it raises UpstreamTimeout or UpstreamUnavailable from errors.py.

    `session` is the shared requests.Session that carries the default headers.
    `timeout` is a number or a (connect, read) tuple of seconds. `headers` are extra
    headers for this call, such as Idempotency-Key or X-Request-ID. `request_id` is a
    short id that lets us find all log lines of one operation. `sleep_func` is injected,
    which means it is passed in from outside, so a test can give a fake that does not
    really sleep. `**kwargs` collects any other options, such as `json=` (the body made
    from ShipmentRequest) or `params=` (the query string for list_shipments), and passes
    them on to the session untouched.

    The logs hold the method, path, status, duration and request id only. They never hold
    the Authorization header, the token, or the body, which can contain phone numbers.
    """
    can_retry = is_retryable_method(method, headers)
    # urlparse(...).path keeps only the path part (for example /v1/shipments). We drop
    # the query string and the host, so nothing sensitive can leak into the log.
    path = urlparse(url).path or "/"
    req_id = request_id or "-"
    last_exc: Exception | None = None

    for attempt in range(MAX_ATTEMPTS):
        # perf_counter() is a precise clock for measuring how long something took.
        start_time = time.perf_counter()
        try:
            response = session.request(
                method=method,
                url=url,
                timeout=timeout,
                headers=headers,
                **kwargs,
            )
        except requests.Timeout as exc:
            # The connect or read time limit passed with no answer from the server.
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.warning(
                "attempt=%d method=%s path=%s status=TIMEOUT duration_ms=%.2f request_id=%s",
                attempt + 1,
                method.upper(),
                path,
                elapsed_ms,
                req_id,
            )
            last_exc = exc
            if can_retry and attempt < MAX_ATTEMPTS - 1:
                sleep_func(compute_backoff_delay(attempt))
                continue
            # `raise ... from exc` raises our own error and links the original one as
            # its cause, so the traceback shows both and no detail is lost.
            raise UpstreamTimeout("FastShip request timed out") from exc
        except requests.ConnectionError as exc:
            # The server could not be reached, for example a DNS or network failure.
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.warning(
                "attempt=%d method=%s path=%s status=CONN_ERR duration_ms=%.2f request_id=%s",
                attempt + 1,
                method.upper(),
                path,
                elapsed_ms,
                req_id,
            )
            last_exc = exc
            if can_retry and attempt < MAX_ATTEMPTS - 1:
                sleep_func(compute_backoff_delay(attempt))
                continue
            raise UpstreamUnavailable("Unable to connect to FastShip API") from exc
        except requests.RequestException as exc:
            # Any other requests failure is unexpected, so we do not retry it.
            elapsed_ms = (time.perf_counter() - start_time) * 1000
            logger.error(
                "attempt=%d method=%s path=%s status=REQ_ERR duration_ms=%.2f request_id=%s",
                attempt + 1,
                method.upper(),
                path,
                elapsed_ms,
                req_id,
            )
            raise UpstreamUnavailable(f"Unexpected HTTP failure: {exc}") from exc

        # We got an answer from the server. Log how it went (INFO level, normal event).
        elapsed_ms = (time.perf_counter() - start_time) * 1000
        logger.info(
            "attempt=%d method=%s path=%s status=%d duration_ms=%.2f request_id=%s",
            attempt + 1,
            method.upper(),
            path,
            response.status_code,
            elapsed_ms,
            req_id,
        )

        # Retry only if the status is temporary, the method is safe, and tries remain.
        if (
            response.status_code in RETRYABLE_STATUS_CODES
            and can_retry
            and attempt < MAX_ATTEMPTS - 1
        ):
            delay = compute_backoff_delay(
                attempt, retry_after=get_retry_after(response)
            )
            logger.info(
                "retrying method=%s path=%s after=%.2fs request_id=%s",
                method.upper(),
                path,
                delay,
                req_id,
            )
            sleep_func(delay)
            continue

        # Success, a non-retryable error, or the last attempt. Hand it to the caller.
        return response

    # Normally the loop returns or raises before this line. It is a safety net, and it
    # also keeps mypy happy because every path now ends in a return or a raise.
    raise UpstreamUnavailable("FastShip request failed after retries") from last_exc
