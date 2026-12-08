# מדידות אמיתיות מתחנות השירות המטאורולוגי (IMS Envista).
# רץ ב-GitHub Actions, שומר out/stations.json שמתפרסם בענף data, והאפליקציה קוראת משם.
# צריך טוקן אישי מהשירות המטאורולוגי בסוד IMS_TOKEN. בלי טוקן – לא עושה כלום.
import json, os, urllib.request, concurrent.futures as cf

TOKEN = os.environ.get("IMS_TOKEN", "").strip()
BASE = "https://api.ims.gov.il/v1/envista/"

def get(path):
    req = urllib.request.Request(BASE + path, headers={"Authorization": f"ApiToken {TOKEN}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

def num(v):
    try:
        v = float(v)
        return None if v < -90 or v > 900 else v
    except (TypeError, ValueError):
        return None

def latest(s):
    try:
        rows = get(f"stations/{s['stationId']}/data/latest").get("data") or []
    except Exception as e:
        print("skip", s.get("name"), e)
        return None
    if not rows:
        return None
    row = rows[-1]
    ch = {c.get("name"): num(c.get("value")) for c in row.get("channels", []) if c.get("valid", True)}
    if ch.get("TD") is None:
        return None
    loc = s.get("location") or {}
    return {"id": s["stationId"], "name": s.get("name"), "lat": num(loc.get("latitude")), "lon": num(loc.get("longitude")),
            "time": row.get("datetime"), "t": ch.get("TD"), "rh": ch.get("RH"), "rain": ch.get("Rain"),
            "ws": ch.get("WS"), "wd": ch.get("WD")}

if not TOKEN:
    print("IMS_TOKEN not set – skipping")
    raise SystemExit(0)

stations = [s for s in get("stations") if s.get("active")]
with cf.ThreadPoolExecutor(6) as ex:
    out = [x for x in ex.map(latest, stations) if x and x["lat"] is not None]
os.makedirs("out", exist_ok=True)
with open("out/stations.json", "w", encoding="utf-8") as f:
    json.dump({"stations": out}, f, ensure_ascii=False)
print("stations:", len(out))
