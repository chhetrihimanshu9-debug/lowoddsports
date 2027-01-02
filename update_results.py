#!/usr/bin/env python3
"""Update LowOddSports finished results from Telegram into bets.json (GitHub Actions, every 5 min).
Preserves non-Telegram (API) bets already in bets.json. No invented odds/links."""
import html as _html, json, re, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
def _ocr(url):
 if not url: return ""
 try:
  body=urllib.parse.urlencode({"url":url,"apikey":"helloworld","OCREngine":"2"}).encode()
  d=json.load(urllib.request.urlopen(urllib.request.Request("https://api.ocr.space/parse/image",data=body),timeout=30))
  return (d.get("ParsedResults") or [{}])[0].get("ParsedText") or ""
 except Exception: return ""
def _classify(txt):
 s=" "+txt.lower()+" "
 for pat,name in [(r"valhalla|esports|cs2|counter-strike|dota|valorant","Esports"),(r"\bnba\b|lakers|celtics|warriors|knicks|basketball|euroleague|wnba","Basketball"),(r"alcaraz|djokovic|sinner|tennis|\batp\b|\bwta\b","Tennis"),(r"texans|buccaneers|chiefs|eagles|\bnfl\b","American Football"),(r"cricket|\bipl\b|big bash|t20","Cricket"),(r"hockey|\bnhl\b","Ice Hockey"),(r"volleyball|volley","Volleyball"),(r"table tennis","Table Tennis"),(r"\bfc\b|united|city|premier|la liga|serie a|bundesliga|ligue|champions league|nomads|rovers|athletic|liverpool|soccer|football|copa|liga","Football"),(r"\bsrl\b","Esports")]:
  if re.search(pat,s): return name
 return "Other"
def telegram_finished(limit=50,pages=4):
 """Latest FINISHED WON/LOST from t.me/s/LowOddSports, paginating ?before=<id>.
 The Netlify endpoint alone capped finished at 6 and Netlify deploys are credit-blocked,
 so finished results also ship in bets.json (page merges both sources, dedupe by url)."""
 posts=[]; before=None
 for _ in range(pages):
  u="https://t.me/s/LowOddSports"+(f"?before={before}" if before else "")
  try: page=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=30).read().decode("utf-8","ignore")
  except Exception: break
  ids=[int(x) for x in re.findall(r'data-post="LowOddSports/(\d+)"',page)]
  for b in page.split("tgme_widget_message_wrap")[1:]:
   t=re.search(r'tgme_widget_message_text[^>]*>([\s\S]*?)</div>',b)
   plain=" ".join(_html.unescape(re.sub("<[^>]+>"," ",t.group(1))).split()) if t else ""
   link=re.search(r"https?://stake\.(?:com|jp)/\S+",plain)
   if not link or "FINISHED" not in plain.upper(): continue
   result="VOID" if "VOID" in plain.upper() else ("LOST" if re.search(r"LOST|LOSE|LOSS",plain,re.I) else ("WON" if re.search(r"WON|WIN",plain,re.I) else None))
   if result not in ("WON","LOST"): continue
   dt=(re.search(r'datetime="([^"]+)"',b) or [None,None])[1]
   photo=(re.search(r"tgme_widget_message_photo_wrap[^>]*style=\"[^\"]*url\('([^']+)'\)",b) or [None,None])[1]
   mid=re.search(r'data-post="[^/]+/(\d+)"',b)
   posts.append({"id":int(mid.group(1)) if mid else 0,"dt":dt,"photo":photo,"link":link.group(0),"result":result})
  if not ids: break
  before=min(ids)
 posts.sort(key=lambda x:x["id"])
 seen=set(); uniq=[]
 for x in posts:
  if x["link"] in seen: continue
  seen.add(x["link"]); uniq.append(x)
 uniq=uniq[-limit:]
 def build(x):
  txt=_ocr(x["photo"])
  odds=re.search(r"(1\.0[1-7])\s*[x\u00d7]",txt,re.I)
  lines=[re.sub(r"^[^A-Za-z0-9]+","",l).strip() for l in txt.split("\n")]
  lines=[l for l in lines if len(l)>=3 and not re.search(r"upcoming match|live\s*/\s*started|selection|lbot|t\.me|lowoddsports",l,re.I) and not re.fullmatch(r"[A-Z]{2,3}",l)]
  sel=None; event="Telegram low odds bet"; league="Low Odds For Wager"
  raw=[l.strip() for l in txt.split("\n") if l.strip()]
  for i,l in enumerate(raw):
   if "selection" in l.lower() and i+1<len(raw): sel=raw[i+1].strip()
  for l in lines:
   m=re.split(r"\bvs\b",l,flags=re.I)
   if len(m)==2 and all(len(p.strip())>=3 for p in m): event=m[0].strip()+" vs "+m[1].strip(); break
  if event=="Telegram low odds bet" and sel: event=sel+" \u2014 low odds bet"
  return {"sport":_classify(txt+" "+event),"event":event,"league":league,"market":"FINISHED",
   "outcome":sel or "Low odds selection","odds":float(odds.group(1)) if odds else None,
   "starts":x["dt"],"postedAt":x["dt"],"addedAt":x["dt"],"url":x["link"].replace("stake.com","stake.jp"),
   "image":x["photo"],"sourceName":"Telegram @LowOddSports",
   "oddsChecked":datetime.now(timezone.utc).isoformat(timespec="seconds"),
   "live":False,"finished":True,"result":x["result"]}
 with ThreadPoolExecutor(max_workers=8) as ex: return list(ex.map(build,uniq))


def telegram_upcoming(limit=50,pages=4):
 """Import upcoming/live Telegram bets only when a real Stake link and 1.01-1.07 odds are found."""
 posts=[]; before=None
 for _ in range(pages):
  u="https://t.me/s/LowOddSports"+(f"?before={before}" if before else "")
  try: page=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0"}),timeout=30).read().decode("utf-8","ignore")
  except Exception: break
  ids=[int(x) for x in re.findall(r'data-post="LowOddSports/(\d+)"',page)]
  for b in page.split("tgme_widget_message_wrap")[1:]:
   t=re.search(r'tgme_widget_message_text[^>]*>([\s\S]*?)</div>',b)
   raw=t.group(1) if t else ""
   plain=" ".join(_html.unescape(re.sub("<[^>]+>"," ",raw)).split())
   upper=plain.upper()
   if "FINISHED" in upper or re.search(r"\bWON\b|\bLOST\b|\bVOID\b",upper): continue
   photo=(re.search(r"tgme_widget_message_photo_wrap[^>]*style=\"[^\"]*url\('([^']+)'\)",b) or [None,None])[1]
   # Stake links may be plain text or embedded in a Telegram link button.
   links=re.findall(r"https?://stake\.(?:com|jp)/[^\s\"'<>]+",_html.unescape(b),re.I)
   link=next((x.rstrip(").,;") for x in links if "stake." in x.lower()),None)
   if not link: continue
   dt=(re.search(r'datetime="([^"]+)"',b) or [None,None])[1]
   mid=re.search(r'data-post="[^/]+/(\d+)"',b)
   posts.append({"id":int(mid.group(1)) if mid else 0,"dt":dt,"photo":photo,"link":link,"text":plain})
  if not ids: break
  before=min(ids)
 posts.sort(key=lambda x:x["id"],reverse=True)
 seen=set(); out=[]
 for x in posts:
  if x["link"] in seen: continue
  seen.add(x["link"])
  txt=_ocr(x["photo"]) if x["photo"] else ""
  alltxt=txt+"\n"+x["text"]
  oddsM=re.search(r"(1\.0[1-7])\s*[x\u00d7]?",alltxt,re.I)
  if not oddsM: continue
  odds=float(oddsM.group(1))
  if not 1.01<=odds<=1.07: continue
  raw=[l.strip() for l in txt.split("\n") if l.strip()]
  selection=None
  for i,l in enumerate(raw):
   if "selection" in l.lower() and i+1<len(raw): selection=raw[i+1].strip()
  event="Telegram low odds bet"
  for l in raw:
   m=re.split(r"\bvs\b",l,flags=re.I)
   if len(m)==2 and all(len(p.strip())>=3 for p in m):
    event=m[0].strip()+" vs "+m[1].strip(); break
  if event=="Telegram low odds bet" and selection: event=selection+" — low odds bet"
  sport=_classify(alltxt+" "+event)
  market="LIVE" if re.search(r"\bLIVE\b",alltxt,re.I) else "UPCOMING"
  countdown=re.search(r"STARTS IN\s+((?:\d+\s*D)?\s*(?:\d+\s*H)?\s*(?:\d+\s*M)?)",alltxt,re.I)
  posted=x["dt"] or datetime.now(timezone.utc).isoformat(timespec="seconds")
  starts=posted
  if countdown and countdown.group(1).strip():
   nums=re.findall(r"(\d+)\s*([DHM])",countdown.group(1),re.I)
   mins=sum(int(n)*({"D":1440,"H":60,"M":1}[unit.upper()]) for n,unit in nums)
   try:
    base=datetime.fromisoformat(posted.replace("Z","+00:00"))
    starts=(base+__import__("datetime").timedelta(minutes=mins)).isoformat()
   except Exception: pass
   market="UPCOMING · STARTS IN "+countdown.group(1).strip()
  out.append({"sport":sport,"event":event,"league":"Low Odds For Wager",
   "market":market,"outcome":selection or "Low odds selection","odds":odds,
   "starts":starts,"postedAt":posted,"addedAt":posted,
   "url":x["link"].replace("stake.com","stake.jp"),"image":x["photo"],
   "sourceName":"Telegram @LowOddSports","oddsChecked":datetime.now(timezone.utc).isoformat(timespec="seconds"),
   "live":market=="LIVE","finished":False})
  if len(out)>=limit: break
 return out


def public_match_results(bets):
 """Fetch one public ESPN scoreboard per run, rotating leagues to keep request volume low.
 Match status/score is informational only; it never settles a bet selection."""
 leagues=[
  ("soccer","eng.1"),("basketball","nba"),("hockey","nhl"),("baseball","mlb"),
  ("football","nfl"),("basketball","wnba"),("soccer","usa.1"),("soccer","esp.1"),
  ("soccer","ita.1"),("basketball","mens-college-basketball"),("hockey","mens-college-hockey"),
  ("soccer","uefa.champions")
 ]
 slot=int(datetime.now(timezone.utc).timestamp()//300)%len(leagues)
 sport,league=leagues[slot]
 url=f"https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard"
 try:
  req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0","Accept":"application/json"})
  data=json.load(urllib.request.urlopen(req,timeout=20))
 except Exception as e:
  print("public results unavailable:",type(e).__name__); return
 def norm(s):
  return re.sub(r"[^a-z0-9]+","",str(s).lower())
 events=data.get("events") or []
 for b in bets:
  if b.get("finished"): continue
  event_name=str(b.get("event") or "")
  parts=re.split(r"\\s+(?:vs\\.?|v)\\s+",event_name,flags=re.I)
  if len(parts)!=2: continue
  want={norm(parts[0]),norm(parts[1])}
  for ev in events:
   comps=(ev.get("competitions") or [{}])[0]
   competitors=comps.get("competitors") or []
   names={norm((c.get("team") or {}).get("displayName") or (c.get("team") or {}).get("name") or "") for c in competitors}
   if len(want & names)<2: continue
   status=((ev.get("status") or {}).get("type") or {})
   state=status.get("state") or ""
   score=" – ".join(str(c.get("score","")) for c in sorted(competitors,key=lambda x:0 if x.get("homeAway")=="home" else 1))
   b["publicMatchSource"]="ESPN public scoreboard"
   b["publicMatchStatus"]=status.get("detail") or status.get("description") or state or "Unknown"
   b["publicMatchState"]=state
   if score.strip(" –"): b["publicScore"]=score
   b["publicResultCheckedAt"]=datetime.now(timezone.utc).isoformat(timespec="seconds")
   # Deliberately do not assign WON/LOST from the match score.
   break

if __name__=="__main__":
    try:
        cur=json.load(open("bets.json"))
        now=datetime.now(timezone.utc)
        keep=[]
        for b in cur.get("bets",[]):
            if b.get("finished"): continue
            # Drop Telegram LIVE posts whose recorded start/post time is over 1 hour old.
            # Keep API records and genuine upcoming Telegram entries unchanged.
            if "Telegram" in str(b.get("sourceName","")) and str(b.get("market","")).upper()=="LIVE":
                try:
                    stamp=datetime.fromisoformat(str(b.get("starts") or b.get("postedAt") or "").replace("Z","+00:00"))
                    if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=timezone.utc)
                    if (now-stamp).total_seconds()>3600: continue
                except Exception: pass
            keep.append(b)
    except Exception: keep=[]
    except Exception: keep=[]
    upcoming=telegram_upcoming()
    fin=telegram_finished()
    # Keep only the latest Telegram upcoming entry per Stake URL; preserve API bets.
    merged={b.get("url"):b for b in keep if b.get("url")}
    for b in upcoming: merged[b.get("url")]=b
    combined=list(merged.values())+fin
    public_match_results(combined)
    payload={"bets":combined,"updatedAt":datetime.now(timezone.utc).isoformat(timespec="seconds"),
     "sourceNote":"Stake low odds 1.01-1.07. Upcoming/live and finished results from Telegram @LowOddSports, updated every 5 minutes. Verify odds on stake.jp before betting."}
    json.dump(payload,open("bets.json","w"),indent=1)
    print("kept",len(keep),"telegram upcoming/live",len(upcoming),"finished",len(fin),"WON",sum(b["result"]=="WON" for b in fin),"LOST",sum(b["result"]=="LOST" for b in fin))
