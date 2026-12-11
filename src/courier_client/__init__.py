"""Public package exports for the courier_client SDK."""

from .client import FastShipClient

# __all__ restricts wildcard imports ("from courier_client import *") and
# signals the supported public API surface to callers and type checkers.
__all__ = ["FastShipClient"]
