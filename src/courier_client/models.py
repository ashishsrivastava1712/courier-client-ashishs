"""
Milestone: M4 - Shipment Tracking Models
Author: Ashish Srivastava
Date: 2026-12-12

Defines typed dataclasses for shipment booking payloads and tracking responses,
isolating raw API dictionary keys from application callers.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class ShipmentRequest:
    """Request payload serialized into JSON for POST /shipments."""

    order_id: str
    consignee: str
    phone: str
    pincode: str
    weight_g: int
    cod_amount: Decimal


@dataclass
class Shipment:
    """Booked parcel metadata returned after shipment creation or listing."""

    awb: str
    status: str
    eta: date


@dataclass
class Tracking:
    """Parsed live tracking snapshot returned by FastShipClient.track()."""

    awb: str
    status: str
    last_event: str
