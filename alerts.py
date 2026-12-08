# התראות מזג אוויר לטלפון גם כשהאפליקציה סגורה.
# רץ ב-GitHub Actions כל 15 דקות ושולח התראה לאפליקציית ntfy בטלפון.
import json, os, urllib.request, datetime as dt

TOPIC = os.environ.get("NTFY_TOPIC", "").strip()
PLACES = os.environ.get("PLACES", "ראשון לציון:31.964:34.804")
TEST = os.environ.get("TEST") == "1"
MORNING = os.environ.get("MORNING_HOUR", "6")  # שעת תקציר הבוקר (שעון ישראל)

def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)

def send(title, msg, tags, prio=3):
    print("->", title, "|", msg)
    if not TOPIC:
        return
    body = json.dumps({"topic": TOPIC, "title": title, "message": msg, "tags": tags, "priority": prio}).encode()
    urllib.request.urlopen(urllib.request.Request("https://ntfy.sh/", body, {"Content-Type": "application/json"}), timeout=30)

def first(times, vals, now, test):
    for t, v in zip(times, vals):
        if t > now and v is not None and test(v):
            return t
    return None

def mins(a, b):
    return (a - b).total_seconds() / 60

def check(name, lat, lon):
    q = f"latitude={lat}&longitude={lon}&timezone=Asia%2FJerusalem"
    w = get(f"https://api.open-meteo.com/v1/forecast?{q}&forecast_days=2&wind_speed_unit=kmh"
            "&current=temperature_2m,precipitation,weather_code"
            "&minutely_15=precipitation&forecast_minutely_15=12"
            "&hourly=weather_code,wind_gusts_10m,precipitation"
            "&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,uv_index_max,wind_gusts_10m_max")
    try:
        aq = get(f"https://air-quality-api.open-meteo.com/v1/air-quality?{q}&current=pm10")["current"]["pm10"]
    except Exception:
        aq = None
    P = lambda s: dt.datetime.fromisoformat(s)
    now = dt.datetime.now(dt.timezone(dt.timedelta(seconds=w["utc_offset_seconds"]))).replace(tzinfo=None, second=0, microsecond=0)
    m = w["minutely_15"]; mt = [P(t) for t in m["time"]]
    h = w["hourly"]; ht = [P(t) for t in h["time"]]
    d = w["daily"]
    c = w["current"]
    sent = 0

    # גשם מתקרב: מתריע פעם אחת, כשהגשם צפוי בעוד 10-25 דקות
    wet_now = (c["precipitation"] or 0) >= 0.1
    if not wet_now:
        t = first(mt, m["precipitation"], now, lambda v: v >= 0.1)
        if t and (10 <= mins(t, now) < 25 or TEST):
            send(f"☔ גשם בדרך · {name}", f"גשם צפוי בעוד כ-{round(mins(t, now)/5)*5} דקות", ["umbrella"], 4); sent += 1
    # סופת רעמים / רוח חזקה / גשם עז: שעה לפני
    for test, title, msg, tag in [
        (lambda i: h["weather_code"][i] >= 95, "⚡ סופת רעמים מתקרבת", "סופת רעמים צפויה בעוד כשעה. זהירות מברקים", "zap"),
        (lambda i: h["wind_gusts_10m"][i] >= 60, "💨 רוח חזקה", "משבי רוח מעל 60 קמ\"ש בעוד כשעה", "dash"),
        (lambda i: h["precipitation"][i] >= 6, "🌊 גשם עז", "גשם עז צפוי בעוד כשעה. חשש להצפות בכבישים", "warning"),
    ]:
        for i, t in enumerate(ht):
            if t > now and test(i):
                if 45 <= mins(t, now) < 60:
                    send(f"{title} · {name}", msg, [tag], 4); sent += 1
                break
    # תקציר בוקר
    if (now.hour == int(MORNING) and now.minute < 15) or TEST:
        tmax, tmin, pr, uv = d["temperature_2m_max"][0], d["temperature_2m_min"][0], d["precipitation_probability_max"][0] or 0, d["uv_index_max"][0] or 0
        parts = [f"{round(tmin)}°–{round(tmax)}°", f"גשם {pr}%" + (f" ({d['precipitation_sum'][0]:.1f} מ\"מ)" if pr >= 30 else "")]
        warn = []
        if pr >= 50: warn.append("לקחת מטרייה")
        if (d["wind_gusts_10m_max"][0] or 0) >= 50: warn.append(f"משבים עד {round(d['wind_gusts_10m_max'][0])} קמ\"ש")
        if aq is not None and aq >= 130: warn.append(f"אבק באוויר (PM10 {round(aq)})")
        if tmax >= 35: warn.append("עומס חום")
        if d["temperature_2m_min"][1] <= 2: warn.append("חשש לקרה בלילה")
        if uv >= 8: warn.append(f"UV גבוה ({uv:.0f})")
        send(f"🌤️ בוקר טוב · {name}", " · ".join(parts) + ("\n⚠️ " + " · ".join(warn) if warn else ""), ["sunny"], 3); sent += 1
    print(name, now, "sent", sent)

for p in PLACES.split(";"):
    n, la, lo = p.split(":")
    try:
        check(n.strip(), float(la), float(lo))
    except Exception as e:
        print("error", n, e)
