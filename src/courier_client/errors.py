"""
Milestone: M6 - Centralized FastShip Exception Hierarchy
Author: Ashish Srivastava
Date: 2026-12-12

Translates raw HTTP status codes and requests transport failures into a single
domain exception hierarchy rooted at CourierError. Centralizing these classes
guarantees callers catch CourierError subclasses instead of inspecting raw HTTP
status codes or requests.RequestException internals.
"""

from typing import Any


class CourierError(Exception):
    """Base exception for all FastShip client, HTTP, and transport failures.

    Capturing optional HTTP status_code, machine-readable API error code, and
    parsed JSON details lets callers log or handle errors uniformly.
    """

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
        details: Any = None,
    ) -> None:
        """Initialize error context attributes alongside the base Exception message."""
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.details = details


class BadRequest(CourierError):
    """Raised for HTTP 400 malformed or syntactically invalid API requests."""


class AuthenticationError(CourierError):
    """Raised for HTTP 401/403 when the Bearer token is missing, invalid, or revoked."""


class ShipmentNotFound(CourierError):
    """Raised for HTTP 404 when the requested shipment AWB does not exist."""

    def __init__(
        self,
        awb_or_message: str,
        *,
        status_code: int | None = 404,
        code: str | None = "NOT_FOUND",
        details: Any = None,
    ) -> None:
        """Format AWB identifiers cleanly while preserving custom server messages."""
        # Prefix raw AWB tokens (no spaces) into standard "AWB <id> not found" phrasing.
        msg = (
            f"AWB {awb_or_message} not found"
            if awb_or_message and " " not in awb_or_message
            else awb_or_message
        )
        self.awb = awb_or_message
        super().__init__(msg, status_code=status_code, code=code, details=details)


class ConflictError(CourierError):
    """Raised for HTTP 409 when shipment lifecycle state blocks the operation."""


class CancellationNotAllowed(ConflictError):
    """Raised for HTTP 409 when cancellation is rejected (e.g. ALREADY_PICKED_UP)."""


class ValidationFailed(CourierError):
    """Raised for HTTP 422 when FastShip rejects request body field values."""


class RateLimited(CourierError):
    """Raised for HTTP 429 when upstream throttling occurs after retry budget ends."""

    def __init__(
        self,
        message: str,
        retry_after: float | None = None,
        *,
        status_code: int | None = 429,
        code: str | None = "RATE_LIMITED",
        details: Any = None,
    ) -> None:
        """Attach parsed Retry-After duration in seconds alongside the error message."""
        super().__init__(message, status_code=status_code, code=code, details=details)
        self.retry_after = retry_after


class ServerError(CourierError):
    """Raised for HTTP 500, 502, 503, and 504 upstream server failures."""


class UpstreamTimeout(CourierError):
    """Raised when connect or read timeouts expire on requests.Timeout."""


class UpstreamUnavailable(CourierError):
    """Raised when TCP/DNS connection errors prevent reaching FastShip."""
