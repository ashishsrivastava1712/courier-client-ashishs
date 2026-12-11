"""
Automated tests for M2 - Authenticated Session Client.

Author: Ashish Srivastava
Date: 2026-12-11
"""

import pytest

from courier_client import FastShipClient


def test_client_initializes_with_provided_token() -> None:
    """Verify explicit token initialization sets base URL and Bearer header."""
    client = FastShipClient(token="test_token")
    assert client.base_url == "https://api.fastship.example/v1"
    assert client.session.headers["Authorization"] == "Bearer test_token"
    assert client.get_masked_token() == "********"
    client.close()


def test_client_reads_token_from_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify FastShipClient.from_env() reads FASTSHIP_TOKEN from the environment."""
    monkeypatch.setenv("FASTSHIP_TOKEN", "environment_token")
    client = FastShipClient.from_env()
    assert client.session.headers["Authorization"] == "Bearer environment_token"
    client.close()


def test_client_raises_error_without_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify client creation fails loudly with ValueError when no token is set."""
    monkeypatch.delenv("FASTSHIP_TOKEN", raising=False)
    monkeypatch.delenv("FASTSHIP_API_TOKEN", raising=False)
    with pytest.raises(ValueError, match="FASTSHIP_TOKEN is required"):
        FastShipClient()


def test_client_default_headers() -> None:
    """Verify default Accept and User-Agent headers match the package contract."""
    client = FastShipClient(token="test_token")
    assert client.session.headers["Accept"] == "application/json"
    assert client.session.headers["User-Agent"] == "courier-client/0.1.0"
    client.close()


def test_client_default_timeout() -> None:
    """Verify separate connect (3.05s) and read (10s) default timeout tuple."""
    client = FastShipClient(token="test_token")
    assert client.timeout == (3.05, 10)
    client.close()
