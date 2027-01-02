#!/usr/bin/env python3
"""Stake public Sportsbook API poller. One request maximum every 16 minutes."""
import json, os, time, urllib.request
from datetime import datetime, timezone

BASE = "https://sportsbook-api.stake.com"
STATE, OUT = "stake_api_state.json", "stake_api.json"
MIN_GAP, NOW = 16 * 60, time.time()

def iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

state = load(STATE, {
    "lastRequestAt": 0, "sports": [], "sportIndex": 0,
    "tournamentTasks": [], "matchTasks": []
})
existing = load(OUT, {"bets": []})

if NOW - float(state.get("lastRequestAt") or 0) < MIN_GAP:
    print("Stake API guard: skipped; minimum 16 minutes between requests.")
    raise SystemExit(0)

def get(path):
    headers = {"User-Agent": "LowOddSports/1.0"}
    key = os.environ.get("STAKE_SPORTSBOOK_API_KEY", "").strip()
    if key:
        headers["X-API-Key"] = key
    req = urllib.request.Request(BASE + path, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as response:
        body = json.loads(response.read().decode("utf-8"))
        print("Stake API remaining quota:", response.headers.get("X-RateLimit-Remaining", "not supplied"))
        return body

def rows(data):
    return data.get("data", []) if isinstance(data, dict) else []

sports = state.get("sports") or []
tournament_tasks = state.get("tournamentTasks") or []
match_tasks = state.get("matchTasks") or []
bets = []

# Discover every available sport/esport once, then rotate through every sport and tournament.
if not sports:
    # Discover sports once. Older saved state may contain a working football
    # tournament list; preserve it as a safe fallback if the sports index is empty.
    legacy_tournaments = state.get("tournaments") or []
    try:
        data = get("/en/sports?limit=30&offset=0")
        sports = [
            {"id": x.get("id"), "name": x.get("name") or x.get("id"), "type": x.get("type", "sport")}
            for x in rows(data) if isinstance(x, dict) and x.get("id")
        ]
    except Exception as exc:
        print("All-sports discovery failed:", type(exc).__name__, str(exc)[:250])
        sports = []
    if sports:
        state.update({
            "sports": sports, "sportIndex": 0,
            "tournamentTasks": [], "matchTasks": [],
            "lastRequestAt": NOW
        })
        save(STATE, state)
        print("Sports discovered:", len(sports))
        raise SystemExit(0)
    if legacy_tournaments:
        state.update({
            "sports": [{"id": "football", "name": "Football", "type": "sport"}],
            "sportIndex": 1,
            "tournamentTasks": [
                {"sportId": "football", "sportName": "Football",
                 "tournamentId": t.get("id"), "tournamentName": t.get("name") or "Football"}
                for t in legacy_tournaments if isinstance(t, dict) and t.get("id")
            ],
            "tournaments": [],
            "lastRequestAt": NOW
        })
        save(STATE, state)
        print("All-sports index unavailable; migrated saved football tournaments as fallback:",
              len(state["tournamentTasks"]))
        raise SystemExit(0)
    state["lastRequestAt"] = NOW
    save(STATE, state)
    print("No sports returned and no legacy tournament list available; waiting for next scheduled run.")
    raise SystemExit(0)

# First, discover tournaments for each sport (one API call per workflow run).
sport_index = int(state.get("sportIndex", 0))
if sport_index < len(sports):
    sport = sports[sport_index]
    data = get(f"/en/sports/{sport['id']}/tournaments?limit=30&offset=0")
    found = [
        {"sportId": sport["id"], "sportName": sport["name"],
         "tournamentId": t.get("id"), "tournamentName": t.get("name") or "Tournament"}
        for t in rows(data) if isinstance(t, dict) and t.get("id")
    ]
    tournament_tasks.extend(found)
    state.update({
        "sportIndex": sport_index + 1,
        "tournamentTasks": tournament_tasks,
        "lastRequestAt": NOW
    })
    save(STATE, state)
    print("Tournaments discovered for", sport["name"], ":", len(found))
    raise SystemExit(0)

# Then fetch one tournament's matches/markets on each allowed request.
if tournament_tasks:
    task = tournament_tasks.pop(0)
    data = get(
        f"/en/sports/{task['sportId']}/tournaments/{task['tournamentId']}/matches"
        "?limit=30&offset=0"
    )
    fixtures = rows(data)

    def walk(obj, fixture, sport_name, tournament_name, market=""):
        if isinstance(obj, dict):
            label = str(obj.get("name") or obj.get("label") or obj.get("title") or market or "Selection")
            price = None
            for key in ("odds", "decimalOdds", "price", "odd"):
                try:
                    value = float(obj.get(key))
                    if 1.0 < value < 1000:
                        price = value
                        break
                except (TypeError, ValueError):
                    pass
            available = obj.get("available", obj.get("isAvailable", obj.get("active", True)))
            if price is not None and available is not False and 1.01 <= price <= 1.07:
                competitors = fixture.get("competitors") or fixture.get("participants") or []
                names = [
                    str(x.get("name") or x.get("shortName"))
                    for x in competitors if isinstance(x, dict)
                ] if isinstance(competitors, list) else []
                event = str(
                    fixture.get("name") or fixture.get("eventName") or fixture.get("title")
                    or (" vs ".join(names) if names else f"{sport_name} event")
                )
                start = fixture.get("startTime") or fixture.get("startsAt") or fixture.get("startAt")
                status = str(fixture.get("status") or fixture.get("state") or "").lower()
                live = any(x in status for x in ("live", "inplay", "in_play")) or fixture.get("isLive") is True
                path = fixture.get("url") or fixture.get("path") or f"/sports/{task['sportId']}"
                url = "https://stake.jp" + path if str(path).startswith("/") else str(path)
                url = url.replace("stake.com", "stake.jp")
                bets.append({
                    "sport": sport_name, "event": event, "league": tournament_name,
                    "market": market or "Stake market", "outcome": label,
                    "odds": round(price, 3), "starts": start, "url": url,
                    "sourceName": "Stake API", "oddsChecked": iso(),
                    "addedAt": iso(), "live": bool(live),
                    "available": available is not False,
                    "betSlipAvailable": obj.get("betSlipAvailable", obj.get("isBettable", available)) is not False,
                    "status": status or "unknown"
                })
            for key, value in obj.items():
                if isinstance(value, (dict, list)):
                    next_market = label if key.lower() in ("offers", "markets", "market", "selections") else market
                    walk(value, fixture, sport_name, tournament_name, next_market)
        elif isinstance(obj, list):
            for value in obj:
                walk(value, fixture, sport_name, tournament_name, market)

    for fixture in fixtures:
        if isinstance(fixture, dict):
            walk(fixture, fixture, task["sportName"], task["tournamentName"])

    # Preserve other sources and replace only Stake API rows.
    others = [b for b in existing.get("bets", []) if b.get("sourceName") != "Stake API"]
    seen, clean = set(), []
    for bet in bets:
        key = (bet.get("url"), bet.get("market"), bet.get("outcome"), bet.get("odds"))
        if key not in seen:
            seen.add(key)
            clean.append(bet)
    # Keep prior Stake rows from other tournaments until their next refresh.
    previous = [
        b for b in existing.get("bets", [])
        if b.get("sourceName") == "Stake API"
        and b.get("league") != task["tournamentName"]
    ]
    save(OUT, {
        "bets": others + previous + clean,
        "updatedAt": iso(),
        "sourceNote": "Stake public API; all listed sports and esports; one request per 16 minutes."
    })
    # Once the current pass has visited every discovered tournament, restart
    # the sport discovery cycle so newly listed tournaments are picked up too.
    next_sport_index = int(state.get("sportIndex", 0))
    if not tournament_tasks and next_sport_index >= len(sports):
        state["sportIndex"] = 0
        print("Completed tournament pass; restarting all-sports discovery cycle.")
    state.update({"tournamentTasks": tournament_tasks, "lastRequestAt": NOW})
    save(STATE, state)
    print("Sport:", task["sportName"], "| tournament:", task["tournamentName"],
          "| matches:", len(fixtures), "| matching low odds:", len(clean))
    raise SystemExit(0)

state["lastRequestAt"] = NOW
save(STATE, state)
print("No tournament tasks remain; no API request made.")
