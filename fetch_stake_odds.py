#!/usr/bin/env python3
"""Fetch verified Stake-only odds from OddsPapi v4 into stake_odds.json.

The workflow polls every 20 minutes and checks one upcoming fixture to stay within the API request quota.
Only active, unsuspended Stake prices from 1.01 through 1.07 are published.
The API key is read only from the ODDSPAPI_KEY environment variable.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ.get("ODDSPAPI_KEY", "").strip()
OUT = "stake_odds.json"
MAX_FIXTURES = 1
MIN_ODDS, MAX_ODDS = 1.01, 1.07

def api(path, **params):
    params["apiKey"] = KEY
    response = requests.get(f"{BASE}/{path}", params=params, timeout=35)
    try:
        data = response.json()
    except ValueError:
        raise RuntimeError(f"/{path}: non-JSON response (HTTP {response.status_code})")
    if not response.ok or (isinstance(data, dict) and data.get("error")):
        raise RuntimeError(f"/{path}: HTTP {response.status_code}: {json.dumps(data)[:500]}")
    return data

def stake_link(book):
    raw = str(book.get("fixturePath") or "").strip()
    if not raw:
        return ""
    p = urlparse(raw)
    host = (p.hostname or "").lower()
    if not (host == "stake.com" or host.endswith(".stake.com") or host == "stake.jp" or host.endswith(".stake.jp")):
        return ""
    return raw.replace("stake.com", "stake.jp")

def main():
    if not KEY:
        print("ERROR: GitHub secret ODDSPAPI_KEY is missing.")
        sys.exit(1)

    now = datetime.now(timezone.utc)
    start = (now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end = (now + timedelta(hours=47)).strftime("%Y-%m-%dT%H:%M:%SZ")
    fixtures = api("fixtures", **{
        "from": start, "to": end, "hasOdds": "true", "bookmakers": "stake", "language": "en"
    })
    if not isinstance(fixtures, list):
        raise RuntimeError("Unexpected /fixtures response; expected a JSON array.")

    candidates = [f for f in fixtures if isinstance(f, dict) and f.get("fixtureId") and f.get("hasOdds")]
    # Avoid live fixtures: this OddsPapi account does not have live bookmaker access.
    upcoming = [f for f in candidates if f.get("statusId") != 1]
    upcoming.sort(key=lambda f: f.get("startTime") or "")
    selected = upcoming[:MAX_FIXTURES]
    print(f"Stake fixtures with odds: {len(candidates)}; upcoming (non-live): {len(upcoming)}; checking: {len(selected)}")

    out = []
    for idx, fixture in enumerate(selected):
        if idx:
            time.sleep(0.30)
        try:
            data = api("odds", fixtureId=fixture["fixtureId"], bookmakers="stake", language="en")
        except RuntimeError as exc:
            # A restricted or unavailable fixture should not block other upcoming fixtures.
            print(f"Skipping fixture {fixture.get('fixtureId')}: {exc}")
            continue
        books = data.get("bookmakerOdds") or {}
        # Exact Stake slug only; never substitute another bookmaker.
        book = books.get("stake")
        if not isinstance(book, dict):
            print(f"No exact 'stake' bookmaker payload for {fixture.get('fixtureId')}")
            continue
        if not book.get("bookmakerIsActive", True) or book.get("suspended", False):
            continue
        url = stake_link(book)
        if not url:
            print(f"Skipping {fixture.get('fixtureId')}: no verified Stake fixture URL")
            continue

        markets = book.get("markets") or {}
        for market_id, market in markets.items():
            if not isinstance(market, dict) or not market.get("marketActive", True):
                continue
            outcomes = market.get("outcomes") or {}
            for outcome_id, outcome in outcomes.items():
                if not isinstance(outcome, dict):
                    continue
                players = outcome.get("players") or {}
                for player in players.values():
                    if not isinstance(player, dict) or not player.get("active", True):
                        continue
                    try:
                        price = float(player.get("price"))
                    except (TypeError, ValueError):
                        continue
                    if not (MIN_ODDS <= price <= MAX_ODDS):
                        continue
                    event = " vs ".join(x for x in (
                        fixture.get("participant1Name"), fixture.get("participant2Name")
                    ) if x) or "Stake event"
                    out.append({
                        "sport": fixture.get("sportName") or "Other",
                        "event": event,
                        "league": fixture.get("tournamentName") or fixture.get("categoryName") or "Stake",
                        "market": market.get("marketName") or f"Market {market_id}",
                        "outcome": outcome.get("outcomeName") or player.get("playerName") or f"Selection {outcome_id}",
                        "odds": round(price, 3),
                        "starts": fixture.get("startTime"),
                        "url": url,
                        "sourceName": "OddsPapi (Stake)",
                        "oddsChecked": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "addedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "live": fixture.get("statusId") == 1
                    })

    # Dedupe identical fixture/market/selection rows without guessing identities.
    seen = set()
    clean = []
    for b in out:
        k = (b["url"], b["market"], b["outcome"], b["odds"])
        if k not in seen:
            seen.add(k)
            clean.append(b)
    payload = {
        "bets": clean,
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sourceNote": "Stake-only OddsPapi prices. Only active odds from 1.01 to 1.07 with a Stake fixture URL."
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Published {len(clean)} verified Stake odds in {OUT}")
    print("No odds from other bookmakers were used.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Odds fetch failed; existing website bets were not modified: {exc}")
        sys.exit(1)
