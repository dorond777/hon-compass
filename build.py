"""בונה index.html מתוך template.html ומנתוני גמל-נט (data.gov.il)."""
import json, re, sys, time, datetime, urllib.request, urllib.parse

API = "https://data.gov.il/api/3/action/"

def api(action, **params):
    url = API + action + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": "datagov-external-client"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)["result"]
        except Exception:
            if attempt == 3: raise
            time.sleep(10 * (attempt + 1))

def fetch():
    rows = []
    for res in api("package_show", id="gemelnet")["resources"]:
        if not res.get("datastore_active"): continue
        offset = 0
        while True:
            batch = api("datastore_search", resource_id=res["id"], limit=20000, offset=offset)["records"]
            rows += batch
            offset += len(batch)
            if not batch: break
    return rows

def num(v):
    try: return float(v)
    except (TypeError, ValueError): return None

idx = lambda p: int(p) // 100 * 12 + int(p) % 100 - 1          # YYYYMM -> מספר חודש רץ
label = lambda i: f"{i % 12 + 1}/{i // 12}"
js = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

def swap(html, pattern, new):
    html, n = re.subn(pattern, lambda _: new, html, count=1, flags=re.S)
    if n != 1: sys.exit(f"לא נמצא בתבנית: {pattern}")
    return html

def swap_json(html, marker, value):
    start = html.index(marker) + len(marker)
    _, length = json.JSONDecoder().raw_decode(html[start:])
    return html[:start] + js(value) + html[start + length:]

def build(rows, template):
    data, counts = {}, {}
    for r in rows:
        if r.get("REPORT_PERIOD") and r.get("FUND_ID"):
            data.setdefault(str(int(r["FUND_ID"])), {})[idx(r["REPORT_PERIOD"])] = r
    for months in data.values():
        for i in months: counts[i] = counts.get(i, 0) + 1
    end = max(counts)
    while counts[end] < 0.8 * counts.get(end - 1, 0): end -= 1   # חודש שדווח חלקית
    first = end - 59
    funds, peers = [], {}
    for fid, months in data.items():
        if end not in months: continue
        last = months[end]
        eq = None
        for i in (end, end - 1, end - 2):                       # חשיפה מדווחת כסכום
            m = months.get(i, {})
            s, a = num(m.get("STOCK_MARKET_EXPOSURE")), num(m.get("TOTAL_ASSETS"))
            if s is not None and a:
                eq = round(100 * s / a, 1); break
        series = [num(months.get(i, {}).get("MONTHLY_YIELD")) for i in range(first, end + 1)]
        while series and series[0] is None: series.pop(0)
        funds.append([fid, last["FUND_NAME"].strip(), last["FUND_CLASSIFICATION"].strip(), eq, series])
        public = (last.get("TARGET_POPULATION") or "כלל האוכלוסיה").strip() == "כלל האוכלוסיה"
        sub = (last.get("SUB_SPECIALIZATION") or "").strip()
        if public and sub and "השתלמות" in last["FUND_CLASSIFICATION"]:
            peers[fid] = sub
    if len(funds) < 500 or not peers:
        sys.exit(f"נתונים חשודים ({len(funds)} מסלולים, {len(peers)} בקטגוריות). לא מעדכן.")
    funds.sort(key=lambda f: (f[2], f[1]))

    buttons = [["החודש האחרון", 59, 59], ["12 חודשים", 48, 59], ["3 שנים", 24, 59], ["5 שנים", 0, 59]]
    for year in range(end // 12 - 3, end // 12 + 1):
        a, b = max(year * 12 - first, 0), min(year * 12 + 11 - first, 59)
        buttons.append([str(year), a, b])

    h = swap_json(template, "const BASE=", funds)
    h = swap_json(h, "const PEER=", peers)
    h = swap(h, r"new Date\(2021,11\+i,1\)", f"new Date({first // 12},{first % 12}+i,1)")
    h = swap(h, r"\[\['החודש האחרון'.*?\]\](?=\.map)", js(buttons))
    h = swap(h, r"האחרונה היא \d+/\d+", f"האחרונה היא {label(end)}")
    today = datetime.date.today().strftime("%d/%m/%Y")
    h = swap(h, r"נתונים עד .*?מעצמה\.",
             f"נתונים עד {label(end)}, עודכן ב-{today}, מתוך גמל נט (data.gov.il).")
    # מסלולים שהוזנו ידנית: להזיז כשמתווסף חודש (ההזנות הקיימות הסתיימו ב-11/2026)
    h = swap(h, r"data\.custom\.map\(c=>\(\{\.\.\.c,r:pad\(c\.r\)\}\)\)",
             f"data.custom.map(c=>({{...c,r:pad([...c.r,...Array(Math.max(0,{end}-(c.end??{2026*12+10}))).fill(null)])}}))")
    h = swap(h, r"data\.custom\.push\(\{id,", f"data.custom.push({{end:{end},id,")
    # מסלול שנסגר לא יפיל את האפליקציה
    h = swap(h, r"\$\('out'\)\.hidden=false;", "data.mix=data.mix.filter(m=>track(m.id));$('out').hidden=false;")
    return h, len(funds), label(end)

if __name__ == "__main__":
    html, n, month = build(fetch(), open("template.html", encoding="utf-8").read())
    open("index.html", "w", encoding="utf-8").write(html)
    print(f"{n} מסלולים, עד {month}")
