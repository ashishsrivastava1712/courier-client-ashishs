"""
Milestone: M1 - Explore HTTP with Plain Requests
Author: Ashish Srivastava
Date: 2026-12-11

Introductory HTTP probe script executed against public httpbin.org endpoints
before introducing FastShip domain classes, persistent sessions, or retry logic.
Demonstrates status inspection, custom headers, timeouts, and JSON body exchange.
"""

import requests

# Always pass an explicit timeout so a stalled network peer cannot hang forever.
# Calling requests.get() sends an HTTP GET request and returns a Response object.
response = requests.get("https://httpbin.org/status/404", timeout=5)
print(response.status_code, response.ok)

# Custom headers allow callers to send client identity metadata such as X-Client.
# response.json() decodes the UTF-8 response body into native Python dicts/lists.
header_response = requests.get(
    "https://httpbin.org/headers",
    headers={"X-Client": "courier-sdk/0.1"},
    timeout=5,
)
print(header_response.json()["headers"]["X-Client"])

# Passing json={...} tells requests to serialize the dict into JSON automatically
# and attach the Content-Type: application/json header on the outgoing POST request.
post_response = requests.post(
    "https://httpbin.org/post",
    json={"awb": "AWB1"},
    timeout=5,
)
print(post_response.json()["json"])
