# התראות מזג אוויר לטלפון (ntfy) גם כשהאפליקציה סגורה.
# GitHub מריץ את זה רק פעם בכמה שעות, לכן:
#  * כל ריצה מסתכלת כמה שעות קדימה ולא רק על השעה הקרובה
#  * כשיש גשם בסביבה הריצה נשארת ערה ובודקת את המכ"ם כל 10 דקות
#  * מה שכבר נשלח נבדק מול ntfy עצמו, כדי שלא תגיע אותה התראה פעמיים
import datetime as dt, io, json, math, os, time, urllib.request
from zoneinfo import ZoneInfo

TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
# שם:קו רוחב:קו אורך. אפשר כמה נקודות לאותו שם (דרך): שם:lat:lon:lat:lon
PLACES = os.environ.get("PLACES", "ראשון לציון:31.964:34.804")
TEST = os.environ.get("TEST") == "1"
MORNING = (os.environ.get("MORNING_TIME") or "07:30").strip()
WATCH_HOURS = float(os.environ.get("WATCH_HOURS", "5"))
TZ = ZoneInfo("Asia/Jerusalem")
IMS = "https://ims.gov.il"

RAIN, SOON, END = "☔ גשם מתקרב", "🌧️ גשם צפוי היום", "🌤️ הגשם נגמר"

def local_now():
    return dt.datetime.now(TZ).replace(tzinfo=None)

def fetch(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (shamayim weather app)", "Referer": IMS + "/he/RadarSatellite"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

def get(url):
    return json.loads(fetch(url))

def places():
    out = []
    for p in PLACES.split(";"):
        a = p.split(":")
        v = [float(x) for x in a[1:]]
        out.append({"name": a[0].strip(), "pts": list(zip(v[::2], v[1::2]))})
    return out

# ---------- שליחה בלי כפילויות ----------
history = []   # (זמן, כותרת, טקסט)

def load_history():
    if not TOPIC:
        return
    try:
        for line in fetch(f"https://ntfy.sh/{TOPIC}/json?poll=1&since=12h").decode().splitlines():
            m = json.loads(line)
            if m.get("event") == "message":
                history.append((m["time"], m.get("title", ""), m.get("message", "")))
    except Exception as e:
        print("history unavailable:", e)

def last(title, place):
    return max((t for t, a, b in history if a.startswith(title) and place in b), default=0)

def send(title, lines, tags, prio=3, hours=6):
    """lines: [(מקום, טקסט)] – הודעה אחת לכל המקומות; מדלג על מקום שכבר קיבל אותה לאחרונה"""
    now = time.time()
    lines = [(p, x) for p, x in lines if TEST or now - last(title, p) > hours * 3600]
    if not lines:
        return
    msg = "\n".join(f"{p}: {x}" for p, x in lines)
    print("->", title, "|", msg.replace("\n", " / "))
    if TOPIC:
        body = json.dumps({"topic": TOPIC, "title": title, "message": msg, "tags": tags, "priority": prio}).encode()
        urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/", body, {"Content-Type": "application/json"}), timeout=30)
    history.append((now, title, msg))

# ---------- מכ"ם השירות המטאורולוגי ----------
S, W_, N, E_ = 29.44687, 31.76629, 34.53190, 37.86481      # גבולות התמונה
merc = lambda la: math.log(math.tan(math.pi / 4 + math.radians(la) / 2))
GRID = 470                                                 # כ-1.2 ק"מ לתא

def cell(la, lo):
    return ((merc(N) - merc(la)) / (merc(N) - merc(S)) * GRID, (lo - W_) / (E_ - W_) * GRID)

def rain_mask(png):
    """איפה יורד גשם (0.2 מ"מ/שעה ומעלה). הכחול הכי חלש בסרגל הוא רעש ולא נספר"""
    import numpy as np
    from PIL import Image
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA").resize((940, 940), 0)).astype(int)
    noise = (abs(a[..., 0] - 0x01) < 30) & (abs(a[..., 1] - 0x65) < 30) & (abs(a[..., 2] - 0xEF) < 30)
    m = (a[..., 3] > 60) & ~noise
    return m.reshape(GRID, 2, GRID, 2).sum((1, 3)) >= 2

def motion(old, new, minutes):
    """לאן הגשם זז (תאים לדקה): ההזזה שמתאימה הכי טוב בין שתי תמונות"""
    import numpy as np
    if old.sum() < 40 or new.sum() < 40:
        return 0.0, 0.0
    c = np.fft.irfft2(np.fft.rfft2(new.astype(float)) * np.conj(np.fft.rfft2(old.astype(float))), s=new.shape)
    r = int(min(60, minutes * 1.6))                        # עד כ-115 קמ"ש
    c = np.roll(c, (r, r), (0, 1))[: 2 * r + 1, : 2 * r + 1]
    y, x = np.unravel_index(c.argmax(), c.shape)
    return (y - r) / minutes, (x - r) / minutes

def wet_at(mask, y, x, r=2):
    y, x = int(round(y)), int(round(x))
    if not (r <= y < GRID - r and r <= x < GRID - r):
        return False
    return mask[y - r:y + r + 1, x - r:x + r + 1].sum() >= 4

def forecast_point(mask, v, la, lo):
    """(יורד עכשיו?, בעוד כמה דקות מתחיל, או None)"""
    y, x = cell(la, lo)
    if wet_at(mask, y, x):
        return True, 0
    for t in range(5, 65, 5):
        if wet_at(mask, y - v[0] * t, x - v[1] * t):
            return False, t
    return False, None

def radar():
    """{'mask','v','age'} או None אם המכ"ם לא זמין"""
    try:
        fr = get(IMS + "/he/radar_satellite")["data"]["types"]["IMSRadar"]
        fr = sorted((dt.datetime.fromisoformat(f["forecast_time"]), f["file_name"]) for f in fr if f["file_name"].endswith("_0.png"))
        t1, f1 = fr[-1]
        age = (local_now() - t1).total_seconds() / 60
        if age > 40:
            print("radar is old:", round(age), "min")
            return None
        t0, f0 = min(fr, key=lambda f: abs((t1 - f[0]).total_seconds() - 1500))
        new, old = rain_mask(fetch(IMS + f1)), rain_mask(fetch(IMS + f0))
        m = (t1 - t0).total_seconds() / 60
        return {"mask": new, "v": motion(old, new, m) if m else (0.0, 0.0), "age": max(0, age)}
    except Exception as e:
        print("radar unavailable:", e)
        return None

# ---------- בדיקת תחזית ----------
def forecast(p):
    la, lo = p["pts"][len(p["pts"]) // 2]
    return get(f"https://api.open-meteo.com/v1/forecast?latitude={la}&longitude={lo}&timezone=Asia%2FJerusalem&forecast_days=2&wind_speed_unit=kmh"
               "&hourly=weather_code,wind_gusts_10m,precipitation,precipitation_probability"
               "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,uv_index_max,wind_gusts_10m_max")

def ahead(w, hours):
    now, h = local_now(), w["hourly"]
    for i, t in enumerate(h["time"]):
        t = dt.datetime.fromisoformat(t)
        if now - dt.timedelta(hours=1) < t <= now + dt.timedelta(hours=hours):
            yield t, {k: (h[k][i] or 0) for k in h if k != "time"}

rainy = lambda x: (x["precipitation"] >= 0.1 and x["precipitation_probability"] >= 30) or x["precipitation_probability"] >= 55

def morning_at():
    h, m = (int(x) for x in (MORNING.split(":") + ["0"])[:2])
    return local_now().replace(hour=h, minute=m, second=0, microsecond=0)

def morning(P, F):
    late = (local_now() - morning_at()).total_seconds() / 60
    if not (0 <= late < 210 or TEST):
        return
    lines = []
    for p in P:
        if len(p["pts"]) > 1 or p["name"] not in F:
            continue
        d = F[p["name"]]["daily"]
        pr, uv, gust = d["precipitation_probability_max"][0] or 0, d["uv_index_max"][0] or 0, d["wind_gusts_10m_max"][0] or 0
        x = [f"{round(d['temperature_2m_min'][0])}°–{round(d['temperature_2m_max'][0])}°",
             f"גשם {pr}%" + (f" ({d['precipitation_sum'][0]:.1f} מ\"מ)" if pr >= 30 else "")]
        if pr >= 50: x.append("לקחת מטרייה")
        if gust >= 50: x.append(f"משבים עד {round(gust)} קמ\"ש")
        if d["temperature_2m_max"][0] >= 35: x.append("חם מאוד")
        if d["temperature_2m_min"][1] <= 2: x.append("חשש לקרה בלילה")
        if uv >= 8: x.append(f"UV גבוה ({uv:.0f})")
        lines.append((p["name"], " · ".join(x)))
    send("🌅 בוקר טוב", lines, ["sunny"], 3, 11)

def tick(P, F, was_wet):
    """בדיקה אחת. מחזיר True אם כדאי להישאר ערים"""
    morning(P, F)
    watch, near, soon, end = False, [], [], []
    haz = {"⚡ סופת רעמים צפויה": (lambda x: x["weather_code"] >= 95, "זהירות מברקים", "zap"),
           "💨 רוח חזקה צפויה": (lambda x: x["wind_gusts_10m"] >= 60, "משבים מעל 60 קמ\"ש", "dash"),
           "🌊 גשם עז צפוי": (lambda x: x["precipitation"] >= 6, "חשש להצפות בכבישים", "warning")}
    hazards = {k: [] for k in haz}
    R = radar()
    if R:
        print(f"radar: age {R['age']:.0f} min, wet cells {int(R['mask'].sum())}, motion {R['v'][1]*73:.0f} km/h east, {-R['v'][0]*73:.0f} km/h north")
    for p in P:
        name, route = p["name"], len(p["pts"]) > 1
        hours = list(ahead(F[name], 6)) if name in F else []
        wet = eta = None
        if R:
            r = [forecast_point(R["mask"], R["v"], *q) for q in p["pts"]]
            wet = any(a for a, _ in r)
            e = [b for a, b in r if not a and b is not None]
            eta = None if wet or not e else min(e)
            if eta is not None:
                eta = max(5, 5 * round((eta - R["age"]) / 5))   # התמונה כבר בת כמה דקות
                near.append((name, f"בעוד כ-{eta} דקות לפי המכ\"ם", route))
            y, x = cell(*p["pts"][0])
            y, x = int(y), int(x)
            watch |= bool(R["mask"][max(0, y - 80):y + 80, max(0, x - 80):x + 80].sum() > 60)   # גשם ברדיוס כ-100 ק"מ
        first = next((t for t, x in hours if t > local_now() and rainy(x)), None)
        watch |= any(rainy(x) for _, x in hours)
        if first and not wet and eta is None and not route and name not in was_wet and time.time() - last(RAIN, name) > 4 * 3600:
            soon.append((name, f"סביב {first:%H:%M}", False))
        # סיום גשם: ירד, ועכשיו שתי בדיקות יבשות ברצף ושום דבר לא בדרך
        if R:
            if wet:
                was_wet[name] = 0
            elif name in was_wet and eta is None:
                was_wet[name] += 1
                if was_wet[name] >= 2:
                    del was_wet[name]
                    back = f"אולי יחזור סביב {first:%H:%M}" if first else "לא צפוי עוד בשעות הקרובות"
                    end.append((name, back, route))
        if not route:
            for k, (test, txt, _) in haz.items():
                t = next((t for t, x in hours if test(x)), None)
                if t:
                    hazards[k].append((name, f"{'בשעה הזו' if t <= local_now() else f'סביב {t:%H:%M}'}. {txt}"))
    # הדרך מוזכרת רק כשהיא מוסיפה משהו, כלומר כשאף אחד מהמקומות עצמם לא בהתראה
    trim = lambda L: [(a, b) for a, b, r in L if not r or all(z[2] for z in L)]
    # אחרי שהגשם נגמר מותר להתריע שוב על גשם חדש
    fresh = [x for x in near if last(END, x[0]) > last(RAIN, x[0])]
    send(RAIN, trim(fresh), ["umbrella"], 4, 0.5)
    send(RAIN, trim([x for x in near if x not in fresh]), ["umbrella"], 4, 4)
    send(SOON, trim(soon), ["cloud"], 3, 8)
    send(END, trim(end), ["sun_behind_small_cloud"], 3, 1)
    for k, L in hazards.items():
        send(k, L, [haz[k][2]], 4, 10)
    return watch

def main():
    P, F, F_at, t0 = places(), {}, 0, time.time()
    load_history()
    # גשם שכבר התחלנו לעקוב אחריו בריצה קודמת
    was_wet = {p["name"]: 0 for p in P if time.time() - last(RAIN, p["name"]) < 4 * 3600 and last(RAIN, p["name"]) > last(END, p["name"])}
    idle = 0
    while True:
        if time.time() - F_at > 1800:
            for p in P:
                try:
                    F[p["name"]] = forecast(p)
                except Exception as e:
                    print("forecast error", p["name"], e)
            F_at = time.time()
        try:
            watch = tick(P, F, was_wet)
        except Exception as e:
            print("error", repr(e)); watch = False
        to_morning = (morning_at() - local_now()).total_seconds() / 60
        idle = 0 if watch or was_wet or 0 < to_morning < 95 else idle + 1
        print(f"{local_now():%H:%M} watch={watch} idle={idle}", flush=True)
        if TEST or idle >= 1 or time.time() - t0 > WATCH_HOURS * 3600:
            return
        time.sleep(min(600, max(30, to_morning * 60 + 5)) if to_morning > 0 else 600)

if __name__ == "__main__":
    main()
