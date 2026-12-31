"""ep06: a second MCP server, and behind this one is a real flight API: Duffel, in test mode.
Search, hold and pay go over the internet to Duffel, but the airline is their test airline,
"Duffel Airways", so no real seat is taken and no real money is charged.
It needs a free DUFFEL_TOKEN in .env.

    python duffel_server.py    speak MCP over stdin/stdout (our agent starts it)"""
import os

import requests
from dotenv import load_dotenv
from fastmcp import FastMCP

import tools

load_dotenv()
API = "https://api.duffel.com/air"
TEST_AIRLINE = "ZZ"   # Duffel Airways, it only exists for testing
mcp = FastMCP("duffel-flights", instructions="Flights over Duffel's test API.")


def call_duffel(method, path, data=None):
    """One request to Duffel. Returns its data, or the error as text the model can read."""
    token = os.getenv("DUFFEL_TOKEN", "")
    if not token.startswith("duffel_test_"):
        return {"error": "DUFFEL_TOKEN is missing or is not a test token"}
    headers = {"Authorization": f"Bearer {token}", "Duffel-Version": "v2"}
    body = {"data": data} if data else None
    response = requests.request(method, API + path, headers=headers, json=body, timeout=60)
    answer = response.json()
    if response.status_code >= 400:
        return {"error": answer["errors"][0]["message"]}
    return answer["data"]


@mcp.tool
def search_flights(origin: str, dest: str, date: str) -> dict:
    """Find the five cheapest flights from origin to dest on one date.
    origin and dest are airport codes like DEL, BOM, BLR. date is YYYY-MM-DD."""
    result = call_duffel("POST", "/offer_requests?return_offers=true", {
        "slices": [{"origin": origin, "destination": dest, "departure_date": date}],
        "passengers": [{"type": "adult"}],
        "cabin_class": "economy",
    })
    if "error" in result:
        return result

    offers = []
    for offer in result["offers"]:
        if offer["owner"]["iata_code"] == TEST_AIRLINE:
            offers.append(offer)
    offers.sort(key=lambda offer: float(offer["total_amount"]))

    found = []
    for offer in offers[:5]:
        flight = offer["slices"][0]["segments"][0]
        found.append({
            "offer_id": offer["id"],
            "airline": offer["owner"]["name"],
            "flight": TEST_AIRLINE + flight["marketing_carrier_flight_number"],
            "depart": flight["departing_at"],
            "arrive": flight["arriving_at"],
            "price": f"{offer['total_amount']} {offer['total_currency']}",
        })
    return {"date": date, "count": len(found), "flights": found}


@mcp.tool
def hold_seat(offer_id: str, traveller_id: str) -> dict:
    """Hold one offer from search_flights for a traveller (like TR-01), without paying yet."""
    traveller = tools.TRAVELLERS.get(traveller_id)
    if traveller is None:
        return {"error": f"traveller {traveller_id} not found"}
    offer = call_duffel("GET", f"/offers/{offer_id}")
    if "error" in offer:
        return offer

    first_name, last_name = traveller["name"].split(" ", 1)
    order = call_duffel("POST", "/orders", {
        "type": "hold",
        "selected_offers": [offer_id],
        "passengers": [{
            "id": offer["passengers"][0]["id"],
            "given_name": first_name,
            "family_name": last_name,
            "email": traveller["email"],
            # An airline wants these too. Our sample travellers lack them: made up.
            "title": "ms",
            "gender": "f",
            "born_on": "1990-01-01",
            "phone_number": "+442080160509",
        }],
    })
    if "error" in order:
        return order
    return {
        "hold_id": order["id"],
        "booking_reference": order["booking_reference"],
        "price": f"{order['total_amount']} {order['total_currency']}",
        "pay_before": order["payment_status"]["payment_required_by"],
    }


@mcp.tool
def pay_for_hold(hold_id: str) -> dict:
    """Pay for a held seat with the test balance of our Duffel account (no real money)."""
    order = call_duffel("GET", f"/orders/{hold_id}")
    if "error" in order:
        return order
    payment = call_duffel("POST", "/payments", {
        "order_id": hold_id,
        "payment": {
            "type": "balance",
            "amount": order["total_amount"],
            "currency": order["total_currency"],
        },
    })
    if "error" in payment:
        return payment
    return {
        "payment_id": payment["id"],
        "status": payment["status"],
        "booking_reference": order["booking_reference"],
        "price": f"{payment['amount']} {payment['currency']}",
    }


if __name__ == "__main__":
    mcp.run(show_banner=False)
