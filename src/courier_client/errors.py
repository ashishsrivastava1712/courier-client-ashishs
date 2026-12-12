"""
Milestone: M4 - Shipment Tracking Exceptions
Author: Ashish Srivastava
Date: 2026-12-12

Defines domain-specific exceptions so HTTP 404 responses become clear Python errors.
"""


class ShipmentNotFound(Exception):
    """Raised when FastShip reports HTTP 404 for an unknown shipment AWB."""

    def __init__(self, awb: str) -> None:
        """Store missing AWB identifier and initialize readable error text."""
        self.awb = awb
        super().__init__(f"AWB {awb} not found")
