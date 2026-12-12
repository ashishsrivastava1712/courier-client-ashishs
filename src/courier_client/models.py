"""
Milestone: M5 - Complete FastShip Domain Models
Author: Ashish Srivastava
Date: 2026-12-12

Defines the typed dataclass contracts mapped to JSON bodies across all FastShip
endpoints (create, track, list/paginate, update, cancel). Using `@dataclass`
eliminates boilerplate `__init__` and `__repr__` code while giving `mypy` full
static field checking across the codebase.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class ShipmentRequest:
    """JSON body structure sent when booking a parcel via POST /shipments."""

    order_id: str
    consignee: str
    phone: str
    pincode: str
    weight_g: int
    # Decimal preserves exact currency precision before serialization to JSON strings.
    cod_amount: Decimal


@dataclass
class Shipment:
    """Typed shipment record returned by creation, update, and listing endpoints."""

    awb: str
    status: str
    eta: date


@dataclass
class Tracking:
    """Typed tracking state extracted from GET /shipments/{awb} event timelines."""

    awb: str
    status: str
    last_event: str


@dataclass
class ShipmentList:
    """One paginated page of Shipment objects from GET /shipments."""

    shipments: list[Shipment]
    page: int
    page_size: int
    total: int
    next_page: int | None = None
