"""
Milestone: M1 - Explore HTTP with Plain Requests
Author: Ashish Srivastava
Date: 2026-12-11

This is a small practice script from the first milestone. Before building the real
FastShipClient, we wanted to see how plain HTTP works with the `requests` library:
what a status code looks like, how to send a custom header, and how to send JSON.
It talks to httpbin.org, a public test site that simply echoes back what we send.

It is a standalone file on purpose. The real package in src/courier_client does not
import it. It only records what we learned, and the later code uses those lessons.
"""

import requests


def main() -> None:
    """Make three small requests to httpbin.org and print what comes back.

    It is called at the bottom of this file when the script is run directly. It calls
    requests.get() twice and requests.post() once. It exists so that we can watch real
    network behaviour before wrapping it inside FastShipClient.
    """
    # Ask for a page that always answers 404. requests does not raise an error for a
    # 404 by default, so we can read status_code and `ok` (False for 4xx and 5xx).
    # `timeout=5` means give up after 5 seconds. Without it a call could wait forever.
    response = requests.get("https://httpbin.org/status/404", timeout=5)
    print(response.status_code, response.ok)

    # `headers` is a dictionary of extra information sent with the request.
    # httpbin.org/headers echoes them back, so we can prove our header arrived.
    # The real client later uses the same idea for Authorization and Accept.
    header_response = requests.get(
        "https://httpbin.org/headers",
        headers={"X-Client": "courier-sdk/0.1"},
        timeout=5,
    )
    print(header_response.json()["headers"]["X-Client"])

    # `json=` makes requests turn the dictionary into JSON text and set the
    # Content-Type header for us. This is how the real client later sends
    # ShipmentRequest data. httpbin.org/post echoes the JSON back under "json".
    post_response = requests.post(
        "https://httpbin.org/post",
        json={"awb": "AWB1"},
        timeout=5,
    )
    print(post_response.json()["json"])


# This check is True only when the file is run directly (python m1_explore_http.py).
# It is False when another file imports this one, so importing never fires requests.
if __name__ == "__main__":
    main()
