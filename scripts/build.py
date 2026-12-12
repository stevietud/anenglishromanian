"""Build the An English Romanian site into dist/.

- Copies the static files.
- Generates a Romanian MP3 for every phrase in phrases.json (Microsoft Edge neural voice via edge-tts),
  reusing files already in audio-cache/ so only new phrases are spoken.
- Pulls local (Buzău) and national news headlines into news.json.

Every step is best-effort: if a feed or the voice service fails, the site still deploys
and the page falls back (browser voice for audio, "no headlines" for news).
"""
import asyncio, datetime as dt, json, os, re, shutil, sys, unicodedata
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
CACHE = os.path.join(ROOT, "audio-cache")
VOICE = "ro-RO-AlinaNeural"

FEEDS = {
    "local": [
        ("https://news.google.com/rss/search?q=Buz%C4%83u+when:7d&hl=ro&gl=RO&ceid=RO:ro", "ro"),
    ],
    "national": [
        ("https://news.google.com/rss/search?q=Romania+when:3d&hl=en-GB&gl=GB&ceid=GB:en", "en"),
        ("https://news.google.com/rss?hl=ro&gl=RO&ceid=RO:ro", "ro"),
    ],
}


def slug(text):
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:60]


def copy_static():
    if os.path.exists(DIST):
        shutil.rmtree(DIST)
    os.makedirs(os.path.join(DIST, "audio"))
    for f in ("index.html", "phrases.json", "favicon.svg"):
        if os.path.exists(os.path.join(ROOT, f)):
            shutil.copy(os.path.join(ROOT, f), DIST)
    if os.path.isdir(os.path.join(ROOT, "img")):
        shutil.copytree(os.path.join(ROOT, "img"), os.path.join(DIST, "img"))


async def make_audio():
    try:
        import edge_tts
    except ImportError:
        print("edge-tts not installed; skipping audio")
        return 0
    os.makedirs(CACHE, exist_ok=True)
    phrases = json.load(open(os.path.join(ROOT, "phrases.json"), encoding="utf-8"))
    made = 0
    for p in phrases:
        name = slug(p["ro"]) + ".mp3"
        cached = os.path.join(CACHE, name)
        if not os.path.exists(cached) or os.path.getsize(cached) < 500:
            try:
                await edge_tts.Communicate(p["ro"], VOICE, rate="-10%").save(cached)
                made += 1
            except Exception as e:  # keep going; page falls back to the browser voice
                print("audio failed:", p["ro"], e)
                continue
        shutil.copy(cached, os.path.join(DIST, "audio", name))
    print(f"audio: {made} new, {len(os.listdir(os.path.join(DIST, 'audio')))} total")
    return made


def fetch_news():
    try:
        import feedparser
    except ImportError:
        print("feedparser not installed; skipping news")
        return
    out = {"updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "local": [], "national": []}
    for section, feeds in FEEDS.items():
        seen = set()
        for url, lang in feeds:
            try:
                d = feedparser.parse(url, agent="Mozilla/5.0 (AnEnglishRomanian news reader)")
            except Exception as e:
                print("feed failed:", url, e)
                continue
            for e in d.entries[:25]:
                title = (e.get("title") or "").strip()
                source = (e.get("source") or {}).get("title", "")
                if source and title.endswith(" - " + source):
                    title = title[: -len(source) - 3]
                key = title.lower()[:80]
                if not title or key in seen:
                    continue
                seen.add(key)
                try:
                    when = parsedate_to_datetime(e.get("published")).astimezone(dt.timezone.utc).isoformat(timespec="minutes")
                except Exception:
                    when = None
                link = e.get("link", "")
                if not link.startswith("https://"):
                    continue
                out[section].append({"title": title, "source": source, "link": link, "when": when, "lang": lang})
        out[section].sort(key=lambda x: x["when"] or "", reverse=True)
        out[section] = out[section][:20]
    json.dump(out, open(os.path.join(DIST, "news.json"), "w", encoding="utf-8"), ensure_ascii=False)
    print(f"news: {len(out['local'])} local, {len(out['national'])} national")


def fetch_rates():
    """Official National Bank of Romania (BNR) reference rates: lei per unit of each currency, last 10 days."""
    import urllib.request, xml.etree.ElementTree as ET
    root = None
    for url in ("https://www.bnr.ro/nbrfxrates10days.xml", "https://curs.bnr.ro/nbrfxrates10days.xml",
                "https://www.bnr.ro/nbrfxrates.xml", "https://curs.bnr.ro/nbrfxrates.xml"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AnEnglishRomanian", "Accept": "application/xml,text/xml"})
            data = urllib.request.urlopen(req, timeout=30).read()
            root = ET.fromstring(data.lstrip(b"\xef\xbb\xbf").strip())
            print("rates from", url)
            break
        except Exception as e:
            print("rates source failed:", url, e, (data[:80] if "data" in dir() else b""))
    if root is None:
        return fetch_rates_ecb()
    ns = {"b": root.tag.split("}")[0].strip("{")}
    days = []
    for cube in root.iter("{%s}Cube" % ns["b"]):
        r = {}
        for rate in cube.findall("b:Rate", ns):
            mult = float(rate.get("multiplier", "1"))
            r[rate.get("currency")] = round(float(rate.text) / mult, 4)
        days.append({"date": cube.get("date"), "rates": r})
    days.sort(key=lambda d: d["date"])
    if not days:
        return
    keep = ["GBP", "EUR", "USD", "CHF", "HUF", "MDL"]
    out = {"source": "BNR", "date": days[-1]["date"], "rates": {k: days[-1]["rates"].get(k) for k in keep},
           "history": [{"date": d["date"], "GBP": d["rates"].get("GBP"), "EUR": d["rates"].get("EUR")} for d in days]}
    json.dump(out, open(os.path.join(DIST, "rates.json"), "w"), indent=0)
    print("rates:", out["date"], out["rates"])


def fetch_rates_ecb():
    """Fallback: European Central Bank rates via Frankfurter, converted to lei per unit."""
    import urllib.request, datetime as d
    try:
        end = d.date.today(); start = end - d.timedelta(days=16)
        j = json.loads(urllib.request.urlopen(f"https://api.frankfurter.dev/v1/{start}..{end}?base=RON", timeout=30).read())
    except Exception as e:
        print("ECB rates failed:", e)
        return
    days = sorted(j["rates"].items())[-10:]
    inv = lambda r, c: round(1 / r[c], 4) if r.get(c) else None
    last = days[-1][1]
    out = {"source": "ECB", "date": days[-1][0], "rates": {c: inv(last, c) for c in ["GBP", "EUR", "USD", "CHF", "HUF", "MDL"] if last.get(c)},
           "history": [{"date": k, "GBP": inv(v, "GBP"), "EUR": inv(v, "EUR")} for k, v in days]}
    json.dump(out, open(os.path.join(DIST, "rates.json"), "w"), indent=0)
    print("rates (ECB):", out["date"], out["rates"])


if __name__ == "__main__":
    copy_static()
    if "--no-audio" not in sys.argv:
        asyncio.run(make_audio())
    if "--no-news" not in sys.argv:
        fetch_news()
        fetch_rates()
