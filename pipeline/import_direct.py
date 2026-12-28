#!/usr/bin/env python3
"""BuyBritish brand-direct importer.

Reads products straight from a brand's own online shop, for brands that
aren't on Awin or don't publish an Awin product feed, and loads them into the
same database as import.py. The website, app and medals then work unchanged.

Which brands: every entry in brands.py that has a "shop" (keyed
"direct:<name>"). Two kinds of shop are supported:
  - "shopify": reads the catalogue Shopify publishes at /products.json.
  - "jsonld": for shops that have switched /products.json off (Nothing). Reads the
    product sitemap, then each product page's schema.org Product data (name,
    price, currency, stock, image). One row per product page.

Optional shop settings, to list only part of a catalogue:
  product_types  Shopify only: product types to keep, e.g. ["Case", "Backpacks"]
  options        Shopify only: {product type: [allowed first-option values]},
                 e.g. {"Case": ["iPhone 18 Pro", ...]} keeps only those phones' cases
  title_exclude  Shopify only: regex on the product title for items to skip
  categories     Shopify only: {product type: top-level category} to override
                 "category" for some types (so luggage can go on the bags page)
  include        jsonld only: regex on the product handle; only matches are read
  exclude        jsonld only: regex on the product handle to skip
  sitemap        jsonld only: the product sitemap's URL (default: <url>/sitemap.xml)
  types          jsonld only: [(regex on handle, product type), ...]; first match wins

Run it on its own to refresh just the brand-direct products in an existing
database (import.py also calls it at the end of a full import):

    python import_direct.py buybritish.db
    python import_direct.py buybritish.db --only direct:mous

Being a polite visitor:
  - identifies itself as BuyBritishBot with a contact address
  - reads each shop's robots.txt first and skips the shop if it says no
  - waits between requests
  - only reads public catalogue pages, never carts, checkouts or accounts
Ask each brand before listing it as well: robots.txt is the minimum, not
permission.
"""

import html
import json
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brands import BRANDS  # noqa: E402

USER_AGENT = "BuyBritishBot/1.0 (+https://buybritish.co/for-brands.html; hello@buybritish.co)"
PUBLISHER_ID = "3101875"
PAUSE_SECONDS = 1.5
PAGE_SIZE = 250        # Shopify's maximum per page
MAX_PAGES = 40         # 10,000 products: a safety stop, not an expected size


class ShopError(Exception):
    pass


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json, text/html"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        raise ShopError(f"{url} returned {err.code} {err.reason}")
    except urllib.error.URLError as err:
        raise ShopError(f"couldn't reach {url}: {err.reason}")


def robots_for(shop_url):
    rp = urllib.robotparser.RobotFileParser()
    try:
        rp.parse(fetch(shop_url + "/robots.txt").splitlines())
    except ShopError:
        # No readable robots.txt: the convention is that nothing is disallowed.
        rp.parse([])
    return rp


def allowed(rp, url):
    return rp.can_fetch(USER_AGENT, url)


def shop_currency(shop_url, rp, handle):
    """The currency a product page shows, e.g. "GBP". None if it can't tell.

    products.json prices carry no currency; they're in the shop's own currency.
    A product page states it, so read one rather than assume pounds.
    """
    url = f"{shop_url}/products/{handle}"
    if not allowed(rp, url):
        return None
    page = fetch(url)
    for pattern in (r'property="og:price:currency"\s+content="([A-Z]{3})"',
                    r'content="([A-Z]{3})"\s+property="og:price:currency"',
                    r'"currency"\s*:\s*"([A-Z]{3})"',
                    r'Shopify\.currency\s*=\s*\{"active":"([A-Z]{3})"'):
        m = re.search(pattern, page)
        if m:
            return m.group(1)
    # Some shops show visitors from abroad a location picker in place of the
    # product page. A Shopify shop's cart always states its currency.
    try:
        currency = json.loads(fetch(f"{shop_url}/cart.js")).get("currency")
        if isinstance(currency, str) and re.fullmatch(r"[A-Z]{3}", currency):
            return currency
    except (ShopError, json.JSONDecodeError, AttributeError):
        pass
    return None


def shopify_products(shop_url, rp):
    products = []
    for page in range(1, MAX_PAGES + 1):
        url = f"{shop_url}/products.json?limit={PAGE_SIZE}&page={page}"
        if not allowed(rp, url):
            raise ShopError(f"robots.txt doesn't allow {shop_url}/products.json")
        batch = json.loads(fetch(url)).get("products", [])
        products += batch
        if len(batch) < PAGE_SIZE:
            break
        time.sleep(PAUSE_SECONDS)
    return products


def plain_text(body_html):
    text = re.sub(r"<(br|/p|/li|/h\d)[^>]*>", "\n", body_html or "", flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def link_for(brand, product_url):
    """The brand's Awin tracking link when we've joined its programme, else the plain link."""
    if brand.get("awin_id"):
        return (f"https://www.awin1.com/cread.php?awinmid={brand['awin_id']}&awinaffid={PUBLISHER_ID}"
                f"&ued={urllib.parse.quote(product_url, safe='')}")
    return product_url


def remove_merchant_rows(cur, merchant_key):
    row = cur.execute("SELECT id FROM merchant WHERE awin_advertiser_id = ?", (merchant_key,)).fetchone()
    if not row:
        return
    mid = row[0]
    cur.execute("DELETE FROM product WHERE id IN (SELECT product_id FROM offer WHERE merchant_id = ?) "
                "AND id NOT IN (SELECT product_id FROM offer WHERE merchant_id != ?)", (mid, mid))
    cur.execute("DELETE FROM offer WHERE merchant_id = ?", (mid,))
    cur.execute("DELETE FROM merchant WHERE id = ?", (mid,))


def has_column(cur, table, column):
    return any(r[1] == column for r in cur.execute(f"PRAGMA table_info({table})"))


def import_brand(cur, key, brand, now, infer_gender=None, normalize_title=None):
    """Replace one brand's products. Returns (products, offers) loaded."""
    shop = brand["shop"]
    if shop.get("platform") == "jsonld":
        return import_jsonld_brand(cur, key, brand, now, infer_gender, normalize_title)
    if shop.get("platform") != "shopify":
        raise ShopError(f"platform {shop.get('platform')!r} isn't supported yet")
    shop_url = shop["url"].rstrip("/")
    rp = robots_for(shop_url)
    products = shopify_products(shop_url, rp)
    if not products:
        raise ShopError("the shop listed no products")

    time.sleep(PAUSE_SECONDS)
    currency = shop_currency(shop_url, rp, products[0]["handle"])
    if currency != "GBP":
        raise ShopError(f"prices are in {currency or 'an unknown currency'}, not GBP. "
                        "Point shop.url at the brand's UK shop.")

    normalize_title = normalize_title or (lambda t: t.strip().lower())
    with_gender = has_column(cur, "product", "gender")

    remove_merchant_rows(cur, key)
    cur.execute(
        "INSERT INTO merchant (awin_advertiser_id, legal_name, display_brand, top_level_category, verification_status) "
        "VALUES (?, ?, ?, ?, 'unverified')",
        (key, brand["name"], brand["name"], shop.get("category")),
    )
    merchant_id = cur.lastrowid

    keep_types = set(shop["product_types"]) if shop.get("product_types") else None
    allowed_options = shop.get("options") or {}
    categories = shop.get("categories") or {}
    title_exclude = re.compile(shop["title_exclude"], re.I) if shop.get("title_exclude") else None

    n_products = n_offers = 0
    for p in products:
        ptype = p.get("product_type") or ""
        if keep_types is not None and ptype not in keep_types:
            continue
        if title_exclude and title_exclude.search(p.get("title") or ""):
            continue
        variants = p.get("variants") or []
        if ptype in allowed_options:
            variants = [v for v in variants if v.get("option1") in allowed_options[ptype]]
        images = p.get("images") or []
        if not variants or not images:
            continue  # nothing to buy, or nothing to show
        image_by_id = {img["id"]: img["src"] for img in images}
        title = (p.get("title") or "").strip()
        description = plain_text(p.get("body_html"))
        top = categories.get(ptype, shop.get("category"))
        category_path = " > ".join(x for x in (top, ptype) if x)
        product_url = f"{shop_url}/products/{p['handle']}"
        gender = infer_gender(None, images[0]["src"], title, description) if (infer_gender and with_gender) else None

        columns = ["gtin", "mpn", "brand", "normalized_title", "description", "category_path", "category_top", "image_url"]
        for v in variants:
            image = image_by_id.get(v.get("image_id")) or (v.get("featured_image") or {}).get("src") or images[0]["src"]
            values = [None, (v.get("sku") or None), brand["name"], normalize_title(title), description or None,
                      category_path, top, image]
            cols = columns + (["gender"] if with_gender else [])
            vals = values + ([gender] if with_gender else [])
            cur.execute(f"INSERT INTO product ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
            product_id = cur.lastrowid
            n_products += 1
            try:
                price = float(v["price"])
            except (KeyError, TypeError, ValueError):
                continue
            variant_url = f"{product_url}?variant={v['id']}"
            # Shopify's compare_at_price is the shop's own "was" price for a variant on sale.
            try:
                compare = float(v.get("compare_at_price") or 0) or None
            except (TypeError, ValueError):
                compare = None
            was = None
            if compare and compare > price and (compare - price) / compare <= 0.90:
                was = round(compare, 2)
            cur.execute(
                "INSERT INTO offer (product_id, merchant_id, feed_item_id, item_price_gbp, was_price_gbp, "
                "delivery_price_gbp, total_price_gbp, availability, condition, affiliate_url, product_url, last_seen_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, 'new', ?, ?, ?)",
                (product_id, merchant_id, str(v["id"]), price, was,
                 "in_stock" if v.get("available") else "out_of_stock",
                 link_for(brand, variant_url), variant_url, now),
            )
            n_offers += 1
    return n_products, n_offers


def sitemap_product_urls(shop_url, rp, url=None):
    """Product page URLs from the shop's sitemap (following a sitemap index)."""
    url = url or shop_url + "/sitemap.xml"
    if not allowed(rp, url):
        raise ShopError(f"robots.txt doesn't allow {url}")
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", fetch(url))
    pages = [u for u in locs if "/products/" in u]
    for sub in [u for u in locs if "sitemap" in u and "product" in u and u.endswith(".xml")]:
        time.sleep(PAUSE_SECONDS)
        if allowed(rp, sub):
            pages += [u for u in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", fetch(sub)) if "/products/" in u]
    seen, out = set(), []
    for u in pages:
        u = html.unescape(u).split("?")[0]
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def jsonld_product(page):
    """The schema.org Product on a page, or None."""
    for block in re.findall(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', page, flags=re.S | re.I):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for item in items:
            if isinstance(item, dict) and item.get("@type") in ("Product", ["Product"]):
                return item
    return None


def jsonld_was_price(offer, price):
    """The shop's own earlier price from schema.org data: a priceSpecification whose priceType is
    StrikethroughPrice (Google's marker for a previous price). A ListPrice (a list/RRP price) is not
    used. Only kept when higher than today's price and the saving is at most 90%."""
    specs = offer.get("priceSpecification") or []
    if isinstance(specs, dict):
        specs = [specs]
    for spec in specs:
        if isinstance(spec, dict) and str(spec.get("priceType", "")).rstrip("/").endswith("StrikethroughPrice"):
            if spec.get("priceCurrency", "GBP") != "GBP":
                continue
            try:
                was = float(spec.get("price"))
            except (TypeError, ValueError):
                continue
            if was > price and (was - price) / was <= 0.90:
                return round(was, 2)
    return None


def import_jsonld_brand(cur, key, brand, now, infer_gender=None, normalize_title=None):
    """Replace one brand's products, read from its product pages' schema.org data."""
    shop = brand["shop"]
    shop_url = shop["url"].rstrip("/")
    rp = robots_for(shop_url)
    include = re.compile(shop["include"], re.I) if shop.get("include") else None
    exclude = re.compile(shop["exclude"], re.I) if shop.get("exclude") else None
    types = [(re.compile(rx, re.I), name) for rx, name in shop.get("types", [])]

    urls = []
    for u in sitemap_product_urls(shop_url, rp, shop.get("sitemap")):
        handle = u.rsplit("/products/", 1)[-1]
        if (include and not include.search(handle)) or (exclude and exclude.search(handle)):
            continue
        urls.append((handle, u))
    if not urls:
        raise ShopError("no product pages matched")

    normalize_title = normalize_title or (lambda t: t.strip().lower())
    with_gender = has_column(cur, "product", "gender")
    found = []
    for handle, url in urls:
        if not allowed(rp, url):
            continue
        time.sleep(PAUSE_SECONDS)
        try:
            p = jsonld_product(fetch(url))
        except ShopError:
            continue
        if not p:
            continue
        offers = p.get("offers") or {}
        offer = offers[0] if isinstance(offers, list) and offers else offers
        if not isinstance(offer, dict):
            continue
        currency = offer.get("priceCurrency")
        if currency != "GBP":
            raise ShopError(f"{url} prices are in {currency or 'an unknown currency'}, not GBP. "
                            "Point shop.url at the brand's UK shop.")
        images = p.get("image") or []
        image = images[0] if isinstance(images, list) and images else (images if isinstance(images, str) else None)
        price = offer.get("price") or offer.get("lowPrice")
        if not image or price in (None, ""):
            continue
        ptype = next((name for rx, name in types if rx.search(handle)), None)
        found.append((handle, url, p, offer, image, float(price), ptype))
    if not found:
        raise ShopError("no product pages had readable product data")

    remove_merchant_rows(cur, key)
    cur.execute(
        "INSERT INTO merchant (awin_advertiser_id, legal_name, display_brand, top_level_category, verification_status) "
        "VALUES (?, ?, ?, ?, 'unverified')",
        (key, brand["name"], brand["name"], shop.get("category")),
    )
    merchant_id = cur.lastrowid
    n = 0
    for handle, url, p, offer, image, price, ptype in found:
        title = html.unescape((p.get("name") or "").strip())
        description = html.unescape((p.get("description") or "").strip())
        category_path = " > ".join(x for x in (shop.get("category"), ptype) if x)
        gtin = p.get("gtin13") or p.get("gtin") or None
        gender = infer_gender(None, image, title, description) if (infer_gender and with_gender) else None
        cols = ["gtin", "mpn", "brand", "normalized_title", "description", "category_path", "category_top", "image_url"]
        vals = [gtin, p.get("sku") or None, brand["name"], normalize_title(title), description or None,
                category_path, shop.get("category"), image]
        if with_gender:
            cols.append("gender")
            vals.append(gender)
        cur.execute(f"INSERT INTO product ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
        product_id = cur.lastrowid
        in_stock = "instock" in str(offer.get("availability", "")).lower().replace(" ", "")
        was = jsonld_was_price(offer, price) if has_column(cur, "offer", "was_price_gbp") else None
        cur.execute(
            "INSERT INTO offer (product_id, merchant_id, feed_item_id, item_price_gbp, delivery_price_gbp, "
            "total_price_gbp, availability, condition, affiliate_url, product_url, last_seen_at"
            + (", was_price_gbp" if was is not None else "") + ") "
            "VALUES (?, ?, ?, ?, NULL, NULL, ?, 'new', ?, ?, ?" + (", ?" if was is not None else "") + ")",
            (product_id, merchant_id, handle, price, "in_stock" if in_stock else "out_of_stock",
             link_for(brand, url), url, now) + ((was,) if was is not None else ()),
        )
        n += 1
    return n, n


def import_all(cur, only=None, infer_gender=None, normalize_title=None):
    """Import every brand-direct shop. A shop that fails is skipped, not fatal."""
    now = datetime.now(timezone.utc).isoformat()
    results = {}
    for key, brand in BRANDS.items():
        if "shop" not in brand or (only and key not in only):
            continue
        try:
            n_products, n_offers = import_brand(cur, key, brand, now, infer_gender, normalize_title)
            hidden = "" if brand.get("listed", True) else " (not listed: kept off the site and app)"
            results[key] = f"{n_offers} variants{hidden}"
        except (ShopError, json.JSONDecodeError, KeyError) as err:
            results[key] = f"SKIPPED: {err}"
    return results


def main(db_path, only=None):
    conn = sqlite3.connect(db_path)
    try:
        helpers = {}
        try:
            import importlib
            imp = importlib.import_module("import")
            helpers = {"infer_gender": getattr(imp, "infer_gender", None),
                       "normalize_title": getattr(imp, "normalize_title", None)}
        except Exception:
            pass
        results = import_all(conn.cursor(), only, **helpers)
        conn.commit()
    finally:
        conn.close()
    print("Brand-direct import:")
    for key, result in results.items():
        print(f"  {key}: {result}")
    if not results:
        print("  no brand-direct shops in brands.py")


if __name__ == "__main__":
    args = sys.argv[1:]
    only = None
    if "--only" in args:
        i = args.index("--only")
        only = set(args[i + 1].split(","))
        args = args[:i] + args[i + 2:]
    if len(args) != 1:
        print(f"Usage: {sys.argv[0]} <buybritish.db> [--only direct:mous,direct:denbies]")
        sys.exit(1)
    main(args[0], only)
