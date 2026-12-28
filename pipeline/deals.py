"""Current deals from every source, in one shape, for the Deals page (build_site.py) and the app (cloud_load.py).

Two kinds of deal:
  * Reduced products: an offer whose retailer supplies a was-price higher than today's price
    (offer.was_price_gbp, set by import.py from product feeds and by import_direct.py from
    brand-direct shops). Read straight from the database by build_site.py and cloud_load.py.
  * Promotions: shop-wide or range offers ("30% off kidswear", "Spend £200, save £50") from the
    sources listed in PROMOTION_SOURCES below.

Adding a source later: write a function that takes a Context and returns (promotions, skipped),
where each promotion is a dict made with promotion(...) and skipped is a Counter of reasons, then
add it to PROMOTION_SOURCES. The page, the app tables and the report pick it up unchanged.

Rules every promotion passes (in collect_promotions, so a source can't skip them):
  * The merchant must be one we list with a medal rating (a BRANDS entry that is listed).
  * At a shop that also sells brands we haven't rated (multi-brand retailers, or shops whose
    feed is limited with only_brands), an offer that names only brands we don't rate ("20% off
    Shimano") is left out. Shop-wide offers show, marked mixed so the page can say the shop also
    sells brands without a medal rating.
  * No voucher codes, unless the merchant marks the code as exclusive to BuyBritish; no sign-up or
    first-order offers (those arrive as codes).
  * Must be a discount: banners for new ranges, payment options, delivery or gift guides are left out.
  * Must have started and not ended (dates are UK calendar days; an end date is the last day).
  * UK offers only.
"""
import json
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from brands import BRANDS

UK = ZoneInfo("Europe/London")
HERE = Path(__file__).resolve().parent
MANUAL_FILE = HERE / "deals.json"
AWIN_FILE = "awin_promotions.json"  # written by fetch_promotions.py into the feeds folder
MAX_PCT = 90  # anything bigger is treated as a data error


@dataclass
class Context:
    feeds_dir: Path
    today: date
    manual_file: Path = MANUAL_FILE
    notes: list = field(default_factory=list)  # lines for the report (e.g. "token not set")


def uk_today():
    return datetime.now(UK).date()


def promotion(source, source_id, merchant_key, title, description="", url="", starts=None, ends=None,
              exclusive_code=None, brand=None):
    """One promotion. merchant_key is the BRANDS key (Awin advertiser id or direct:<name>).
    brand: the maker it is for, when the shop sells several (a feed brand name in makers/only_brands)."""
    return {"source": source, "source_id": str(source_id), "merchant_key": str(merchant_key),
            "title": " ".join((title or "").split()), "description": " ".join((description or "").split()),
            "url": url or "", "starts": starts, "ends": ends, "exclusive_code": exclusive_code, "brand": brand}


def parse_day(value):
    """'2026-12-20', '2026-12-20T00:00:00.000' or '2026-12-20T23:59:59Z' -> the UK calendar date."""
    if not value:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    s = str(value).strip()
    try:
        if len(s) == 10:
            return date.fromisoformat(s)
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)  # Awin dates are UTC
        return dt.astimezone(UK).date()
    except ValueError:
        return None


def percent_off(text):
    """The biggest 'NN% off' (or 'up to NN%') the merchant states, for filtering and sorting only.
    It is the merchant's own figure; we show their wording, not this number."""
    found = [int(n) for n in re.findall(r"(\d{1,2})\s?%", text or "")]
    found = [n for n in found if 0 < n <= MAX_PCT]
    return max(found) if found else None


# ---------------------------------------------------------------- which shops and brands we list

def shop_name(b):
    return b.get("retailer") or b["name"]


def listed_brand_names(b):
    """Brand names we list at this shop, lower-case, for spotting offers that name one."""
    if "makers" in b:
        names = set()
        for feed_brand, m in b["makers"].items():
            if m.get("listed") is not False:
                names |= {feed_brand.lower(), m["name"].lower()}
        return names
    names = {b["name"].lower()}
    for n in b.get("only_brands") or ():
        if not n.startswith("http"):
            names.add(n.lower())
    return names


def mixed_shop(b):
    """True when the shop also sells brands we haven't rated, so a shop-wide offer could cover them.
    Set "deals_shop_wide": True on a BRANDS entry once you've checked that the shop only sells
    brands we list, so its shop-wide offers ("Winter sale") show without naming a brand."""
    if b.get("deals_shop_wide"):
        return False
    return "makers" in b or bool(b.get("only_brands")) or not b.get("direct")


def tier_for(b, brand=None):
    if "makers" in b:
        for feed_brand, m in b["makers"].items():
            if brand and brand.lower() in (feed_brand.lower(), m["name"].lower()):
                return m["tier"]
        tiers = {m["tier"] for m in b["makers"].values() if m.get("listed") is not False}
        return tiers.pop() if len(tiers) == 1 else None
    return b["tier"]


def merchant_for(key_or_name):
    """BRANDS key for an advertiser id, direct:<name>, shop name or brand name (case-insensitive)."""
    k = str(key_or_name).strip()
    if k in BRANDS:
        return k
    low = k.lower()
    for key, b in BRANDS.items():
        if low in (b["name"].lower(), shop_name(b).lower()):
            return key
    for key, b in BRANDS.items():
        if low in listed_brand_names(b):
            return key
    return None


# ---------------------------------------------------------------- sources

def awin_source(ctx):
    """Awin's Offers API (My Offers), saved by fetch_promotions.py."""
    path = ctx.feeds_dir / AWIN_FILE
    skipped = Counter()
    if not path.exists():
        ctx.notes.append("Awin promotions: not downloaded (AWIN_API_TOKEN secret not set, or the download failed)")
        return [], skipped
    out = []
    for o in json.loads(path.read_text(encoding="utf-8")):
        adv = o.get("advertiser") or {}
        regions = o.get("regions") or {}
        if not regions.get("all") and not any((r.get("countryCode") or "").upper() in ("GB", "UK")
                                              for r in regions.get("list") or []):
            skipped["not for the UK"] += 1
            continue
        if not adv.get("joined"):
            skipped["programme not joined"] += 1
            continue
        voucher = o.get("voucher") or None
        code = None
        if o.get("type") == "voucher" or voucher:
            if not (voucher or {}).get("exclusive"):
                skipped["needs a voucher code"] += 1
                continue
            code = (voucher or {}).get("code")
        out.append(promotion("awin", o.get("promotionId"), adv.get("id"), o.get("title"), o.get("description"),
                             o.get("urlTracking") or o.get("url"), parse_day(o.get("startDate")),
                             parse_day(o.get("endDate")), exclusive_code=code))
    return out, skipped


def manual_source(ctx):
    """pipeline/deals.json: deals a merchant sends directly, or from Partnerize, Rakuten and so on."""
    skipped = Counter()
    if not ctx.manual_file.exists():
        return [], skipped
    data = json.loads(ctx.manual_file.read_text(encoding="utf-8"))
    out = []
    for i, d in enumerate(data.get("deals", [])):
        key = merchant_for(d.get("merchant") or d.get("brand") or "")
        if not key:
            skipped["manual: merchant or brand not found in brands.py"] += 1
            ctx.notes.append(f"deals.json entry {i + 1} ({d.get('brand') or d.get('merchant')!r}): not a brand we list")
            continue
        brand = d.get("brand") if d.get("brand") and merchant_for(d["brand"]) == key else None
        out.append(promotion(d.get("source") or "manual", d.get("id") or i + 1, key, d.get("title"),
                             d.get("description"), d.get("link"), parse_day(d.get("start")), parse_day(d.get("end")),
                             exclusive_code=d.get("exclusive_code"), brand=brand))
    return out, skipped


PROMOTION_SOURCES = [awin_source, manual_source]


# ---------------------------------------------------------------- shared rules

# Merchants also post banners that aren't discounts ("Explore the gravel range", "Flexible ways to
# pay", "New in", gift guides, free delivery). Only offers with a price cut show.
DISCOUNT = re.compile(r"\d\s?%|£\s?[\d,]+(\.\d\d)?\s+off|\bsave\b|\bsavings?\b|\bsale\b|\breduced\b|\bhalf[- ]price\b|"
                      r"\b1/2 price\b|\bclearance\b|\bbuy (one|1|\d+),? get\b|\bbogof?\b|\bprice drop|\bdiscount")
# Offers for signing up or a first order are sent to the shopper as a code, which we don't promote.
SIGN_UP = re.compile(r"\bfirst (order|purchase|shop)\b|\bsign(ing)? ?up\b|\bsubscribe\b|\bnewsletter\b|\bjoin (club|our|the)\b|\bwelcome offer\b")

def unrated_brands(db_path):
    """{merchant key: brand names in its feed that we don't rate}, to spot offers for those brands."""
    import sqlite3
    from brands import brand_for
    out = {}
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    for mid, brand in con.execute("SELECT DISTINCT m.awin_advertiser_id, p.brand FROM product p "
                                  "JOIN offer o ON o.product_id = p.id JOIN merchant m ON m.id = o.merchant_id"):
        b = BRANDS.get(str(mid))
        name = (brand or "").strip()
        if not b or len(name) < 3 or name.startswith("http") or brand_for(str(mid), brand, ""):
            continue
        if name.lower() in listed_brand_names(b) or name.lower() == shop_name(b).lower():
            continue
        out.setdefault(str(mid), set()).add(name)
    con.close()
    return out


def collect_promotions(feeds_dir, today=None, manual_file=MANUAL_FILE, unrated=None):
    """(promotions ready to show, Counter of skipped by reason, per-source counts, notes).
    unrated: unrated_brands(db) — without it, offers naming an unrated brand can't be spotted."""
    unrated = unrated or {}
    ctx = Context(Path(feeds_dir), today or uk_today(), Path(manual_file))
    shown, skipped, per_source = [], Counter(), Counter()
    seen = set()
    for source in PROMOTION_SOURCES:
        promos, why = source(ctx)
        skipped.update(why)
        for p in promos:
            b = BRANDS.get(p["merchant_key"])
            if not b or b.get("listed") is False:
                skipped["merchant not listed with a medal rating"] += 1
                continue
            if not p["title"]:
                skipped["no title"] += 1
                continue
            if p["ends"] and p["ends"] < ctx.today:
                skipped["ended"] += 1
                continue
            if p["starts"] and p["starts"] > ctx.today:
                skipped["not started yet"] += 1
                continue
            text = f'{p["title"]} {p["description"]}'.lower()
            p["mixed"] = False
            if not p["brand"] and mixed_shop(b):
                named = [n for n in listed_brand_names(b) if re.search(r"\b" + re.escape(n) + r"\b", text)]
                others = [n for n in unrated.get(p["merchant_key"], ())
                          if re.search(r"\b" + re.escape(n.lower()) + r"\b", text)]
                if others and not named:
                    skipped["names only brands we don't rate"] += 1
                    ctx.notes.append(f'Left out, names only brands we don\'t rate ({", ".join(sorted(others)[:3])}): '
                                     f'{shop_name(b)}: "{p["title"]}"')
                    continue
                p["mixed"] = True
            no_code = re.search(r"\bno (voucher |promo |discount )?(code|voucher)s? (needed|required)\b", text)
            if re.search(r"\b(code|voucher)\b", text) and not no_code and not p["exclusive_code"]:
                skipped["needs a voucher code"] += 1
                continue
            if SIGN_UP.search(text):
                skipped["sign-up offer (the discount comes as a code)"] += 1
                continue
            if not DISCOUNT.search(text):
                skipped["not a discount (range launches, payment options, delivery, gift guides)"] += 1
                continue
            dup = (p["merchant_key"], p["title"].lower(), p["ends"])
            if dup in seen:
                continue
            seen.add(dup)
            p["shop"] = shop_name(b)
            p["tier"] = tier_for(b, p["brand"]) or "silver"
            p["pct"] = percent_off(text)
            p["id"] = f'{p["source"]}-{p["source_id"]}'
            shown.append(p)
            per_source[p["source"]] += 1
    shown.sort(key=lambda p: (p["ends"] or date.max, p["shop"].lower()))
    return shown, skipped, per_source, ctx.notes


def ends_label(ends, today):
    """'Ends today', 'Ends tomorrow', 'Ends in 3 days', 'Ends 20 Jan' or ''."""
    if not ends:
        return ""
    days = (ends - today).days
    if days <= 0:
        return "Ends today"
    if days == 1:
        return "Ends tomorrow"
    if days <= 14:
        return f"Ends in {days} days"
    return f"Ends {ends:%-d %b}"
