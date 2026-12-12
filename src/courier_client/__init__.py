"""
The front door of the courier_client package.

Python runs this file when someone writes `import courier_client`. It collects the
names that users need from the other files (client.py, errors.py, models.py) and
puts them in one place. A user can then write
`from courier_client import FastShipClient` and does not need to know which file
holds the class. Keeping this list in one file also lets us move code between files
later without breaking the users.
"""

# The leading dot means "from this same package", not from some other installed library.
from .client import FastShipClient
from .errors import (
    AuthenticationError,
    BadRequest,
    CancellationNotAllowed,
    ConflictError,
    CourierError,
    RateLimited,
    ServerError,
    ShipmentNotFound,
    UpstreamTimeout,
    UpstreamUnavailable,
    ValidationFailed,
)
from .models import Shipment, ShipmentList, ShipmentRequest, Tracking

# __all__ is the official list of public names. It controls what `from courier_client
# import *` gives, and it tells linters that these imports are used on purpose.
__all__ = [
    "AuthenticationError",
    "BadRequest",
    "CancellationNotAllowed",
    "ConflictError",
    "CourierError",
    "FastShipClient",
    "RateLimited",
    "ServerError",
    "Shipment",
    "ShipmentList",
    "ShipmentNotFound",
    "ShipmentRequest",
    "Tracking",
    "UpstreamTimeout",
    "UpstreamUnavailable",
    "ValidationFailed",
]
