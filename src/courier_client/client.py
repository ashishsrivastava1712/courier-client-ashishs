"""
Milestone: M4 - Track a Shipment
Author: Ashish Srivastava
Date: 2026-12-12

Adds `track(awb)` to retrieve live event milestones for a parcel and translate
HTTP 404 responses into `ShipmentNotFound` (`errors.py`) and `Tracking` (`models.py`).
"""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import date
from typing import Any, Self

import requests

from .errors import ShipmentNotFound
from .models import Shipment, ShipmentRequest, Tracking


def _extract_last_event(data: dict[str, Any]) -> str:
    """Resolve human-readable latest tracking event from either `events` or `last_event`."""
    if "events" in data and isinstance(data["events"], list) and data["events"]:
        latest = data["events"][-1]
        if isinstance(latest, dict):
            note = str(latest.get("note", "")).strip()
            location = str(latest.get("location", "")).strip()
            if note and location:
                return f"{note} at {location}"
            return note or location or "No tracking events"
        return str(latest)
    return str(data.get("last_event", "No tracking events"))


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
        """Initialize client session, headers, and explicit connect/read timeout."""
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
        """Factory helper reading FASTSHIP_TOKEN from environment variables."""
        return cls(base_url=base_url, timeout=timeout)

    def get_masked_token(self) -> str:
        """Return masked token indicator safe for terminal printing."""
        return "********"

    def close(self) -> None:
        """Close the underlying requests.Session."""
        self.session.close()

    def __enter__(self) -> Self:
        """Enter context manager block returning self."""
        return self

    def __exit__(self, *args: object) -> None:
        """Ensure requests.Session closes when leaving the `with` block."""
        self.close()

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Send POST /shipments with `ShipmentRequest` JSON and Idempotency-Key."""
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

    def track(self, awb: str) -> Tracking:
        """Fetch GET /shipments/{awb} and map JSON payload into `Tracking` (`models.py`).

        Raises `ShipmentNotFound` (`errors.py`) when FastShip responds HTTP 404.
        """
        response = self.session.get(
            f"{self.base_url}/shipments/{awb}",
            timeout=self.timeout,
        )
        if response.status_code == 404:
            raise ShipmentNotFound(awb)
        response.raise_for_status()
        data = response.json()
        return Tracking(
            awb=data["awb"],
            status=data["status"],
            last_event=_extract_last_event(data),
        )
