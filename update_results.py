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

if __name__=="__main__":
    try: cur=json.load(open("bets.json")); keep=[b for b in cur.get("bets",[]) if not b.get("finished")]
    except Exception: keep=[]
    fin=telegram_finished()
    payload={"bets":keep+fin,"updatedAt":datetime.now(timezone.utc).isoformat(timespec="seconds"),
     "sourceNote":"Stake low odds 1.01-1.07. Finished results from Telegram @LowOddSports, updated every 5 minutes. Verify odds on stake.jp before betting."}
    json.dump(payload,open("bets.json","w"),indent=1)
    print("kept",len(keep),"finished",len(fin),"WON",sum(b["result"]=="WON" for b in fin),"LOST",sum(b["result"]=="LOST" for b in fin))
