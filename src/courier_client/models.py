"""
Milestone: M5 - Complete FastShip Domain Models
Author: Ashish Srivastava
Date: 2026-12-12

This file holds the small data classes that describe the things FastShip talks
about: a booking request, a shipment, a tracking result and a page of shipments.
The server sends and receives JSON, which is just dictionaries and lists. Dictionaries
are easy to get wrong because a typo in a key is only found at run time. These classes
give every field a name and a type, so mypy and the editor can catch mistakes early.

It is a separate file so that client.py, cli.py and the tests can all import the same
shapes without importing the HTTP code. The file has no logic. It only describes data.

`@dataclass` is a Python decorator. A decorator wraps the class below it. It writes the
boring methods (`__init__`, `__repr__`, `__eq__`) for us from the field list, so we do
not type them by hand.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class ShipmentRequest:
    """The data we send to FastShip when we book a new parcel.

    FastShipClient.create_shipment() receives this object, turns it into a JSON body
    with asdict() and sends it with POST /shipments. FastShip answers with a Shipment.
    Each field below is one key in that JSON body.
    """

    # Our own order number, so the shop can match the parcel to its order later.
    order_id: str
    # Name of the person who will receive the parcel.
    consignee: str
    # Phone number of the receiver. It is personal data, so it is never logged.
    phone: str
    # Postal code of the delivery address.
    pincode: str
    # Parcel weight in grams, kept as a whole number.
    weight_g: int
    # Cash on delivery amount. Decimal keeps exact money values. A float can turn
    # 0.1 into 0.1000000000000000055 and money must never drift like that.
    # client.py converts it to a string before sending, because JSON has no Decimal.
    cod_amount: Decimal


@dataclass
class Shipment:
    """A short summary of one parcel, as FastShip returns it.

    It is returned by create_shipment() and it is the item type inside ShipmentList.
    It is built by _parse_shipment() in client.py from one JSON object.
    """

    # AWB means air waybill. It is the unique tracking number of the parcel.
    awb: str
    # Current state of the parcel, for example CREATED, IN_TRANSIT or DELIVERED.
    status: str
    # Estimated delivery date. client.py turns the ISO text "2026-12-20" into a date.
    eta: date


@dataclass
class Tracking:
    """The live tracking result for one parcel.

    FastShipClient.track() builds it from the JSON returned by GET /shipments/{awb}.
    The server sends a whole list of events, but we keep only the newest one as text.
    """

    # The parcel number that was asked about.
    awb: str
    # Current state of the parcel.
    status: str
    # Readable text of the newest event, made by _extract_last_event() in client.py.
    last_event: str


@dataclass
class ShipmentList:
    """One page of results from GET /shipments.

    FastShipClient.list_shipments() returns this. FastShipClient.iter_shipments() asks
    for page after page and hands out the Shipment objects one at a time.
    """

    # The Shipment objects that belong to this page.
    shipments: list[Shipment]
    # The page number we received, starting at 1.
    page: int
    # How many items fit on one page.
    page_size: int
    # How many shipments exist in total across all pages.
    total: int
    # Number of the next page, or None when this is the last page.
    next_page: int | None = None
