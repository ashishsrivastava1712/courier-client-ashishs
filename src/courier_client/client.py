"""
Milestone: M5 - List and Cancel Shipments
Author: Ashish Srivastava
Date: 2026-12-12

Expands FastShipClient to support all four FastShip REST operations:
create (`POST /shipments`), track (`GET /shipments/{awb}`), list (`GET /shipments`),
and cancel (`DELETE /shipments/{awb}`).
"""

from __future__ import annotations

import os
from dataclasses import asdict
from datetime import date
from typing import Any, Self

import requests

from .errors import ShipmentNotFound
from .models import Shipment, ShipmentList, ShipmentRequest, Tracking


def _extract_last_event(data: dict[str, Any]) -> str:
    """Resolve human-readable latest tracking text from events array or last_event."""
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


def _parse_shipment(item: dict[str, Any]) -> Shipment:
    """Convert raw API JSON shipment object into `Shipment` (`models.py`)."""
    eta_raw = item.get("eta") or item["estimated_delivery"]
    return Shipment(
        awb=item["awb"],
        status=item["status"],
        eta=date.fromisoformat(eta_raw),
    )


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
        """Configure base URL, Bearer authentication, headers, and timeouts."""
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
        """Create a client using FASTSHIP_TOKEN from environment variables."""
        return cls(base_url=base_url, timeout=timeout)

    def get_masked_token(self) -> str:
        """Return a fixed masked string for safe logging."""
        return "********"

    def close(self) -> None:
        """Close the underlying requests.Session."""
        self.session.close()

    def __enter__(self) -> Self:
        """Support `with FastShipClient(...) as client:` context manager protocol."""
        return self

    def __exit__(self, *args: object) -> None:
        """Close the HTTP session when exiting a `with` statement."""
        self.close()

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Book a parcel via POST /shipments using `ShipmentRequest` (`models.py`)."""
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
        return _parse_shipment(response.json())

    def track(self, awb: str) -> Tracking:
        """Fetch live status via GET /shipments/{awb} returning `Tracking` (`models.py`)."""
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

    def list_shipments(
        self,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> ShipmentList:
        """Retrieve one paginated page via GET /shipments returning `ShipmentList`."""
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if status is not None:
            params["status"] = status

        response = self.session.get(
            f"{self.base_url}/shipments",
            params=params,
            timeout=self.timeout,
        )
        response.raise_for_status()
        data = response.json()
        raw_items = data.get("items")
        if raw_items is None:
            raw_items = data.get("shipments", [])
        shipments = [_parse_shipment(item) for item in raw_items]
        return ShipmentList(
            shipments=shipments,
            page=data.get("page", page),
            page_size=data.get("page_size", page_size),
            total=data.get("total", len(shipments)),
            next_page=data.get("next_page"),
        )

    def cancel_shipment(self, awb: str) -> bool:
        """Cancel a parcel via DELETE /shipments/{awb}, safely handling 204 empty body."""
        response = self.session.delete(
            f"{self.base_url}/shipments/{awb}",
            timeout=self.timeout,
        )
        if response.status_code == 404:
            raise ShipmentNotFound(awb)
        response.raise_for_status()
        # HTTP 204 No Content has no JSON body; return True instead of calling .json().
        return response.status_code in (200, 204)
