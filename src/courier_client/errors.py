"""
Milestone: M6 - Centralized FastShip Exception Hierarchy
Author: Ashish Srivastava
Date: 2026-12-12

This file lists every error that our client can raise. FastShip reports problems with
HTTP status codes such as 404 or 429, and the `requests` library reports network
problems with its own exceptions. Callers should not have to know about either.
Here we give each problem a clear Python name, and all of them share one parent class,
CourierError. A caller can write `except CourierError` to catch everything from us.

It is a separate file so that client.py, retry.py and cli.py can all raise and catch
the same classes, and so that users can import them from the package directly.
client._raise_api_error() turns HTTP status codes into these classes, and
retry.request_with_retry() turns network failures into them.
"""

from typing import Any


class CourierError(Exception):
    """Parent of every error raised by this package.

    Subclassing Exception makes it usable with `raise` and `except`. It is the base
    class so that one `except CourierError` in cli.main() covers every case below.
    It also carries extra facts about the failure for logging and decisions.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: Any = None,
    ) -> None:
        """Store the message plus the extra facts about the failure.

        The sub classes below call this through super().__init__(). The bare `*` in
        the signature means status_code, code and details must be given by name.
        status_code is the HTTP number (for example 404). code is the short text the
        API puts in its error JSON (for example NOT_FOUND). details is any extra JSON.
        """
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequest(CourierError):
    """HTTP 400: the request was malformed.

    Raised by client._raise_api_error(). It is also the fallback for any other 4xx
    status that has no special class of its own.
    """


class AuthenticationError(CourierError):
    """HTTP 401 or 403: the Bearer token is missing, wrong or no longer allowed.

    Raised by client._raise_api_error(). The fix is on the user side: check the token.
    """


class ShipmentNotFound(CourierError):
    """HTTP 404: no shipment exists for the given AWB number.

    Raised by client._raise_api_error() when track() or cancel_shipment() hits a 404.
    """

    def __init__(
        self,
        awb_or_message: str,
        *,
        status_code: int | None = 404,
        code: str | None = "NOT_FOUND",
        details: Any = None,
    ) -> None:
        """Build a friendly message and remember the AWB.

        client._raise_api_error() may pass either a bare AWB such as "AWB123" or a
        full sentence from the server. Both are accepted here, so the code that raises
        this error stays short. The defaults 404 and NOT_FOUND save the caller typing.
        """
        # An AWB has no spaces, so we turn it into "AWB <id> not found".
        # Anything with a space is already a sentence, so we keep it unchanged.
        msg = (
            f"AWB {awb_or_message} not found"
            if awb_or_message and " " not in awb_or_message
            else awb_or_message
        )
        self.awb = awb_or_message
        super().__init__(msg, status_code=status_code, code=code, details=details)


class ConflictError(CourierError):
    """HTTP 409: the parcel is in a state that does not allow this action.

    Raised by client._raise_api_error(). CancellationNotAllowed is a more exact child.
    """


class CancellationNotAllowed(ConflictError):
    """HTTP 409 for cancel: the parcel can no longer be cancelled.

    Example: the courier already picked it up (code ALREADY_PICKED_UP). It inherits
    from ConflictError, so `except ConflictError` catches it too.
    """


class ValidationFailed(CourierError):
    """HTTP 422: the JSON was well formed but a field value was rejected.

    Example: a bad pincode inside ShipmentRequest. Raised by client._raise_api_error().
    """


class RateLimited(CourierError):
    """HTTP 429: we sent too many requests and FastShip told us to slow down.

    It is raised only after retry.request_with_retry() has used up all its attempts.
    """

    def __init__(
        self,
        message: str,
        retry_after: float | None = None,
        *,
        status_code: int | None = 429,
        code: str | None = "RATE_LIMITED",
        details: Any = None,
    ) -> None:
        """Keep the Retry-After wait time next to the normal error facts.

        Retry-After is a response header in which the server says how many seconds to
        wait before trying again. Callers can read `retry_after` to decide when to
        retry. It is None when the server did not send the header.
        """
        super().__init__(message, status_code=status_code, code=code, details=details)
        self.retry_after = retry_after


class ServerError(CourierError):
    """HTTP 5xx: FastShip itself failed.

    Raised by client._raise_api_error() for status 500 and above, once any retries
    for 502, 503 and 504 are used up.
    """


class UpstreamTimeout(CourierError):
    """The connect or read timeout ran out before FastShip answered.

    Raised by retry.request_with_retry() when requests raises requests.Timeout.
    "Upstream" means the remote server we depend on.
    """


class UpstreamUnavailable(CourierError):
    """We could not reach FastShip at all, for example a DNS or connection failure.

    Raised by retry.request_with_retry() for requests.ConnectionError and for other
    unexpected requests errors.
    """
