"""
Milestone: M9 - Request Correlation, Safe Logging, and Complete FastShip SDK
Author: Ashish Srivastava
Date: 2026-12-12

This is the main file of the package. It holds FastShipClient, the class a developer
uses to book a parcel, track it, list parcels and cancel one, without writing any raw
HTTP code. The class keeps one logged-in connection, builds the URLs, sends the JSON,
and turns the JSON answers into the typed classes from models.py. It also turns HTTP
errors into the exceptions from errors.py.

It is a separate file so that the rest of the work stays in its own place: models.py
describes the data, errors.py lists the errors, retry.py handles retrying, and cli.py
handles the terminal. This file joins them together. The call chain for any endpoint is
public method (track, create_shipment, ...) -> _request() -> request_with_retry() in
retry.py -> requests.Session.request(). On a bad status, _request() then calls
_raise_api_error().
"""

from __future__ import annotations

import os
import time
import uuid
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
    """Turn the tracking JSON into one readable line about the newest event.

    Called by FastShipClient.track(), which passes the parsed JSON of
    GET /shipments/{awb}. It calls nothing else in this package. The server may send a
    list called `events` (oldest first) or a simple `last_event` text, so this helper
    hides that difference. The text becomes Tracking.last_event in models.py.
    """
    if "events" in data and isinstance(data["events"], list) and data["events"]:
        # The last item of the list is the newest event.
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
    """Convert one JSON object from FastShip into a Shipment (see models.py).

    Called by create_shipment() for the single booked parcel, and by list_shipments()
    for every item on a page. It calls date.fromisoformat(), which reads text like
    "2026-12-20" and gives a real date object. The ETA key may be named `eta` or
    `estimated_delivery`, so both are accepted.
    """
    eta_raw = item.get("eta") or item["estimated_delivery"]
    return Shipment(
        awb=item["awb"],
        status=item["status"],
        eta=date.fromisoformat(eta_raw),
    )


class FastShipClient:
    """The one object that talks to the FastShip courier API.

    It exists so that callers never repeat the URL, the login header, the timeouts or
    the error handling. It owns one requests.Session. A Session is a reusable
    connection object. It keeps the connection to the server open between calls, which
    is faster, and it applies the same default headers to every request.

    Typical use: `with FastShipClient.from_env() as client: client.track("AWB1")`.
    """

    DEFAULT_BASE_URL = "https://api.fastship.example/v1"
    # A tuple is (connect timeout, read timeout) in seconds. The first is the time
    # allowed to open the connection and the second is the time allowed to wait for data.
    DEFAULT_TIMEOUT: tuple[float, float] = (3.05, 10)
    USER_AGENT = "courier-client/0.1.0"

    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        token: str | None = None,
        timeout: float | tuple[float, float] = DEFAULT_TIMEOUT,
        sleep_func: Callable[[float], None] = time.sleep,
    ) -> None:
        """Set up the settings, find the token and build the shared session.

        Called by the user directly, or by from_env(). It calls os.getenv() and
        requests.Session(). It exists so that a client is ready to use right after it is
        created, with the login header already in place. `sleep_func` is the function
        used to wait between retries. It is injected, which means the caller can pass
        it in. By default it is the real time.sleep, and tests pass a fake one that
        returns at once, so they stay fast. It is stored and later handed to
        request_with_retry() by _request().
        """
        # rstrip("/") removes a trailing slash, so base_url + "/shipments" has one slash.
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.sleep_func = sleep_func

        # An explicit token wins. Otherwise we read the FASTSHIP_TOKEN environment
        # variable, and then the older name FASTSHIP_API_TOKEN as a fallback.
        resolved_token = (
            token or os.getenv("FASTSHIP_TOKEN") or os.getenv("FASTSHIP_API_TOKEN")
        )
        if not resolved_token:
            # Fail early with a clear message instead of a confusing 401 later.
            raise ValueError("FASTSHIP_TOKEN is required")

        # A name that starts with two underscores is name-mangled: Python stores it as
        # _FastShipClient__token. This is not real security, but it stops the secret
        # from showing up by accident in dir(), vars() or a casual attribute lookup.
        self.__token = resolved_token

        # The session keeps connections alive and applies these headers to every call.
        # Headers are extra key-value lines sent before the body of an HTTP request.
        self.session = requests.Session()
        self.session.headers.update(
            {
                # Bearer means "whoever holds this token is allowed in".
                "Authorization": f"Bearer {self.__token}",
                # Accept tells the server we want a JSON answer.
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
        """Build a client whose token comes from the environment.

        Called by cli.main() and by the tests. It calls the normal constructor
        __init__() without a token, so the constructor reads FASTSHIP_TOKEN itself.
        A classmethod receives the class (`cls`) instead of an object (`self`), so it
        can create a new object. It gives a named, readable way to say "use the
        environment". Secrets stay out of the source code this way.
        """
        return cls(base_url=base_url, timeout=timeout, sleep_func=sleep_func)

    def get_masked_token(self) -> str:
        """Return stars instead of the real token.

        Called by __repr__(), by tests and by the manual script test_m2.py. It exists
        so that anything that wants to show the token can show this safe text instead.
        """
        return "********"

    def close(self) -> None:
        """Close the session and release its open network connections.

        Called by __exit__() at the end of a `with` block, or by the user directly.
        It calls requests.Session.close().
        """
        self.session.close()

    def __enter__(self) -> Self:
        """Start of a `with` block: give back the client itself.

        Python calls this when it enters `with FastShipClient(...) as client:`. The
        object returned here becomes the name after `as`. `Self` in the annotation
        means "the same class as this object".
        """
        return self

    def __exit__(self, *args: object) -> None:
        """End of a `with` block: close the session, even after an error.

        Python calls this automatically when the block ends, whether it ended normally
        or with an exception. It calls close(). `*args` takes the exception details
        that Python passes in, which we do not need. Returning None lets any exception
        continue to the caller.
        """
        self.close()

    def __repr__(self) -> str:
        """Return the text shown by print(client) and in debuggers and logs.

        repr is the developer-friendly text form of an object. The default one would be
        fine here, but we write our own to make sure it uses get_masked_token() and so
        can never print the secret.
        """
        return f"FastShipClient(base_url={self.base_url!r}, token={self.get_masked_token()!r})"

    def _raise_api_error(
        self,
        response: requests.Response,
        *,
        awb: str | None = None,
    ) -> None:
        """Turn a bad HTTP response into the matching exception from errors.py.

        Called only by _request(), and only when the final response is not a success.
        It always raises, so it never returns normally. It exists so that callers can
        catch names like ShipmentNotFound and never look at status numbers. `awb` is
        passed by track() and cancel_shipment() so a 404 can name the missing parcel.

        FastShip normally sends an error body like
        {"error": {"code": "...", "message": "...", "details": ...}}. We read it
        carefully, because a proxy might send an HTML page or plain text instead.
        """
        status_code = response.status_code
        error_code: str | None = None
        # A default message, used if the body has nothing useful.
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
                    # Some answers use flat keys like {"message": ...} or {"detail": ...}.
                    message = str(
                        payload.get("message") or payload.get("detail") or message
                    )
                    details = payload.get("details")
        except ValueError:
            # response.json() raises ValueError when the body is not JSON. We then use
            # the first 200 characters of the plain text so the error stays short.
            body_text = (response.text or "").strip()
            if body_text:
                message = body_text[:200]

        # Now choose the exception class from the status code.
        if status_code == 400:
            raise BadRequest(message, status_code=400, code=error_code, details=details)
        if status_code in (401, 403):
            raise AuthenticationError(
                message, status_code=status_code, code=error_code, details=details
            )
        if status_code == 404:
            # If the server gave no message of its own, show "AWB <id> not found".
            if awb and message.startswith("FastShip API error"):
                raise ShipmentNotFound(awb, status_code=404, code=error_code)
            raise ShipmentNotFound(message, status_code=404, code=error_code)
        if status_code == 409:
            # 409 means the parcel state blocks the action. Already picked up is special.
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
            # Retry-After is a header that tells us how many seconds to wait. We keep
            # it on the exception so the caller can decide what to do.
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
        # Any other unexpected status, such as 405 or 418, is treated as a bad request.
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
        """Send one HTTP call for a public method and check the result.

        Called by create_shipment(), track(), list_shipments() and cancel_shipment().
        It calls request_with_retry() in retry.py, and afterwards _raise_api_error() if
        the status is not a success. It exists so that URL building, request ids,
        retries and error translation live in one place instead of four.

        `method` is the HTTP verb, `path` is the part after base_url (such as
        /shipments), and `awb` is only used for a nicer 404 message. `headers` are extra
        headers for this call (for example Idempotency-Key). `**kwargs` can carry
        `json=` (the request body) or `params=` (the query string), passed on as they are.
        """
        # A short random id, sent as the X-Request-ID header and written in every log
        # line. If FastShip support asks about a call, this id finds it quickly.
        request_id = f"req-{uuid.uuid4().hex[:8]}"
        merged_headers = dict(headers) if headers else {}
        # setdefault adds the header only if the caller did not already set it.
        merged_headers.setdefault("X-Request-ID", request_id)

        url = f"{self.base_url}{path}"
        response = request_with_retry(
            self.session,
            method,
            url,
            timeout=self.timeout,
            headers=merged_headers,
            request_id=request_id,
            sleep_func=self.sleep_func,
            **kwargs,
        )
        # response.ok is True for status codes below 400.
        if not response.ok:
            self._raise_api_error(response, awb=awb)
        return response

    def create_shipment(
        self,
        request: ShipmentRequest,
        idempotency_key: str,
    ) -> Shipment:
        """Book a new parcel with POST /shipments and return it as a Shipment.

        Called by the user. It calls _request(), then _parse_shipment() on the answer.
        The request body is a ShipmentRequest from models.py (order_id, consignee,
        phone, pincode, weight_g, cod_amount). The answer is the JSON of the booked
        parcel, which becomes a Shipment (awb, status, eta).

        `idempotency_key` is a unique text chosen by the caller for this booking. It is
        sent as the Idempotency-Key header. If a retry sends the same key again, FastShip
        sees it is the same booking and does not create a second parcel. That is what
        makes retrying a POST safe in request_with_retry().
        """
        # asdict() is a dataclasses helper that turns the dataclass into a plain
        # dictionary of its fields, ready to become JSON.
        payload = asdict(request)
        # JSON has no Decimal type, and a float would lose exactness. So we send the
        # amount as a string like "499.50".
        payload["cod_amount"] = str(request.cod_amount)
        response = self._request(
            "POST",
            "/shipments",
            json=payload,
            headers={"Idempotency-Key": idempotency_key},
        )
        return _parse_shipment(response.json())

    def track(self, awb: str) -> Tracking:
        """Get the current status of one parcel with GET /shipments/{awb}.

        Called by the user and by cli.main() for `courier track`. It calls _request()
        and then _extract_last_event(). There is no request body, because the AWB is in
        the URL. The answer JSON becomes a Tracking (awb, status, last_event).
        """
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
        """Get one page of parcels with GET /shipments.

        Called by the user and by iter_shipments(). It calls _request() and then
        _parse_shipment() for every item. The query parameters are `page`, `page_size`
        and an optional `status` filter. The answer becomes a ShipmentList from
        models.py, which holds the shipments plus paging details such as next_page.
        """
        # `params` becomes the query string, for example ?page=1&page_size=20.
        params: dict[str, Any] = {"page": page, "page_size": page_size}
        if status is not None:
            params["status"] = status
        response = self._request("GET", "/shipments", params=params)
        data = response.json()
        # The list may be under the key `items` or `shipments`, so we accept both.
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

    def iter_shipments(
        self,
        status: str | None = None,
        page_size: int = 100,
    ) -> Iterator[Shipment]:
        """Walk through all pages and hand out Shipment objects one at a time.

        Called by the user and by cli.main() for `courier list`. It calls
        list_shipments() once per page. The `yield` keyword makes this function a
        generator: it pauses after each value and continues when the caller asks for
        the next one. That is lazy pagination. A page is fetched only when needed, and
        we never hold all pages in memory.
        """
        page = 1
        seen_count = 0

        while True:
            result = self.list_shipments(status=status, page=page, page_size=page_size)
            if not result.shipments:
                break

            # `yield from` hands out every item of the page one by one, then goes on.
            yield from result.shipments

            seen_count += len(result.shipments)
            # Prefer the server's next_page. Otherwise decide by counting.
            if result.next_page is not None:
                page = result.next_page
                continue
            # A short page or having seen everything means this was the last page.
            if len(result.shipments) < page_size or seen_count >= result.total:
                break
            page += 1

    def cancel_shipment(self, awb: str) -> bool:
        """Cancel a parcel with DELETE /shipments/{awb}.

        Called by the user and by cli.main() for `courier cancel`. It calls _request().
        There is no request body. On success FastShip answers 200 or 204. 204 means
        "done, and the body is empty", so we never call .json() here. It returns True
        for those codes. Failures are raised by _raise_api_error() instead, for example
        CancellationNotAllowed when the parcel was already picked up.
        """
        response = self._request("DELETE", f"/shipments/{awb}", awb=awb)
        return response.status_code in (200, 204)
