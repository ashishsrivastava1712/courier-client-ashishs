"""
Milestone: M3 - Create a Shipment (POST with JSON and Idempotency-Key)
Author: Ashish Srivastava
Date: 2026-12-12

Extends FastShipClient with typed shipment booking (`create_shipment`) using
`ShipmentRequest` and `Shipment` from `models.py`.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import date
from typing import Self

import requests

from .models import Shipment, ShipmentRequest


class FastShipClient:
    """Reusable authenticated HTTP client for the FastShip API."""

    DEFAULT_BASE_URL = "https://api.fastship.example/v1"
    DEFAULT_TIMEOUT: tuple[float, float] = (3.05, 10)
    USER_AGENT = "courier-client/0.1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the reusable requests.Session with Bearer auth and defaults."""
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

        resolved_token = (
            token or os.getenv("FASTSHIP_TOKEN") or os.getenv("FASTSHIP_API_TOKEN")
        )
        if not resolved_token:
            raise ValueError("FASTSHIP_TOKEN is required")

        self.__token = resolved_token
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
        """Build a FastShipClient loading FASTSHIP_TOKEN from environment variables."""
        return cls(base_url=base_url, timeout=timeout)

    def get_masked_token(self) -> str:
        """Return masked credentials so raw tokens are never logged or printed."""
        return "********"

    def close(self) -> None:
        """Close the underlying requests.Session connection pool."""
        self.session.close()

    def __enter__(self) -> Self:
        """Enter the context manager and return this FastShipClient instance."""
        return self

    def __exit__(self, *args: object) -> None:
        """Close session resources cleanly on exit from a `with` statement."""
        self.close()

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Book a new shipment via POST /shipments using `ShipmentRequest` (`models.py`).

        `asdict(request)` converts the dataclass into a plain dictionary, and
        converting `cod_amount` to `str` ensures exact decimal JSON serialization.
        Attaches `Idempotency-Key` so retries never create duplicate parcels.
        """
        payload = asdict(request)
        payload["cod_amount"] = str(request.cod_amount)

        response = self.session.post(
            f"{self.base_url}/shipments",
            json=payload,
            headers={"Idempotency-Key": idempotency_key},
            timeout=self.timeout,
        )
        response.raise_for_status()
        if response.status_code != 201:
            raise requests.HTTPError(
                f"Expected HTTP 201, received {response.status_code}",
                response=response,
            )

        data = response.json()
        eta_raw = data.get("eta") or data["estimated_delivery"]
        return Shipment(
            awb=data["awb"],
            status=data["status"],
            eta=date.fromisoformat(eta_raw),
        )
