"""
Tests for restocking order API endpoints.
"""
from datetime import datetime

import pytest


def make_order(items, budget=100000):
    """Build a restocking order request body."""
    return {
        "budget": budget,
        "items": [{"sku": sku, "quantity": qty} for sku, qty in items],
    }


class TestRestockingOrderEndpoints:
    """Test suite for restocking order endpoints."""

    def test_get_restocking_orders_initially_empty(self, client):
        """Test that no restocking orders exist before any are submitted."""
        response = client.get("/api/restocking-orders")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_restocking_order(self, client):
        """Test submitting a valid restocking order."""
        # WDG-001 (Widgets, $24.99) and FLT-405 (Consumables, $8.25)
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("WDG-001", 330), ("FLT-405", 650)]),
        )
        assert response.status_code == 201

        order = response.json()
        assert order["id"] == "RST-0001"
        assert order["status"] == "Submitted"
        assert len(order["items"]) == 2

        expected_total = 330 * 24.99 + 650 * 8.25
        assert abs(order["total_value"] - expected_total) < 0.01
        for item in order["items"]:
            assert abs(item["line_total"] - item["quantity"] * item["unit_cost"]) < 0.01

    def test_order_lead_time_is_longest_item(self, client):
        """Test that the order lead time is the longest lead time among its items."""
        # Widgets take 7 days, Consumables 3 days
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("WDG-001", 10), ("FLT-405", 10)]),
        )
        order = response.json()

        item_lead_times = {i["sku"]: i["lead_time_days"] for i in order["items"]}
        assert item_lead_times == {"WDG-001": 7, "FLT-405": 3}
        assert order["lead_time_days"] == 7

    def test_expected_delivery_matches_lead_time(self, client):
        """Test that expected delivery is the order date plus the lead time."""
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("CTL-330", 5)]),
        )
        order = response.json()

        assert order["lead_time_days"] == 14  # Controllers
        order_date = datetime.fromisoformat(order["order_date"])
        expected_delivery = datetime.fromisoformat(order["expected_delivery"])
        assert (expected_delivery - order_date).days == 14

    def test_client_supplied_price_is_ignored(self, client):
        """Test that the server prices items itself rather than trusting the client."""
        body = {
            "budget": 100000,
            "items": [{"sku": "WDG-001", "quantity": 10, "unit_cost": 0.01}],
        }
        response = client.post("/api/restocking-orders", json=body)
        assert response.status_code == 201

        order = response.json()
        assert order["items"][0]["unit_cost"] == 24.99
        assert abs(order["total_value"] - 249.9) < 0.01

    def test_create_order_over_budget(self, client):
        """Test that an order costing more than the budget is rejected."""
        # 330 widgets cost 8246.70, well over a $100 budget
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("WDG-001", 330)], budget=100),
        )
        assert response.status_code == 400
        assert "budget" in response.json()["detail"].lower()
        assert client.get("/api/restocking-orders").json() == []

    def test_create_order_exactly_at_budget(self, client):
        """Test that an order costing exactly the budget is accepted."""
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("WDG-001", 10)], budget=249.9),
        )
        assert response.status_code == 201

    def test_create_order_with_no_items(self, client):
        """Test that an empty order is rejected."""
        response = client.post("/api/restocking-orders", json=make_order([]))
        assert response.status_code == 400
        assert "detail" in response.json()

    def test_create_order_unknown_sku(self, client):
        """Test that an unknown SKU is rejected."""
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("NOPE-999", 1)]),
        )
        assert response.status_code == 400
        assert "NOPE-999" in response.json()["detail"]

    @pytest.mark.parametrize("quantity", [0, -5])
    def test_create_order_non_positive_quantity(self, client, quantity):
        """Test that zero or negative quantities are rejected."""
        response = client.post(
            "/api/restocking-orders",
            json=make_order([("WDG-001", quantity)]),
        )
        assert response.status_code == 400

    def test_create_order_invalid_body(self, client):
        """Test that a malformed body fails validation."""
        response = client.post("/api/restocking-orders", json={"items": []})
        assert response.status_code == 422

    def test_get_restocking_orders_newest_first(self, client):
        """Test that submitted orders are listed newest first."""
        client.post("/api/restocking-orders", json=make_order([("WDG-001", 1)]))
        client.post("/api/restocking-orders", json=make_order([("FLT-405", 1)]))

        response = client.get("/api/restocking-orders")
        assert response.status_code == 200

        data = response.json()
        assert [o["id"] for o in data] == ["RST-0002", "RST-0001"]

    def test_restocking_orders_do_not_affect_regular_orders(self, client):
        """Test that submitted restocking orders stay out of /api/orders and the dashboard."""
        before_orders = client.get("/api/orders").json()
        before_summary = client.get("/api/dashboard/summary").json()

        client.post("/api/restocking-orders", json=make_order([("WDG-001", 10)]))

        assert client.get("/api/orders").json() == before_orders
        assert client.get("/api/dashboard/summary").json() == before_summary
