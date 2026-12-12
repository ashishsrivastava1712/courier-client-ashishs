"""
Milestone: M1 - Explore HTTP with Plain Requests
Author: Ashish Srivastava
Date: 2026-12-11

Standalone script illustrating raw HTTP GET and POST behavior with explicit
timeouts, custom headers, and JSON serialization prior to the FastShipClient SDK.
"""

import requests


def main() -> None:
    """Run basic HTTP status, header, and JSON echo checks against httpbin."""
    # Check non-2xx HTTP status inspection without raising before reading status_code.
    response = requests.get("https://httpbin.org/status/404", timeout=5)
    print(response.status_code, response.ok)

    # Verify that custom request headers arrive unchanged at the server.
    header_response = requests.get(
        "https://httpbin.org/headers",
        headers={"X-Client": "courier-sdk/0.1"},
        timeout=5,
    )
    print(header_response.json()["headers"]["X-Client"])

    # Verify JSON request serialization using the json= parameter of requests.post().
    post_response = requests.post(
        "https://httpbin.org/post",
        json={"awb": "AWB1"},
        timeout=5,
    )
    print(post_response.json()["json"])


if __name__ == "__main__":
    main()
