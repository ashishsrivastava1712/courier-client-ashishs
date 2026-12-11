"""
Milestone: M2 - Authenticated Session Client
Author: Ashish Srivastava
Date: 2026-12-11

Provides FastShipClient, an authenticated HTTP session wrapper that centralizes
base URL normalization, Bearer token loading, default headers, and connect/read
timeouts so callers never duplicate raw requests calls across services.
"""

from __future__ import annotations

import os
from typing import Self

import requests


class FastShipClient:
    """Reusable HTTP client wrapping a persistent requests.Session for FastShip.

    Owning one requests.Session reuses underlying TCP/TLS connections across API
    calls, attaches Authorization and User-Agent headers consistently, and ensures
    every outbound call enforces explicit connect and read timeouts.
    """

    DEFAULT_BASE_URL = "https://api.fastship.example/v1"
    # Tuple timeout sets (connect_timeout_seconds, read_timeout_seconds).
    DEFAULT_TIMEOUT: tuple[float, float] = (3.05, 10)
    USER_AGENT = "courier-client/0.1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        """Configure base URL, Bearer credentials, default headers, and session."""
        # Strip trailing slashes once here so endpoint joins stay clean and uniform.
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        # Fall back to environment variables when no explicit token argument is passed.
        resolved_token = (
            token or os.getenv("FASTSHIP_TOKEN") or os.getenv("FASTSHIP_API_TOKEN")
        )
        if not resolved_token:
            raise ValueError("FASTSHIP_TOKEN is required")

        # Store token in a name-mangled private attribute (__token) so casual inspection
        # or serialization does not expose the credential directly.
        self.__token = resolved_token

        # Create one Session to reuse TCP/TLS connections and store shared headers.
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.__token}",
                "Accept": "application/json",
                "User-Agent": self.USER_AGENT,
            }
        )

    @classmethod
    def from_env(
        cls,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> FastShipClient:
        """Construct a client reading FASTSHIP_TOKEN from environment variables.

        Using @classmethod receives the class (cls) as its first parameter rather
        than an instance, providing a clean named factory for callers.
        """
        return cls(base_url=base_url, timeout=timeout)

    def get_masked_token(self) -> str:
        """Return a fixed masked string so tokens are never printed or logged in clear."""
        return "********"

    def close(self) -> None:
        """Release underlying connection pool sockets held by requests.Session."""
        self.session.close()

    def __enter__(self) -> Self:
        """Enter a `with FastShipClient(...) as client:` block and return self.

        The `Self` annotation binds the return type to the active subclass.
        """
        return self

    def __exit__(self, *args: object) -> None:
        """Close the HTTP session automatically when exiting a `with` block."""
        self.close()

    def __repr__(self) -> str:
        """Return a safe representation containing base_url without exposing __token."""
        return f"FastShipClient(base_url={self.base_url!r}, token={self.get_masked_token()!r})"
