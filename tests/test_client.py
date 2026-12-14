"""
Automated tests for M2 - Authenticated Session Client.

Author: Ashish Srivastava
Date: 2026-12-11

These pytest tests check the first part of FastShipClient: how it is created. They
check the token rules, the default headers and the default timeout. Nothing here sends
a real request, so the tests are fast and need no internet. They are in the tests
folder so that `pytest` finds them on its own and so that the library code stays free
of test code. pytest runs every function whose name starts with `test_`. A test passes
when its `assert` lines are true and no exception escapes.
"""

import pytest

from courier_client import FastShipClient


def test_client_initializes_with_provided_token() -> None:
    """Check that a token given in the constructor sets the URL and the auth header.

    pytest calls this. It calls FastShipClient(token=...), then reads client.base_url,
    client.session.headers and get_masked_token(). It proves that the Bearer header is
    built from the token, while the masked text hides the real secret.
    """
    client = FastShipClient(token="test_token")
    assert client.base_url == "https://api.fastship.example/v1"
    # `session.headers` holds the headers that requests.Session adds to every request.
    assert client.session.headers["Authorization"] == "Bearer test_token"
    assert client.get_masked_token() == "********"
    # close() frees the session's open connections, even in a test.
    client.close()


def test_client_reads_token_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Check that from_env() takes the token from the FASTSHIP_TOKEN variable.

    pytest calls this and gives it `monkeypatch`, a built-in helper that changes
    environment variables or attributes only for this one test, then undoes the change
    when the test ends. So the real environment of the computer stays untouched.
    The test calls FastShipClient.from_env() and checks the Authorization header.
    """
    monkeypatch.setenv("FASTSHIP_TOKEN", "environment_token")
    client = FastShipClient.from_env()
    assert client.session.headers["Authorization"] == "Bearer environment_token"
    client.close()


def test_client_raises_error_without_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Check that creating a client with no token at all fails with a clear error.

    A missing token should stop the program at once, not later as a confusing 401.
    monkeypatch.delenv() removes both variable names for this test only, and
    raising=False means "do not complain if the variable was never set".
    pytest.raises() passes only if FastShipClient() raises ValueError with that text.
    """
    monkeypatch.delenv("FASTSHIP_TOKEN", raising=False)
    monkeypatch.delenv("FASTSHIP_API_TOKEN", raising=False)
    with pytest.raises(ValueError, match="FASTSHIP_TOKEN is required"):
        FastShipClient()


def test_client_default_headers() -> None:
    """Check the two headers every request carries by default.

    Accept tells the server we want JSON back. User-Agent names our library. Both are
    set once in FastShipClient.__init__() on the shared session.
    """
    client = FastShipClient(token="test_token")
    assert client.session.headers["Accept"] == "application/json"
    assert client.session.headers["User-Agent"] == "courier-client/0.1.0"
    client.close()


def test_client_default_timeout() -> None:
    """Check the default timeout tuple: 3.05 seconds to connect, 10 to read.

    The first number limits how long we wait to open the connection. The second limits
    how long we wait for the server to send data. A tuple lets each have its own limit.
    """
    client = FastShipClient(token="test_token")
    assert client.timeout == (3.05, 10)
    client.close()
