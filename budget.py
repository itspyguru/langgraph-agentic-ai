"""Owner rule: OpenRouter spend stops at $3 a day across every job on the key, and the key itself
does not enforce it. This repo stops at $2.50 to leave room for the other jobs. Call guard() before
every batch of real model calls."""
import os

import requests
from dotenv import load_dotenv

load_dotenv()
STOP_AT = float(os.environ.get("YATRA_STOP_AT", "2.50"))


def spent_today():
    response = requests.get(
        "https://openrouter.ai/api/v1/key",
        headers={"Authorization": "Bearer " + os.environ["OPENROUTER_API_KEY"]},
        timeout=30,
    )
    return float(response.json()["data"].get("usage_daily") or 0)


def guard():
    spent = spent_today()
    if spent >= STOP_AT:
        raise SystemExit(f"STOP: OpenRouter spend today is ${spent:.2f}, at or over ${STOP_AT:.2f}.")
    return spent
