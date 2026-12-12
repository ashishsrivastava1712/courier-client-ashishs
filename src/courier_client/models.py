"""
Milestone: M3 - Shipment Request and Response Models
Author: Ashish Srivastava
Date: 2026-12-12

Defines strongly typed dataclasses representing FastShip JSON request bodies and
response payloads so client methods convert dictionaries at the HTTP boundary and
downstream application code works strictly with typed Python objects.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


# @dataclass auto-generates __init__, __repr__, and __eq__ from type annotations.
@dataclass
class ShipmentRequest:
    """Request payload required by POST /shipments to book a new courier parcel."""

    order_id: str
    consignee: str
    phone: str
    pincode: str
    weight_g: int
    cod_amount: Decimal


@dataclass
class Shipment:
    """Typed shipment booking summary returned by FastShip create/list calls."""

    awb: str
    status: str
    eta: date
