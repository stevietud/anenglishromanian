"""Download photos listed in images.json from Wikimedia Commons into img/, with credits.

Each entry: {"key": "...", "titles": ["en:Page", "ro:Pagină"], "file": "optional exact Commons file name"}.
For each key we take the lead photo of the first Wikipedia page that has a usable Commons photo
(skipping maps, coats of arms, logos and SVGs), or the Commons file given in "file".
Images already downloaded are kept unless their entry changes. Credits go to img/credits.json.
"""
import io, json, os, re, sys, time, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, "img")
UA = "AnEnglishRomanian/1.0 (https://romanian.stevecunningham.org; site build script)"
BAD = re.compile(r"(map|harta|hartă|locator|location|stema|coat|arms|logo|flag|steag|svg|diagram|sigla)", re.I)


def get(url, raw=False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
                return data if raw else json.loads(data)
        except Exception as e:
            if attempt == 2:
                print("  fetch failed:", url[:120], e)
                return None
            time.sleep(2)


def strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


def commons_info(fname):
    q = urllib.parse.urlencode({"action": "query", "titles": "File:" + fname, "prop": "imageinfo",
                                "iiprop": "url|extmetadata|mime", "iiurlwidth": 1400, "format": "json"})
    j = get("https://commons.wikimedia.org/w/api.php?" + q)
    if not j:
        return None
    for p in j.get("query", {}).get("pages", {}).values():
        ii = (p.get("imageinfo") or [None])[0]
        if not ii or ii.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            return None
        md = ii.get("extmetadata", {})
        return {"url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl"),
                "artist": strip_html(md.get("Artist", {}).get("value", "")) or "Unknown",
                "license": strip_html(md.get("LicenseShortName", {}).get("value", "")), "file": fname}
    return None


def lead_file(title):
    lang, _, t = title.partition(":")
    j = get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(t.replace(" ", "_")))
    src = ((j or {}).get("originalimage") or {}).get("source")
    if not src:
        return None
    return urllib.parse.unquote(src.split("/")[-1])


def search_file(text):
    q = urllib.parse.urlencode({"action": "query", "list": "search", "srnamespace": 6, "srlimit": 10,
                                "srsearch": text + " filetype:bitmap", "format": "json"})
    j = get("https://commons.wikimedia.org/w/api.php?" + q)
    for h in (j or {}).get("query", {}).get("search", []):
        f = h["title"][5:]
        if not BAD.search(f) and f.lower().endswith((".jpg", ".jpeg")):
            yield f


def candidates(entry):
    if entry.get("search"):
        yield from search_file(entry["search"])
    if entry.get("file"):
        yield entry["file"].removeprefix("File:")
        return
    for t in entry["titles"]:
        f = lead_file(t)
        if f and not BAD.search(f):
            yield f
    for t in entry["titles"][:1]:
        yield from search_file(t.partition(":")[2])


def save(info, path):
    from PIL import Image
    data = get(info["url"], raw=True)
    if not data:
        return False
    im = Image.open(io.BytesIO(data)).convert("RGB")
    im.thumbnail((1400, 1400))
    if im.width < 500:
        return False
    im.save(path, "JPEG", quality=80, optimize=True, progressive=True)
    return True


def main():
    os.makedirs(IMG, exist_ok=True)
    cpath = os.path.join(IMG, "credits.json")
    credits = json.load(open(cpath)) if os.path.exists(cpath) else {}
    entries = json.load(open(os.path.join(ROOT, "images.json"), encoding="utf-8"))
    force = "--force" in sys.argv
    for e in entries:
        k, path = e["key"], os.path.join(IMG, e["key"] + ".jpg")
        sig = json.dumps([e.get("file"), e.get("search"), e["titles"]], ensure_ascii=False)
        if not force and os.path.exists(path) and credits.get(k, {}).get("sig") == sig:
            continue
        print("•", k)
        for f in candidates(e):
            info = commons_info(f)
            if info and save(info, path):
                info["sig"] = sig
                credits[k] = info
                print("  ->", f, "|", info["artist"][:60], "|", info["license"])
                break
        else:
            print("  !! no usable photo for", k)
        time.sleep(0.5)
    json.dump(credits, open(cpath, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def review(keys_and_queries):
    """Save up to 8 small candidate thumbnails per query into review/ so a person can pick one."""
    from PIL import Image
    out = os.path.join(ROOT, "review")
    os.makedirs(out, exist_ok=True)
    listing = {}
    for kq in [x.strip() for x in " ".join(keys_and_queries).split(";") if "=" in x]:
        key, q = kq.split("=", 1)
        listing[key] = []
        for i, f in enumerate(list(search_file(q))[:8]):
            info = commons_info(f)
            if not info:
                continue
            data = get(info["url"], raw=True)
            if not data:
                continue
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im.thumbnail((360, 360))
            im.save(os.path.join(out, f"{key}-{i}.jpg"), "JPEG", quality=75)
            listing[key].append({"n": i, "file": f})
    json.dump(listing, open(os.path.join(out, "list.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    if "--review" in sys.argv:
        review(sys.argv[sys.argv.index("--review") + 1:])
    else:
        main()
