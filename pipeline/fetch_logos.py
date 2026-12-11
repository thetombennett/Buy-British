"""Collect a logo for every brand listed on BuyBritish, from the brand's own website.

    python fetch_logos.py ../logos              # run by the daily refresh job

For each listed brand (from brands.py) without a logo yet, it finds the brand's website and
takes the logo the site itself publishes, in this order:
  1. the logo named in the site's structured data (JSON-LD "logo"),
  2. an image in the page header or navigation marked as the logo (class, id, alt or file name),
  3. the site's app icon (apple-touch-icon), or a large favicon.
Badges are never taken: payment cards, awards, certifications, social media, reviews.

Where the website comes from:
  - logo_sites.json overrides (keyed by brand name): {"site": "https://..."}, {"logo": "https://..."}
    to name the exact image, or {"skip": true} to keep a brand's monogram (e.g. if it asks us
    not to show its logo),
  - the brand's rating source in brands.py, when that is the brand's own site,
  - otherwise likely addresses (brandname.co.uk, brandname.com, ...). A guessed site is only
    used if its page title names the brand and it is not a parked or for-sale domain.

Image rules (as for the site's own logo): small files sized for display. Each logo is trimmed,
fitted into a 144 x 144 px square (the brand tile is 72 px, so this is sharp on 2x screens)
with padding, and saved as logos/<slug>.webp (WebP, about 3-10 KB) plus logos/<slug>.png as a
fallback. A light logo (white, made for a dark header) is placed on navy so it stays visible.

Results go in logos.json. A brand whose logo could not be found is retried after 14 days.
"""
import io
import json
import re
import sys
import time
from concurrent.futures import TimeoutError
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from PIL import Image, ImageChops

import brands

HERE = Path(__file__).parent
STATE = HERE / "logos.json"
OVERRIDES = HERE / "logo_sites.json"
SIZE, PAD = 144, 14
NAVY = (14, 47, 90)
RETRY_DAYS = 14
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0 Safari/537.36 BuyBritishLogoBot (+https://buybritish.co)",
      "Accept-Language": "en-GB,en;q=0.9"}
BADGE = re.compile(r"payment|visa|mastercard|amex|klarna|paypal|apple-?pay|google-?pay|trustpilot|feefo|reviews?\b|"
                   r"award|badge|certif|b-?corp|soil-?association|vegan-?society|fair-?trade|organic-?logo|"
                   r"instagram|facebook|twitter|tiktok|youtube|pinterest|linkedin|flag|cart|basket|search|"
                   r"menu|close|arrow|chevron|loader|spinner|placeholder|no-?image|partner|stockist|as-seen|press|vegan|"
                   r"ocado|waitrose|sainsbury|tesco|amazon|bluesky|threads|regulator|google|gift-?card|"
                   r"accreditation|member|living-?wage|carbon|planet|1-?percent|great-?taste|cruelty|leaping-?bunny|"
                   r"cheese-?makers|association|guild|society", re.I)
# Shops, news sites and directories that rate sources often point to: never a brand's own website.
NOT_BRAND_SITES = re.compile(r"farmfetch|ethicalsuperstore|greentulip|wikipedia|betterfood|bdaily|vegconomist|"
                             r"bcorporation|companieshouse|find-and-update|ocado|amazon|etsy|ebay|"
                             r"shopify|nosh\.com|thecwordmag|teaandcoffee|greatbritishchefs|ethicalconsumer|"
                             r"specialityfood|retailtimes|thepinknews|printweek|familybusinessunited", re.I)
PARKED = re.compile(r"\bfor sale\b|domain (is )?for sale|buy this domain|parked|godaddy|sedo|hugedomains|dan\.com|"
                    r"this domain|coming soon|under construction|website expired", re.I)
SKIP_WORDS = {"the", "and", "of", "co", "company", "ltd", "limited", "uk", "british", "by", "&"}


def slug(text):  # the same as build_site.slug, so the site finds the files
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def tokens(name):
    name = re.sub(r"['’]s\b", "s", name.lower())
    return [t for t in re.findall(r"[a-z0-9]+", name) if t not in SKIP_WORDS]


def listed_brands():
    """name -> source URL for every brand with a medal rating."""
    out = {}
    for v in brands.BRANDS.values():
        entries = v["makers"].values() if "makers" in v else [v]
        for m in entries:
            if m and m.get("tier") in ("gold", "silver", "bronze"):
                out.setdefault(m["name"], m.get("site") or m.get("source", ""))
    return out


def own_site(name, url):
    """True when the URL is the brand's own website: its domain holds the brand's whole name."""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if not host or NOT_BRAND_SITES.search(host):
        return False
    joined = host.replace("-", "").replace(".", "")
    t = [w for w in tokens(name) if len(w) > 1]
    return bool(t) and "".join(t) in joined


def guesses(name):
    t = tokens(name)
    if not t:
        return []
    joins = {"".join(t), "-".join(t)}
    return [f"https://www.{j}{tld}" for j in joins for tld in (".co.uk", ".com", ".uk")]


def get(url, **kw):
    return requests.get(url, headers=UA, timeout=kw.pop("timeout", 10), allow_redirects=True, **kw)


def names_brand(html, name):
    soup = BeautifulSoup(html[:200000], "html.parser")
    bits = [soup.title.get_text(" ") if soup.title else ""]
    for prop in ("og:site_name", "og:title", "application-name"):
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if tag and tag.get("content"):
            bits.append(tag["content"])
    text = " ".join(bits).lower()
    if PARKED.search(text) or PARKED.search(html[:5000]):
        return False
    compact = re.sub(r"[^a-z0-9]", "", text)
    sig = [t for t in tokens(name) if len(t) > 2][:3] or tokens(name)[:1]
    return bool(sig) and all(t in compact for t in sig)


def find_site(name, source, override):
    if override.get("site"):
        return override["site"]
    if source and own_site(name, source):
        u = urlparse(source)
        return f"{u.scheme}://{u.netloc}/"
    for url in guesses(name):
        try:
            r = get(url, timeout=8)
        except requests.RequestException:
            continue
        if r.ok and "html" in r.headers.get("content-type", "") and names_brand(r.text, name):
            return r.url
    return None


def logo_candidates(html, base):
    soup = BeautifulSoup(html, "html.parser")
    found = []
    # 1. Structured data
    for s in soup.find_all("script", type="application/ld+json"):
        for m in re.finditer(r'"logo"\s*:\s*(?:\{[^}]*?"url"\s*:\s*)?"([^"]+)"', s.string or ""):
            found.append(("jsonld", m.group(1)))
    # 2. Header / navigation images marked as the logo
    def marked(tag):
        attrs = " ".join([" ".join(tag.get("class", [])), tag.get("id", ""), tag.get("alt", ""),
                          tag.get("src", ""), tag.get("data-src", "")]
                         + [" ".join(p.get("class", [])) + " " + p.get("id", "") for p in tag.parents
                            if p.name in ("a", "div", "span", "figure", "h1", "picture")][:3])
        return "logo" in attrs.lower() and not BADGE.search(attrs)
    imgs = soup.find_all("img")
    header = [i for i in imgs if i.find_parent(["header", "nav"])]
    for img in header + imgs[:40]:
        if marked(img):
            src = img.get("src") or img.get("data-src") or ""
            srcset = img.get("srcset") or img.get("data-srcset") or ""
            if srcset:  # the largest candidate in the srcset
                parts = [p.strip().split(" ") for p in srcset.split(",") if p.strip()]
                best = max(parts, key=lambda p: float(re.sub(r"[^0-9.]", "", p[1]) or 0) if len(p) > 1 else 0)
                src = best[0]
            if src and not src.startswith("data:"):
                found.append(("header", src))
    # 3. App icon
    for rel in ("apple-touch-icon", "apple-touch-icon-precomposed", "icon"):
        for link in soup.find_all("link", rel=lambda v: v and rel in (v if isinstance(v, list) else [v])):
            sizes = link.get("sizes", "")
            n = int(re.match(r"(\d+)", sizes).group(1)) if re.match(r"(\d+)", sizes) else 0
            if rel != "icon" or n >= 128 or link.get("href", "").endswith(".svg"):
                found.append(("icon", link.get("href", "")))
    out, seen = [], set()
    for kind, src in found:
        url = urljoin(base, src.strip())
        if url.startswith("http") and url not in seen and not BADGE.search(urlparse(url).path):
            seen.add(url)
            out.append((kind, url))
    return out


def load_image(data, url):
    if data[:200].lstrip().startswith(b"<") or url.lower().split("?")[0].endswith(".svg"):
        try:
            import cairosvg
            data = cairosvg.svg2png(bytestring=data, output_width=600)
        except Exception:
            return None
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        return None
    if getattr(im, "n_frames", 1) > 1:
        im.seek(0)
    return im.convert("RGBA")


def trim(im):
    alpha = im.getchannel("A")
    box = alpha.point(lambda a: 255 if a > 12 else 0).getbbox()
    if box and alpha.getextrema()[0] < 250:  # has transparency: trim to the visible part
        return im.crop(box)
    rgb = im.convert("RGB")  # opaque: trim the background colour of the corner
    bg = Image.new("RGB", rgb.size, rgb.getpixel((0, 0)))
    diff = ImageChops.difference(rgb, bg).convert("L").point(lambda v: 255 if v > 24 else 0)
    box = diff.getbbox()
    return im.crop(box) if box else im


def is_light(im):
    """True for a logo drawn in white or pale colours on transparency (made for a dark header)."""
    if im.getchannel("A").getextrema()[0] >= 250:
        return False
    px = [p for p in im.resize((64, 64)).getdata() if p[3] > 128]
    if not px:
        return False
    lum = sum(0.299 * r + 0.587 * g + 0.114 * b for r, g, b, _ in px) / len(px)
    return lum > 215


def render(im):
    im = trim(im)
    w, h = im.size
    if w < 24 or h < 24:
        return None  # too small to be a usable logo
    if max(w, h) / min(w, h) > 8:
        return None  # a thin strip, probably not a logo
    bg = NAVY if is_light(im) else (255, 255, 255)
    scale = (SIZE - 2 * PAD) / max(w, h)
    im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    tile = Image.new("RGBA", (SIZE, SIZE), bg + (255,))
    tile.alpha_composite(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2))
    return tile.convert("RGB"), bg == NAVY


def fetch_one(name, source, override, out_dir):
    rec = {"checked": date.today().isoformat()}
    if override.get("skip"):
        return name, dict(rec, status="skipped")
    site = None
    try:
        if override.get("logo"):
            cands = [("override", override["logo"])]
            site = override.get("site", "")
        else:
            site = find_site(name, source, override)
            if not site:
                return name, dict(rec, status="none", reason="no website found")
            page = get(site)
            cands = logo_candidates(page.text, page.url)
        for kind, url in cands:
            try:
                r = get(url, timeout=10)
                if not r.ok or len(r.content) > 3_000_000:
                    continue
                im = load_image(r.content, url)
                done = im and render(im)
                if not done:
                    continue
                tile, on_navy = done
                s = slug(name)
                tile.save(out_dir / f"{s}.webp", quality=90, method=6)
                tile.save(out_dir / f"{s}.png")
                return name, dict(rec, status="ok", site=site, source=url, kind=kind, on_navy=on_navy)
            except Exception:
                continue
        return name, dict(rec, status="none", site=site, reason="no usable logo on the site")
    except Exception as e:
        return name, dict(rec, status="none", site=site, reason=type(e).__name__)


def main(out_dir, budget_s=480):
    out_dir = Path(out_dir)
    out_dir.mkdir(exist_ok=True)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    overrides = json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    todo = []
    for name, source in listed_brands().items():
        rec, ov = state.get(name), overrides.get(name, {})
        has = (out_dir / f"{slug(name)}.webp").exists()
        changed = rec and ov and rec.get("override") != ov
        if ov.get("skip") and has:
            (out_dir / f"{slug(name)}.webp").unlink()
            (out_dir / f"{slug(name)}.png").unlink(missing_ok=True)
            has = False
        if has and not changed:
            continue
        if rec and rec.get("status") in ("none", "skipped") and not changed:
            age = (date.today() - date.fromisoformat(rec["checked"])).days
            if age < RETRY_DAYS:
                continue
        todo.append((name, source, ov))
    start, done = time.time(), 0
    pool = ThreadPoolExecutor(12)
    futures = [pool.submit(fetch_one, n, s, o, out_dir) for n, s, o in todo]
    try:
        for f in as_completed(futures, timeout=budget_s):
            name, rec = f.result()
            if overrides.get(name):
                rec["override"] = overrides[name]
            state[name] = rec
            done += 1
    except TimeoutError:
        pass  # the rest are tried on the next run
    pool.shutdown(wait=False, cancel_futures=True)
    STATE.write_text(json.dumps(dict(sorted(state.items())), indent=1) + "\n")
    ok = sum(r.get("status") == "ok" for r in state.values())
    print(f"Logos: checked {done} brands this run; {ok} of {len(listed_brands())} brands have a logo.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../logos")
