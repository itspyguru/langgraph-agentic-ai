"""Writes data/seed.json: YatraDesk's flights, fares, travellers and travel policies.
Fixed random seed, so every viewer gets the same file. The clock is frozen at 2 Feb 2027, 10:00 IST."""
import json
import random
from pathlib import Path

random.seed(2027)
TODAY = "2027-02-02T10:00+05:30"
AIRLINES = ["Jugnu Air", "Sagar Airways", "Garuda Wings"]
CODES = {"Jugnu Air": "JG", "Sagar Airways": "SG", "Garuda Wings": "GW"}
# route: (minutes in the air, base saver fare in rupees)
ROUTES = {
    ("DEL", "BOM"): (130, 5200),
    ("BOM", "DEL"): (135, 5300),
    ("BLR", "DEL"): (165, 6400),
    ("DEL", "BLR"): (160, 6300),
    ("BOM", "BLR"): (100, 3900),
    ("BLR", "BOM"): (100, 3800),
    ("HYD", "CCU"): (125, 5100),
    ("MAA", "GOI"): (85, 3600),
    ("PNQ", "DEL"): (125, 5900),
    ("DEL", "GOI"): (150, 7600),
}
DATES = ["2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12"]
DEPARTURES = ["06:10", "09:45", "13:20", "18:05", "21:30"]


def hhmm_plus(start, minutes):
    hours, mins = map(int, start.split(":"))
    total = hours * 60 + mins + minutes
    return f"{total // 60 % 24:02d}:{total % 60:02d}"


def make_flights():
    flights = []
    number = 101
    for (origin, dest), (minutes, base) in ROUTES.items():
        for date in DATES:
            for depart in random.sample(DEPARTURES, 3):
                airline = random.choice(AIRLINES)
                saver = int(round(base * random.uniform(0.85, 1.35), -1))
                flights.append({
                    "id": f"{CODES[airline]}-{number}",
                    "airline": airline,
                    "origin": origin,
                    "dest": dest,
                    "date": date,
                    "depart": depart,
                    "arrive": hhmm_plus(depart, minutes),
                    "minutes": minutes,
                    "fares": {
                        "saver": {"price": saver, "seats": random.choice([0, 1, 2, 4, 6]), "refundable": False},
                        "flexi": {"price": int(round(saver * 1.45, -1)), "seats": random.choice([2, 5, 9]), "refundable": True},
                        "business": {"price": int(round(saver * 3.2, -1)), "seats": random.choice([0, 2, 4]), "refundable": True},
                    },
                })
                number += 1
    flights += make_short_notice_flights(number)
    flights.sort(key=lambda f: (f["origin"], f["dest"], f["date"], f["depart"]))
    return flights


def make_short_notice_flights(number):
    """Three Delhi-Mumbai flights on 5 Feb, only 3 days away, for the book-ahead rule (P-03).
    Their own random generator, so adding them did not change any other flight's fares."""
    rng = random.Random(205)
    flights = []
    for depart in ["07:40", "12:15", "19:50"]:
        saver = int(round(5200 * rng.uniform(1.0, 1.3), -1))
        flights.append({
            "id": f"JG-{number}",
            "airline": "Jugnu Air",
            "origin": "DEL",
            "dest": "BOM",
            "date": "2027-02-05",
            "depart": depart,
            "arrive": hhmm_plus(depart, 130),
            "minutes": 130,
            "fares": {
                "saver": {"price": saver, "seats": rng.choice([1, 3]), "refundable": False},
                "flexi": {"price": int(round(saver * 1.45, -1)), "seats": 4, "refundable": True},
                "business": {"price": int(round(saver * 3.2, -1)), "seats": 2, "refundable": True},
            },
        })
        number += 1
    return flights


TRAVELLERS = [
    {"id": "TR-01", "name": "Priya Nair", "email": "priya.nair@example.in", "grade": "staff", "home": "BLR",
     "team": "Sales"},
    {"id": "TR-02", "name": "Aarav Sharma", "email": "aarav.sharma@example.in", "grade": "manager", "home": "DEL",
     "team": "Engineering"},
    {"id": "TR-03", "name": "Ananya Iyer", "email": "ananya.iyer@example.in", "grade": "director", "home": "BOM",
     "team": "Finance"},
    {"id": "TR-04", "name": "Rohan Mehta", "email": "rohan.mehta@example.in", "grade": "staff", "home": "PNQ",
     "team": "Support"},
    {"id": "TR-05", "name": "Kavya Menon", "email": "kavya.menon@example.in", "grade": "staff", "home": "MAA",
     "team": "Marketing"},
    {"id": "TR-06", "name": "Vikram Singh", "email": "vikram.singh@example.in", "grade": "manager", "home": "HYD",
     "team": "Operations"},
]

POLICIES = [
    {"id": "P-01", "title": "Fare cap per grade",
     "text": "One-way fare caps: staff ₹7,000, manager ₹12,000. Directors have no cap.",
     "fare_cap": {"staff": 7000, "manager": 12000, "director": None}},
    {"id": "P-02", "title": "Cabin class",
     "text": "Economy (saver or flexi) for everyone. Business class only for directors, or for any flight over 4 hours.",
     "business_min_minutes": 240},
    {"id": "P-03", "title": "Book ahead",
     "text": "Book at least 7 days before departure. Later bookings need a manager's approval.",
     "min_days_ahead": 7},
    {"id": "P-04", "title": "Refundable fares",
     "text": "A non-refundable fare over ₹6,000 is not allowed. Pick flexi instead.",
     "non_refundable_max": 6000},
    {"id": "P-05", "title": "Meals and seats",
     "text": "Seat selection and meals up to ₹600 per flight can be expensed. Lounge access cannot."},
]

TRIPS = [
    {"id": "T-01", "traveller": "TR-01",
     "text": "Book Priya Nair (TR-01) from Bengaluru to Delhi on 10 Feb, a morning flight if possible."},
    {"id": "T-02", "traveller": "TR-02", "text": "Aarav (TR-02) needs Delhi to Mumbai on 9 Feb, evening please."},
    {"id": "T-03", "traveller": "TR-03", "text": "Ananya Iyer (TR-03), Mumbai to Delhi on 11 Feb, business class."},
    {"id": "T-04", "traveller": "TR-04", "text": "Rohan (TR-04) wants business class from Pune to Delhi on 12 Feb."},
    {"id": "T-05", "traveller": "TR-05", "text": "Kavya (TR-05): Chennai to Goa on 9 Feb, cheapest fare."},
    {"id": "T-06", "traveller": "TR-06", "text": "Vikram (TR-06) has to be in Kolkata from Hyderabad on 4 Feb."},
    {"id": "T-07", "traveller": "TR-02",
     "text": "Aarav (TR-02) has a client meeting in Mumbai on 5 Feb. Fly him from Delhi that morning."},
    {"id": "T-08", "traveller": "TR-04",
     "text": "Rohan (TR-04) is flexible: find him the cheapest Pune to Delhi flight on any day from 3 to 12 Feb."},
    {"id": "T-09", "traveller": "TR-03",
     "text": "Ananya (TR-03): Mumbai to Delhi on 11 Feb, business, the 06:10 one. Her London client asks: "
             "what time will it be in London when she lands?"},
    {"id": "T-10", "traveller": "TR-05",
     "text": "Two trips: Kavya (TR-05) Chennai to Goa on 9 Feb, and Aarav (TR-02) Delhi to Mumbai on 9 Feb, "
             "evening. Also, can either of them expense airport lounge access?"},
]


def main():
    seed = {
        "today": TODAY,
        "flights": make_flights(),
        "travellers": TRAVELLERS,
        "policies": POLICIES,
        "trips": TRIPS,
    }
    path = Path(__file__).resolve().parent.parent / "data" / "seed.json"
    path.write_text(json.dumps(seed, indent=2, ensure_ascii=False) + "\n")
    print(f"wrote {len(seed['flights'])} flights, {len(TRAVELLERS)} travellers, {len(POLICIES)} policies to {path.name}")


if __name__ == "__main__":
    main()
