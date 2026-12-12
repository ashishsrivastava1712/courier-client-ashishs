# Courier Partner Integration Client

A reusable, strongly typed Python client library and CLI tool built for reliable integration with the FastShip courier API.

The client centralizes Bearer token authentication, reusable HTTP connection pooling (`requests.Session`), explicit connect/read timeouts, idempotent shipment booking, centralized HTTP error mapping, exponential backoff retries, lazy pagination, and an operations command-line tool (`courier`).

## 1. Project Overview

### Implemented Features (M1–M9)

- **Reusable Authenticated Session Client (`FastShipClient`)**: Owns a single `requests.Session` with connection reuse, `Authorization: Bearer <token>`, `Accept: application/json`, custom `User-Agent`, masked secret output (`get_masked_token()`), context-manager cleanup (`__enter__`/`__exit__`), and separate `(3.05, 10)` connect/read timeouts.
- **Typed Domain Models (`models.py`)**: Clean `@dataclass` models (`ShipmentRequest`, `Shipment`, `Tracking`, `ShipmentList`) converting raw JSON payloads at the network boundary.
- **Core FastShip API Operations (`client.py`)**:
  - `create_shipment(request, idempotency_key)` -> `POST /v1/shipments` (`201 Created`)
  - `track(awb)` -> `GET /v1/shipments/{awb}` (`200 OK`)
  - `list_shipments(status, page, page_size)` -> `GET /v1/shipments` (`200 OK`)
  - `iter_shipments(status, page_size)` -> lazy `yield from` generator across `next_page`
  - `cancel_shipment(awb)` -> `DELETE /v1/shipments/{awb}` (`204 No Content`)
- **Centralized Error Hierarchy (`errors.py`)**: Translates 4xx/5xx HTTP statuses and transport errors (`Timeout`, `ConnectionError`, non-JSON HTML error pages) into domain exceptions derived from `CourierError`.
- **Resilient Backoff Retries (`retry.py`)**: Up to `3` attempts (`0.5s`, `1.0s` + up to `20%` jitter), honoring `Retry-After`, never retrying `4xx` except `429`, retrying `POST` only when `Idempotency-Key` is provided, and accepting an injectable `sleep_func`.
- **Operations CLI & Safe Logging (`cli.py`)**: Installed `courier` CLI (`track`, `cancel`, `list --status`) logging `method`, `path`, `status`, `duration_ms`, and `request_id` without exposing tokens or phone numbers.

## 2. Folder Structure & Architecture

```text
courier-client-ashishs/
├── .env.example
├── .gitignore
├── m1_explore_http.py
├── pyproject.toml
├── README.md
├── requirements-dev.txt
├── src/
│   └── courier_client/
│       ├── __init__.py
│       ├── cli.py
│       ├── client.py
│       ├── errors.py
│       ├── models.py
│       └── retry.py
└── tests/
    ├── __init__.py
    ├── test_client.py
    └── test_m2.py
```

### Module Responsibilities

| File | Responsibility |
|---|---|
| `m1_explore_http.py` | M1 exploration script demonstrating plain `requests` status codes, headers, and JSON serialization. |
| `src/courier_client/models.py` | Typed `@dataclass` request/response schemas (`ShipmentRequest`, `Shipment`, `Tracking`, `ShipmentList`). |
| `src/courier_client/errors.py` | Exception hierarchy rooted at `CourierError` (`BadRequest`, `AuthenticationError`, `ShipmentNotFound`, `ConflictError`, `CancellationNotAllowed`, `ValidationFailed`, `RateLimited`, `ServerError`, `UpstreamTimeout`, `UpstreamUnavailable`). |
| `src/courier_client/retry.py` | Retry policy, `Idempotency-Key` check, `Retry-After` parser, exponential backoff + jitter, and safe request logger. |
| `src/courier_client/client.py` | `FastShipClient` class wiring session headers, timeouts, `_request()`, `_raise_api_error()`, endpoint methods, and `iter_shipments()`. |
| `src/courier_client/cli.py` | `courier` CLI command (`track`, `cancel`, `list`) with POSIX exit codes `0`, `1`, `2`. |
| `tests/` | M2 authenticated session verification (`test_client.py`, `test_m2.py`). |

## 3. Requirements and Setup (Windows PowerShell)

Requirements:
- Python 3.11+
- `pip`

```powershell
git clone https://github.com/ashishsrivastava1712/courier-client-ashishs.git
cd courier-client-ashishs

python -m venv .venv
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
pip install -r requirements-dev.txt

Copy-Item .env.example .env
```

Set `FASTSHIP_TOKEN` in PowerShell before running M2 or `courier` CLI commands:

```powershell
$env:FASTSHIP_TOKEN = "demo_fastship_token_123"
```

## 4. FastShip API Contract & Error Mapping

Base URL: `https://api.fastship.example/v1` (every call sends `Authorization: Bearer <token>`, `Accept: application/json`, and `X-Request-ID`).

| Method | Endpoint | Purpose | Client Method | Success | Typical Errors |
|---|---|---|---|---|---|
| `POST` | `/shipments` | Book shipment (`Idempotency-Key` header) | `create_shipment(req, key)` | `201` | `400`, `401`, `422`, `429`, `503` |
| `GET` | `/shipments/{awb}` | Track one shipment | `track(awb)` | `200` | `401`, `404`, `503` |
| `GET` | `/shipments?status=&page=&page_size=` | Paginated shipment list | `list_shipments()` / `iter_shipments()` | `200` | `401`, `429` |
| `DELETE` | `/shipments/{awb}` | Cancel shipment (empty body) | `cancel_shipment(awb)` | `204` | `404`, `409` |

### Status Code to Exception Mapping (`errors.py`)

| HTTP Outcome | Exception Class | Retried? | Notes |
|---|---|---|---|
| `400` | `BadRequest` | No | Malformed JSON or invalid parameters |
| `401`, `403` | `AuthenticationError` | No | Missing/invalid Bearer token |
| `404` | `ShipmentNotFound` | No | Unknown AWB identifier |
| `409` | `ConflictError` / `CancellationNotAllowed` | No | State conflict (e.g. `ALREADY_PICKED_UP`) |
| `422` | `ValidationFailed` | No | Server validation messages in `.details` / message |
| `429` | `RateLimited` | Yes (waits) | Honors numeric `Retry-After` header |
| `500`, `502`, `503`, `504` | `ServerError` | Yes (`502/503/504`) | Handles non-JSON HTML error responses safely |
| Timeout / Network drop | `UpstreamTimeout` / `UpstreamUnavailable` | Yes | Maps raw `requests` errors cleanly |

## 5. Verification Commands (M1–M9)

### 1. Code Quality & M2 Session Checks

```powershell
ruff check .
black --check .
mypy src
pytest -v
```

### 2. M1 Plain HTTP Probe (`httpbin.org`)

```powershell
python m1_explore_http.py
```

Expected output:

```text
404 False
courier-sdk/0.1
{'awb': 'AWB1'}
```

### 3. M2 Authenticated Session Check (Offline)

```powershell
$env:FASTSHIP_TOKEN = "demo_fastship_token_123"
python tests/test_m2.py
```

Expected output:

```text
Base URL: https://api.fastship.example/v1
User-Agent: courier-client/0.1.0
Accept: application/json
Authorization: Bearer ********
Timeout: (3.05, 10)
```

### 4. FastShipClient Operations + Retry Verification (Offline via `responses`)

```powershell
python -c "
from decimal import Decimal
import responses
from courier_client import FastShipClient, ShipmentRequest, CancellationNotAllowed

base = 'https://api.fastship.example/v1'
with responses.RequestsMock() as rsps:
    rsps.add('POST', f'{base}/shipments', json={'awb':'FS123456789','status':'CREATED','eta':'2026-11-26'}, status=201)
    rsps.add('GET', f'{base}/shipments/FS123456789', json={}, status=503)
    rsps.add('GET', f'{base}/shipments/FS123456789', json={}, status=503)
    rsps.add('GET', f'{base}/shipments/FS123456789', json={'awb':'FS123456789','status':'IN_TRANSIT','events':[{'location':'Bengaluru Hub','note':'Arrived'}]}, status=200)
    rsps.add('GET', f'{base}/shipments', json={'items':[{'awb':'FS1','status':'IN_TRANSIT','eta':'2026-11-26'}],'next_page':None}, status=200)
    rsps.add('DELETE', f'{base}/shipments/FS123456789', status=204)
    rsps.add('DELETE', f'{base}/shipments/FS555555555', json={'error':{'code':'ALREADY_PICKED_UP','message':'Shipment already picked up'}}, status=409)

    with FastShipClient(token='demo-token', sleep_func=lambda _s: None) as c:
        created = c.create_shipment(ShipmentRequest('ORD-1001','Asha','9876543210','600001',750,Decimal('499.00')), 'ORD-1001-v1')
        print('POST /shipments ->', created)
        print('GET /shipments/{awb} ->', c.track('FS123456789'))
        print('GET /shipments (list) ->', c.list_shipments(status='IN_TRANSIT'))
        print('GET /shipments (iter) ->', [s.awb for s in c.iter_shipments(status='IN_TRANSIT')])
        print('DELETE /shipments/{awb} ->', c.cancel_shipment('FS123456789'))
        try:
            c.cancel_shipment('FS555555555')
        except CancellationNotAllowed as err:
            print('DELETE picked-up ->', type(err).__name__, err)
"
```

### 5. `courier` CLI Usage

```powershell
courier --help
courier track --help
courier cancel --help
courier list --help
```

Exit code conventions:
- `0` on success
- `1` on `CourierError` or missing `FASTSHIP_TOKEN`
- `2` on invalid CLI arguments

## 6. Testing All HTTP Methods in Terminal Using `requests` (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`)

Run these PowerShell commands from your activated `.venv` to test every HTTP verb directly using the Python `requests` library against `https://httpbin.org`:

### `GET` Request

```powershell
python -c "import requests; r = requests.get('https://httpbin.org/get', params={'awb': 'FS123456789'}, timeout=5); print(r.status_code, r.json()['args'])"
```

### `POST` Request

```powershell
python -c "import requests; r = requests.post('https://httpbin.org/post', json={'order_id': 'ORD-1001', 'status': 'CREATED'}, headers={'Idempotency-Key': 'ORD-1001-v1'}, timeout=5); print(r.status_code, r.json()['json'])"
```

### `PUT` Request

```powershell
python -c "import requests; r = requests.put('https://httpbin.org/put', json={'awb': 'FS123456789', 'address': '42 MG Road, Bengaluru'}, timeout=5); print(r.status_code, r.json()['json'])"
```

### `PATCH` Request

```powershell
python -c "import requests; r = requests.patch('https://httpbin.org/patch', json={'status': 'OUT_FOR_DELIVERY'}, timeout=5); print(r.status_code, r.json()['json'])"
```

### `DELETE` Request

```powershell
python -c "import requests; r = requests.delete('https://httpbin.org/delete', params={'awb': 'FS123456789'}, timeout=5); print(r.status_code, r.json()['args'])"
```

### `requests.Session` Reuse Check (All 5 Verbs in One Connection Pool)

```powershell
python -c "
import requests
with requests.Session() as s:
    s.headers.update({'Authorization': 'Bearer demo-token', 'Accept': 'application/json'})
    print('GET   ->', s.get('https://httpbin.org/get', timeout=5).status_code)
    print('POST  ->', s.post('https://httpbin.org/post', json={'awb': 'FS1'}, timeout=5).status_code)
    print('PUT   ->', s.put('https://httpbin.org/put', json={'awb': 'FS1'}, timeout=5).status_code)
    print('PATCH ->', s.patch('https://httpbin.org/patch', json={'status': 'DELIVERED'}, timeout=5).status_code)
    print('DELETE->', s.delete('https://httpbin.org/delete', timeout=5).status_code)
"
```
