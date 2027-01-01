"""Order lookups for the refund example. A real app would call its order system here."""
from __future__ import annotations

ORDERS = {
    "ORD-1001": {"amount": 24.0, "deliveredDaysAgo": 3, "refunded": False},
    "ORD-1002": {"amount": 480.0, "deliveredDaysAgo": 10, "refunded": False},
    "ORD-1003": {"amount": 60.0, "deliveredDaysAgo": 45, "refunded": False},
    "ORD-1004": {"amount": 15.0, "deliveredDaysAgo": 2, "refunded": True},
}


class OrderNotFound(Exception):
    code = "NOT_FOUND"


def get_order(orderId: str) -> dict:
    order = ORDERS.get(orderId)
    if order is None:
        raise OrderNotFound(f"no order {orderId}")
    return {"orderId": orderId, **order}


def refund_policy() -> dict:
    return {"autoApproveLimit": 100.0, "windowDays": 30}
