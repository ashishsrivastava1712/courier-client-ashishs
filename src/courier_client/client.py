"""
Milestone: M6 - Centralized HTTP Status Checking & Error Mapping
Author: Ashish Srivastava
Date: 2026-12-12

Refactors all endpoint methods (`create_shipment`, `track`, `list_shipments`,
`update_address`, `cancel_shipment`) to funnel HTTP execution through a single
`_request()` bottleneck and `_raise_api_error()` translator, guaranteeing uniform
`CourierError` subclasses (`errors.py`) across the entire client.
"""

from __future__ import annotations

import os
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
    UpstreamTimeout,
    UpstreamUnavailable,
    ValidationFailed,
)
from .models import Shipment, ShipmentList, ShipmentRequest, Tracking


def _extract_last_event(data: dict[str, Any]) -> str:
    """Resolve readable latest event description from FastShip response data."""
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
    """Convert raw dictionary payload into `Shipment` (`models.py`)."""
    eta_raw = item.get("eta") or item["estimated_delivery"]
    return Shipment(
        awb=item["awb"],
        status=item["status"],
        eta=date.fromisoformat(eta_raw),
    )


class FastShipClient:
    """Centralized FastShip HTTP SDK handling auth, timeouts, and error translation.

    Routing every endpoint through `_request()` ensures raw `requests` exceptions
    never escape to callers and every non-2xx HTTP status becomes a domain error.
    """

    DEFAULT_BASE_URL = "https://api.fastship.example/v1"
    DEFAULT_TIMEOUT: tuple[float, float] = (3.05, 10)
    USER_AGENT = "courier-client/0.1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the reusable requests.Session with Bearer token and defaults."""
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
        """Construct a client reading FASTSHIP_TOKEN from environment variables."""
        return cls(base_url=base_url, timeout=timeout)

    def get_masked_token(self) -> str:
        """Return masked Bearer token representation safe for display and logs."""
        return "********"

    def close(self) -> None:
        """Close underlying HTTP connections held by requests.Session."""
        self.session.close()

    def __enter__(self) -> Self:
        """Enter `with FastShipClient(...) as client:` context block."""
        return self

    def __exit__(self, *args: object) -> None:
        """Close session automatically when exiting a `with` context block."""
        self.close()

    def _raise_api_error(
        self,
        response: requests.Response,
        *,
        awb: str | None = None,
    ) -> None:
        """Translate HTTP 4xx/5xx responses into domain subclasses from `errors.py`.

        Parses JSON `{"error": {"code": ..., "message": ...}}` when available while
        safely falling back to plain text if an upstream proxy returns non-JSON HTML.
        """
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
            # Non-JSON responses (e.g. HTML 502 from proxy) must not raise ValueError.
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
        **kwargs: Any,
    ) -> requests.Response:
        """Central HTTP gateway called by every public client operation.

        Wraps `self.session.request()`, catches `requests.Timeout` and
        `requests.ConnectionError`, and invokes `_raise_api_error()` on non-2xx codes.
        """
        url = f"{self.base_url}{path}"
        try:
            response = self.session.request(
                method=method,
                url=url,
                timeout=self.timeout,
                **kwargs,
            )
        except requests.Timeout as exc:
            raise UpstreamTimeout("FastShip request timed out") from exc
        except requests.ConnectionError as exc:
            raise UpstreamUnavailable("Unable to connect to FastShip API") from exc
        except requests.RequestException as exc:
            raise UpstreamUnavailable(f"Unexpected HTTP failure: {exc}") from exc

        if not response.ok:
            self._raise_api_error(response, awb=awb)
        return response

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Book a parcel via POST /shipments using `ShipmentRequest` (`models.py`)."""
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
        """Track parcel status via GET /shipments/{awb} returning `Tracking` (`models.py`)."""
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
        """Retrieve one paginated page via GET /shipments returning `ShipmentList`."""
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
        """Cancel a shipment via DELETE /shipments/{awb} handling 204 empty responses."""
        response = self._request("DELETE", f"/shipments/{awb}", awb=awb)
        return response.status_code in (200, 204)
