# מדידות מהשירות המטאורולוגי – מהקבצים הציבוריים שלו, בלי טוקן ובלי הרשמה.
#   out/stations.json : מדידה אחרונה מכל תחנה (טמפרטורה, לחות, גשם, רוח)
#   out/season.json   : גשם מצטבר מתחילת העונה בכל תחנה, מול הממוצע הרב-שנתי
# רץ ב-GitHub Actions ומתפרסם בענף data, והאפליקציה קוראת משם.
import json, os, re, time, urllib.request
import xml.etree.ElementTree as ET

IMS = "https://ims.gov.il"
UA = {"User-Agent": "Mozilla/5.0 (shamayim weather app)", "Referer": IMS + "/he/RainAccumulated"}

def get(path):
    for k in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(IMS + path, headers=UA), timeout=60) as r:
                return r.read()
        except Exception as e:
            err = e
            time.sleep(3 * (k + 1))
    raise err

def num(v):
    try:
        v = float(v)
        return None if v <= -90 or v > 9000 else v
    except (TypeError, ValueError):
        return None

# שם התחנה בקובץ המדידות (באנגלית) -> מספר התחנה ברשימת תחנות הגשם (שם יש שם בעברית ומיקום)
SID = {"AVNEETAN": 2, "ZEFATHARKENAAN": 3, "HARASHIM": 4, "ELON": 5, "DEIRHANNA": 6, "TAVORKADOORIE": 7,
       "YAVNEEL": 9, "KEFARBLUM": 10, "AYYELETHASHAHAR": 11, "AFULANIRHAEMEQ": 13, "HAIFAUNIVERSITY": 15,
       "ENHASHOFET": 16, "HADERAPORT": 19, "ENKARMEL": 24, "ENHAHORESH": 25, "BETDAGAN": 26, "NEGBA": 27,
       "BESORFARM": 28, "ZEMAH": 29, "EDENFARM": 31, "SEDEELIYYAHU": 32, "GILGAL": 33, "JERUSALEMCENTRE": 34,
       "MAALEADUMMIM": 37, "ROSHZURIM": 38, "SHANI": 39, "BETJIMAL": 41, "BEITJIMAL": 41, "METZOKEDRAGOT": 95, "QARNESHOMERON": 35, "MEROMGOLANPICMAN": 1, "BEERSHEVABGU": 503, "NETIVHALAMEDHE": 42, "GAT": 43,
       "ARAD": 44, "SEDEBOQER": 47, "MIZPERAMON": 48, "SEDOM": 50, "HAZEVA": 51, "PARAN": 52, "YOTVATA": 53,
       "ELAT": 54, "EILAT": 54, "AFEQ": 58, "ARIEL": 59, "ASHALIM": 60, "AVDAT": 61, "BETHAARAVA": 62,
       "BETZAYDA": 63, "DAFNA": 64, "DOROT": 65, "ESHHAR": 66, "EZUZ": 67, "GAMLA": 68, "HAFEZHAYYIM": 69,
       "HARHARASHA": 70, "ITAMAR": 71, "KEFARGILADI": 72, "MAALEGILBOA": 73, "NAHSHON": 74, "NEOTSMADAR": 75,
       "NIZZAN": 76, "TELYOSEF": 77, "ZOMETHANEGEV": 78, "ZOVA": 79, "HAKFARHAYAROK": 82, "TELAVIVCOAST": 83,
       "AMMIAD": 85, "ASHDODPORT": 86, "ASHQELONPORT": 87, "GALED": 88, "HAIFAREFINERIES": 89,
       "HAIFATECHNION": 90, "KEFARNAHUM": 92, "LAHAV": 93, "MASSADA": 94, "MEZOKEDRAGOT": 95,
       "QEVUZATYAVNE": 96, "ROSHHANIQRA": 97, "SHAVEZIYYON": 98, "ZIKHRONYAAQOV": 99, "NEVATIM": 222}

os.makedirs("out", exist_ok=True)
info = {}
for s in json.loads(get("/he/rain_stations_data"))["data"].values():
    la, lo = num(s.get("lat")), num(s.get("lon"))
    if la and lo:
        info[int(s["sid"])] = {"name": s["name"].strip(), "lat": round(la, 4), "lon": round(lo, 4)}
print("station list:", len(info))

def save(name, obj):
    with open("out/" + name, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))

# --- מדידות אחרונות (השעון בקובץ הוא שעון חורף קבוע, UTC+2) ---
def observations():
    last = {}
    for o in ET.fromstring(get("/sites/default/files/ims_data/xml_files/imslasthour.xml")).iter("Observation"):
        g = lambda k: (o.findtext(k) or "").strip()
        n = g("stn_name")
        if num(g("TD")) is None or (n in last and last[n]["time"] >= g("time_obs") + "+02:00"):
            continue
        last[n] = {"time": g("time_obs") + "+02:00", "t": num(g("TD")), "rh": num(g("RH")),
                   "rain": num(g("Rain")), "ws": num(g("WS")), "wd": num(g("WD"))}
    out, miss = [], []
    for n, o in last.items():
        sid = SID.get(re.sub(r"(_?1M|[^A-Z])", "", n.upper()))
        if sid in info:
            out.append({"id": sid, **info[sid], **o})
        else:
            miss.append(n)
    print("observations:", len(out), "| no location for:", ", ".join(sorted(miss)))
    if out:
        save("stations.json", {"stations": out})

# --- גשם מתחילת העונה (הערכים בעשיריות מ"מ) ---
def season():
    d = json.loads(get("/he/rain_accum"))["data"]
    day = max(d["rain_accumulated_map"])
    out = []
    for sid, r in d["rain_accumulated_map"][day].items():
        ra, i = num(r.get("RA")), info.get(int(sid))
        # תחנה "ידנית" יושבת ליד האוטומטית באותו מקום – מספיקה אחת
        if ra is None or not i or i["name"].endswith("ידנית"):
            continue
        out.append({**i, "mm": round(ra / 10), "pct": num(r.get("RPP")), "day": round((num(r.get("RD")) or 0) / 10, 1)})
    print("season rain:", day, len(out))
    if out:
        save("season.json", {"date": day, "from": d.get("season_start"), "stations": out})

for f in (observations, season):
    try:
        f()
    except Exception as e:
        print("error", f.__name__, e)
