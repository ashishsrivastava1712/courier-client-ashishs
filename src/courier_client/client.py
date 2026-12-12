"""
Milestone: M8 - Lazy Pagination Iterator
Author: Ashish Srivastava
Date: 2026-12-12

Connects `FastShipClient._request()` to `request_with_retry()` (`retry.py`) so every
outbound call automatically benefits from bounded retries, Retry-After handling,
and injectable `sleep_func` support without duplicating retry loops per endpoint.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Iterator
from dataclasses import asdict
from datetime import date
from typing import Any, Self

import requests

from .errors import (
    AuthenticationError,
    BadRequest,
    CancellationNotAllowed,
    ConflictError,
    RateLimited,
    ServerError,
    ShipmentNotFound,
    ValidationFailed,
)
from .models import Shipment, ShipmentList, ShipmentRequest, Tracking
from .retry import request_with_retry


def _extract_last_event(data: dict[str, Any]) -> str:
    """Resolve readable latest tracking event from response JSON."""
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
    """Parse one FastShip shipment dictionary into `Shipment` (`models.py`)."""
    eta_raw = item.get("eta") or item["estimated_delivery"]
    return Shipment(
        awb=item["awb"],
        status=item["status"],
        eta=date.fromisoformat(eta_raw),
    )


class FastShipClient:
    """Resilient authenticated HTTP client for FastShip operations.

    All public API methods call `_request()`, which delegates network retries to
    `request_with_retry()` (`retry.py`) and translates non-2xx responses via
    `_raise_api_error()` into subclasses of `CourierError` (`errors.py`).
    """

    DEFAULT_BASE_URL = "https://api.fastship.example/v1"
    DEFAULT_TIMEOUT: tuple[float, float] = (3.05, 10)
    USER_AGENT = "courier-client/0.1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
        sleep_func: Callable[[float], None] = time.sleep,
    ) -> None:
        """Initialize client session, headers, timeout, and injectable sleep handler."""
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.sleep_func = sleep_func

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
        sleep_func: Callable[[float], None] = time.sleep,
    ) -> FastShipClient:
        """Factory helper reading FASTSHIP_TOKEN from environment variables."""
        return cls(base_url=base_url, timeout=timeout, sleep_func=sleep_func)

    def get_masked_token(self) -> str:
        """Return fixed masked token text safe for printing and logging."""
        return "********"

    def close(self) -> None:
        """Close the reusable requests.Session connection pool."""
        self.session.close()

    def __enter__(self) -> Self:
        """Enter context manager block and return client instance."""
        return self

    def __exit__(self, *args: object) -> None:
        """Release HTTP session connections on exit from `with` block."""
        self.close()

    def _raise_api_error(
        self,
        response: requests.Response,
        *,
        awb: str | None = None,
    ) -> None:
        """Map non-2xx HTTP responses into typed exceptions in `errors.py`."""
        status_code = response.status_code
        error_code: str | None = None
        message = f"FastShip API error (HTTP {status_code})"
        details: Any = None

        try:
            payload = response.json()
            if isinstance(payload, dict):
                err_obj = payload.get("error")
                if isinstance(err_obj, dict):
                    error_code = err_obj.get("code")
                    message = str(err_obj.get("message") or message)
                    details = err_obj.get("details")
                else:
                    message = str(
                        payload.get("message") or payload.get("detail") or message
                    )
                    details = payload.get("details")
        except ValueError:
            body_text = (response.text or "").strip()
            if body_text:
                message = body_text[:200]

        if status_code == 400:
            raise BadRequest(message, status_code=400, code=error_code, details=details)
        if status_code in (401, 403):
            raise AuthenticationError(
                message, status_code=status_code, code=error_code, details=details
            )
        if status_code == 404:
            if awb and message.startswith("FastShip API error"):
                raise ShipmentNotFound(awb, status_code=404, code=error_code)
            raise ShipmentNotFound(message, status_code=404, code=error_code)
        if status_code == 409:
            if error_code == "ALREADY_PICKED_UP" or "picked up" in message.lower():
                raise CancellationNotAllowed(
                    message, status_code=409, code=error_code, details=details
                )
            raise ConflictError(
                message, status_code=409, code=error_code, details=details
            )
        if status_code == 422:
            raise ValidationFailed(
                message, status_code=422, code=error_code, details=details
            )
        if status_code == 429:
            retry_raw = response.headers.get("Retry-After")
            retry_after: float | None = None
            if retry_raw is not None:
                try:
                    retry_after = max(0.0, float(retry_raw))
                except ValueError:
                    retry_after = None
            raise RateLimited(
                message,
                retry_after=retry_after,
                status_code=429,
                code=error_code or "RATE_LIMITED",
                details=details,
            )
        if status_code >= 500:
            raise ServerError(
                message, status_code=status_code, code=error_code, details=details
            )
        raise BadRequest(
            message, status_code=status_code, code=error_code, details=details
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        awb: str | None = None,
        headers: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> requests.Response:
        """Send one resilient HTTP call via `request_with_retry()` (`retry.py`)."""
        url = f"{self.base_url}{path}"
        response = request_with_retry(
            self.session,
            method,
            url,
            timeout=self.timeout,
            headers=headers,
            sleep_func=self.sleep_func,
            **kwargs,
        )
        if not response.ok:
            self._raise_api_error(response, awb=awb)
        return response

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Book a shipment via POST /shipments using `ShipmentRequest` (`models.py`)."""
        payload = asdict(request)
        payload["cod_amount"] = str(request.cod_amount)
        response = self._request(
            "POST",
            "/shipments",
            json=payload,
            headers={"Idempotency-Key": idempotency_key},
        )
        return _parse_shipment(response.json())

    def track(self, awb: str) -> Tracking:
        """Fetch live status via GET /shipments/{awb} returning `Tracking` (`models.py`)."""
        response = self._request("GET", f"/shipments/{awb}", awb=awb)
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
        """Fetch one page via GET /shipments returning `ShipmentList` (`models.py`)."""
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if status is not None:
            params["status"] = status
        response = self._request("GET", "/shipments", params=params)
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
        """Cancel a shipment via DELETE /shipments/{awb}."""
        response = self._request("DELETE", f"/shipments/{awb}", awb=awb)
        return response.status_code in (200, 204)

    def iter_shipments(
        self,
        status: str | None = None,
        page_size: int = 100,
    ) -> Iterator[Shipment]:
        """Lazily yield `Shipment` objects across all API pages using constant memory.

        Using Python's `yield` keyword turns this method into a generator: instead of
        fetching 50,000 rows into RAM upfront, it calls `list_shipments()` one page
        at a time as the caller consumes items, stopping when `next_page` is None
        or no more items remain within `total`.
        """
        page = 1
        seen_count = 0

        while True:
            result = self.list_shipments(status=status, page=page, page_size=page_size)
            if not result.shipments:
                break

            # `yield from` delegates item-by-item emission from each fetched page.
            yield from result.shipments

            seen_count += len(result.shipments)
            if result.next_page is not None:
                page = result.next_page
                continue
            if len(result.shipments) < page_size or seen_count >= result.total:
                break
            page += 1
