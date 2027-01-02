#!/usr/bin/env python3
"""Stake public Sportsbook API poller. Hard cap: one request every 16 minutes."""
import json, os, time, urllib.request
from datetime import datetime, timezone
BASE="https://sportsbook-api.stake.com"; STATE="stake_api_state.json"; OUT="stake_api.json"; MIN_GAP=16*60; NOW=time.time()
def iso(): return datetime.now(timezone.utc).isoformat(timespec="seconds")
def load(p,d):
    try:
        with open(p,encoding="utf-8") as f: return json.load(f)
    except (OSError,ValueError): return d
def save(p,d):
    with open(p,"w",encoding="utf-8") as f: json.dump(d,f,ensure_ascii=False,indent=2)
state=load(STATE,{"lastRequestAt":0,"tournaments":[],"nextIndex":0})
existing=load(OUT,{"bets":[]})
if NOW-float(state.get("lastRequestAt") or 0)<MIN_GAP:
    print("Stake API guard: skipped; minimum 16 minutes between requests."); raise SystemExit(0)
def get(path):
    headers={"User-Agent":"LowOddSports/1.0"}
    key=os.environ.get("STAKE_SPORTSBOOK_API_KEY","").strip()
    if key: headers["X-API-Key"]=key
    req=urllib.request.Request(BASE+path,headers=headers)
    with urllib.request.urlopen(req,timeout=25) as response:
        body=json.loads(response.read().decode("utf-8"))
        print("Stake API remaining quota:",response.headers.get("X-RateLimit-Remaining","not supplied"))
        return body
tournaments=state.get("tournaments") or []
if not tournaments:
    data=get("/en/sports/football/tournaments?limit=30&offset=0")
    rows=data.get("data",[]) if isinstance(data,dict) else []
    tournaments=[{"id":x.get("id"),"name":x.get("name") or "Football"} for x in rows if isinstance(x,dict) and x.get("id")]
    state.update({"tournaments":tournaments,"nextIndex":0,"lastRequestAt":NOW}); save(STATE,state)
    print("Football tournaments discovered:",len(tournaments)); raise SystemExit(0)
idx=int(state.get("nextIndex",0))%len(tournaments); tournament=tournaments[idx]
data=get(f"/en/sports/football/tournaments/{tournament['id']}/matches?limit=30&offset=0")
fixtures=data.get("data",[]) if isinstance(data,dict) else []; bets=[]
def walk(obj,fixture,market=""):
    if isinstance(obj,dict):
        label=str(obj.get("name") or obj.get("label") or obj.get("title") or market or "Selection")
        price=None
        for k in ("odds","decimalOdds","price","odd"):
            try:
                p=float(obj.get(k))
                if 1.0<p<1000: price=p; break
            except (TypeError,ValueError): pass
        available=obj.get("available",obj.get("isAvailable",obj.get("active",True)))
        if price is not None and available is not False and 1.01<=price<=1.07:
            comp=fixture.get("competitors") or fixture.get("participants") or []
            names=[str(x.get("name") or x.get("shortName")) for x in comp if isinstance(x,dict)] if isinstance(comp,list) else []
            event=str(fixture.get("name") or fixture.get("eventName") or fixture.get("title") or (" vs ".join(names) if names else "Football match"))
            start=fixture.get("startTime") or fixture.get("startsAt") or fixture.get("startAt")
            status=str(fixture.get("status") or fixture.get("state") or "").lower()
            live=any(x in status for x in ("live","inplay","in_play")) or fixture.get("isLive") is True
            url=fixture.get("url") or fixture.get("path") or "https://stake.jp/sports/football"
            if str(url).startswith("/"): url="https://stake.jp"+str(url)
            url=str(url).replace("stake.com","stake.jp")
            bets.append({"sport":"Football","event":event,"league":tournament.get("name") or "Football",
                "market":market or "Stake market","outcome":label,"odds":round(price,3),"starts":start,
                "url":url,"sourceName":"Stake API","oddsChecked":iso(),"addedAt":iso(),"live":bool(live)})
        for k,v in obj.items():
            if isinstance(v,(dict,list)): walk(v,fixture,label if k.lower() in ("offers","markets","market","selections") else market)
    elif isinstance(obj,list):
        for x in obj: walk(x,fixture,market)
for fixture in fixtures:
    if isinstance(fixture,dict): walk(fixture,fixture)
others=[b for b in existing.get("bets",[]) if b.get("sourceName")!="Stake API"]
seen=set(); clean=[]
for b in bets:
    k=(b.get("url"),b.get("market"),b.get("outcome"),b.get("odds"))
    if k not in seen: seen.add(k); clean.append(b)
state["lastRequestAt"]=NOW; state["nextIndex"]=(idx+1)%len(tournaments); save(STATE,state)
save(OUT,{"bets":others+clean,"updatedAt":iso(),"sourceNote":"Official Stake public sportsbook API; football tournament rotation; max one request per 16 minutes."})
print("Tournament:",tournament.get("name"),"| matches:",len(fixtures),"| matching low odds:",len(clean))
