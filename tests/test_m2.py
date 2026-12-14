"""
Manual inspection script for M2 - Authenticated Session Client.

Author: Ashish Srivastava
Date: 2026-12-11

Despite the name, this is a script to run by hand, not a pytest test. It has no
`test_` function, so pytest finds nothing to run in it. It prints how the client is
configured, so a person can check the base URL, headers and timeout with their eyes.
It lives in its own file so the automated checks in test_client.py stay clean, and
it sends no network traffic at all.
"""

from courier_client import FastShipClient


def main() -> None:
    """Print the client settings that were built from the environment.

    It is called at the bottom of this file when the script is run directly. It calls
    FastShipClient.from_env(), which needs FASTSHIP_TOKEN to be set. It exists so we
    can see the session configuration without calling the real FastShip API.
    """
    # The `with` statement calls the client's __enter__ at the start and its
    # __exit__ at the end. __exit__ calls close(), so the session is always closed.
    with FastShipClient.from_env() as client:
        print("Base URL:", client.base_url)
        print("User-Agent:", client.session.headers["User-Agent"])
        print("Accept:", client.session.headers["Accept"])
        # We print the masked token (stars), never the real secret.
        print("Authorization:", "Bearer", client.get_masked_token())
        # The timeout is a tuple: (connect seconds, read seconds).
        print("Timeout:", client.timeout)


# Run main() only when this file is started directly, not when it is imported.
if __name__ == "__main__":
    main()
