#!/usr/bin/env python3
"""Check OddsPapi account access and whether Stake is included. Never prints the API key."""
import json
import os
import sys
import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ.get("ODDSPAPI_KEY", "").strip()
if not KEY:
    print("ERROR: GitHub Actions secret ODDSPAPI_KEY is missing or empty.")
    sys.exit(1)

def get(path):
    response = requests.get(f"{BASE}/{path}", params={"apiKey": KEY}, timeout=30)
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError(f"/{path} returned non-JSON HTTP {response.status_code}")
    if not response.ok or (isinstance(data, dict) and data.get("error")):
        raise RuntimeError(f"/{path} failed (HTTP {response.status_code}): {json.dumps(data)[:600]}")
    return data

try:
    account = get("account")
    books = get("bookmakers")
except Exception as exc:
    print(f"OddsPapi check failed: {exc}")
    sys.exit(1)

if isinstance(books, dict):
    books = books.get("bookmakers", books.get("data", []))
if not isinstance(books, list):
    print("ERROR: Unexpected /bookmakers response shape.")
    sys.exit(1)

stake = [b for b in books if isinstance(b, dict) and (
    "stake" in str(b.get("slug", "")).lower()
    or "stake" in str(b.get("bookmakerName", "")).lower()
)]
print("OddsPapi account endpoint: OK")
if isinstance(account, dict):
    for k in ("plan", "requestsRemaining", "requestsUsed", "requestsLimit", "monthlyLimit"):
        if k in account:
            print(f"{k}: {account[k]}")
print(f"Bookmaker catalogue entries: {len(books)}")
if not stake:
    print("STAKE: not present in this API key's bookmaker catalogue.")
else:
    print("STAKE entries:")
    for b in stake:
        print(" - " + json.dumps({
            "slug": b.get("slug"),
            "bookmakerName": b.get("bookmakerName"),
            "active": b.get("active"),
            "pregame": b.get("pregame"),
            "live": b.get("live"),
        }))
    print("Check complete. Odds fetching is not enabled until Stake coverage is confirmed.")
