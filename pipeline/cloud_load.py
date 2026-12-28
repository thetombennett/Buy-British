"""Copy the listed BuyBritish catalogue from buybritish.db into the cloud Postgres (Supabase).

    python cloud_load.py buybritish.db            # connection string in the DATABASE_URL environment variable

Only products the website lists go up (the same brands.py rules as build_site.py and
api/app.py), each with its medal already attached, so the app reads ready-to-show rows
and never works out a medal for itself.

Tables (all read-only to the public app key):
  maker     one row per rated maker: name, medal, facts
  product   one row per listed product: maker, medal, cheapest offer, stock, search text
  offer     every shop's offer for each listed product
  category  each category with product and in-stock counts
  shelf     the website's shop pages, sub-categories and types, with product counts
  meta      prices_checked and row counts from the last load

Everything is replaced in one transaction, so the app never sees a half-loaded catalogue.
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from datetime import datetime, timezone

import psycopg
from psycopg.types.json import Jsonb

from brands import BRANDS, brand_for, medal_json
import build_site as site  # the website's shop pages, sub-categories and types

TIER_RANK = {"gold": 1, "silver": 2, "bronze": 3}

SCHEMA = """
CREATE TABLE IF NOT EXISTS maker (
    id              TEXT PRIMARY KEY,        -- "<shop id>" or "<shop id>:<feed brand>" for a retailer's maker
    name            TEXT NOT NULL,
    tier            TEXT NOT NULL,           -- gold | silver | bronze
    tier_rank       SMALLINT NOT NULL,       -- 1 gold, 2 silver, 3 bronze (for sorting)
    medal           JSONB NOT NULL,          -- tier, reason, status, origin, summary, source
    facts           JSONB NOT NULL DEFAULT '[]',
    direct          BOOLEAN NOT NULL DEFAULT FALSE,
    product_count   INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS product (
    id              INTEGER PRIMARY KEY,
    title           TEXT NOT NULL,
    description     TEXT,
    category        TEXT,
    category_path   TEXT,
    gender          TEXT,                    -- women | men | unisex | NULL (not specified)
    image_url       TEXT,
    maker_id        TEXT NOT NULL REFERENCES maker(id),
    brand           TEXT NOT NULL,           -- maker's display name
    range           TEXT,                    -- feed brand when it is a product range, not the maker
    tier            TEXT NOT NULL,
    tier_rank       SMALLINT NOT NULL,
    medal           JSONB NOT NULL,
    direct          BOOLEAN NOT NULL,
    from_price_gbp  NUMERIC(10,2) NOT NULL,  -- cheapest listed offer
    total_price_gbp NUMERIC(10,2),           -- item + delivery for that offer, NULL when delivery unknown
    in_stock        BOOLEAN NOT NULL,
    merchant_name   TEXT NOT NULL,           -- shop selling the cheapest offer
    affiliate_url   TEXT NOT NULL,
    search          TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(title, '') || ' ' || coalesce(brand, '') || ' ' || coalesce(range, ''))
    ) STORED
);
CREATE TABLE IF NOT EXISTS offer (
    id                  INTEGER PRIMARY KEY,
    product_id          INTEGER NOT NULL REFERENCES product(id) ON DELETE CASCADE,
    merchant_name       TEXT NOT NULL,
    direct              BOOLEAN NOT NULL,
    item_price_gbp      NUMERIC(10,2) NOT NULL,
    delivery_price_gbp  NUMERIC(10,2),
    total_price_gbp     NUMERIC(10,2),
    availability        TEXT NOT NULL,
    affiliate_url       TEXT NOT NULL,
    last_seen_at        TIMESTAMPTZ NOT NULL
);
CREATE TABLE IF NOT EXISTS category (
    name            TEXT PRIMARY KEY,
    products        INTEGER NOT NULL,
    in_stock        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS shelf (
    page            TEXT NOT NULL,           -- shop page key, e.g. food
    page_title      TEXT NOT NULL,           -- e.g. Food & drink
    subcategory     TEXT NOT NULL,           -- e.g. Drinks
    type            TEXT NOT NULL,           -- e.g. Tea ('' when the sub-category has no types)
    position        INTEGER NOT NULL,        -- display order, as on the website
    products        INTEGER NOT NULL,
    in_stock        INTEGER NOT NULL,
    PRIMARY KEY (page, subcategory, type)
);
ALTER TABLE maker ADD COLUMN IF NOT EXISTS logo_url TEXT;  -- https://buybritish.co/logos/<slug>.webp, or NULL
-- Columns added after the first load (9 Dec 2026): where the product sits on the shop pages.
ALTER TABLE product ADD COLUMN IF NOT EXISTS page TEXT;
ALTER TABLE product ADD COLUMN IF NOT EXISTS subcategory TEXT;
ALTER TABLE product ADD COLUMN IF NOT EXISTS type TEXT;
ALTER TABLE product ADD COLUMN IF NOT EXISTS tags TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE product ADD COLUMN IF NOT EXISTS kids BOOLEAN NOT NULL DEFAULT FALSE;
-- Sale prices (Dec 2026). was_price_gbp is the retailer's own earlier price, exactly as their feed
-- supplies it, and only when it is higher than today's price (never calculated by us). on_sale is
-- true when the product is in stock and has one. saving_pct is worked out from those two supplied
-- prices for sorting only: show the was-price credited to the retailer, never a saving as our claim.
ALTER TABLE product ADD COLUMN IF NOT EXISTS was_price_gbp NUMERIC(10,2);
ALTER TABLE product ADD COLUMN IF NOT EXISTS on_sale BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE product ADD COLUMN IF NOT EXISTS saving_pct SMALLINT;
ALTER TABLE offer ADD COLUMN IF NOT EXISTS was_price_gbp NUMERIC(10,2);  -- retailer-supplied earlier price
ALTER TABLE offer ADD COLUMN IF NOT EXISTS rrp_gbp NUMERIC(10,2);        -- recommended retail price; not a sale price
CREATE INDEX IF NOT EXISTS product_on_sale_idx ON product (on_sale) WHERE on_sale;
ALTER TABLE product ADD COLUMN IF NOT EXISTS shop TEXT;  -- the shop as the website names it (deal_shop.shop)
-- Deals (Dec 2026): the website's deals.html as tables. See pipeline/deals.py for the rules.
-- Favourites and My Shop (Dec 2026). Saved items live on the device; these columns give them keys
-- that survive the daily rebuild. product_key = build_site.product_key (merchant + feed brand +
-- product name, hashed): the same for every size/colour row of one product, as on the website.
ALTER TABLE product ADD COLUMN IF NOT EXISTS product_key TEXT;
ALTER TABLE product ADD COLUMN IF NOT EXISTS first_seen DATE;   -- first listed on buybritish.co (pipeline/first_seen.tsv)
ALTER TABLE product ADD COLUMN IF NOT EXISTS brand_key TEXT;    -- brand:<slug>, the maker with the medal rating
ALTER TABLE product ADD COLUMN IF NOT EXISTS shop_key TEXT;     -- shop:<slug>
ALTER TABLE maker ADD COLUMN IF NOT EXISTS brand_key TEXT;
CREATE INDEX IF NOT EXISTS product_key_idx ON product (product_key);
CREATE INDEX IF NOT EXISTS product_brand_key_idx ON product (brand_key);
CREATE INDEX IF NOT EXISTS product_shop_key_idx ON product (shop_key);
-- Everything that can be followed: every brand, plus shops selling several brands we rate.
CREATE TABLE IF NOT EXISTS followable (
    key         TEXT PRIMARY KEY,   -- brand:<slug> or shop:<slug>, the same keys as the website
    kind        TEXT NOT NULL,      -- brand | shop
    name        TEXT NOT NULL,
    tier        TEXT NOT NULL,      -- a shop's best medal rating among its brands
    tiers       TEXT[] NOT NULL,
    products    INTEGER NOT NULL,   -- listed in stock
    on_sale     INTEGER NOT NULL,
    logo_url    TEXT,
    web_url     TEXT NOT NULL       -- brand page, or the shop's products on the website
);
CREATE TABLE IF NOT EXISTS deal_shop (
    shop          TEXT PRIMARY KEY,         -- matches product.shop and promotion.shop
    slug          TEXT NOT NULL,            -- buybritish.co/deals.html#<slug>
    position      INTEGER NOT NULL,         -- biggest saving first, as on the website
    tiers         TEXT[] NOT NULL,          -- medal ratings among its deals, best first
    summary       TEXT NOT NULL,            -- e.g. "Up to 40% off · Winter sale"
    sale_items    INTEGER NOT NULL,         -- products with on_sale = true at this shop
    promotions    INTEGER NOT NULL,
    best_pct      SMALLINT NOT NULL,        -- for sorting only, never shown as our claim
    ends_soonest  DATE                      -- earliest promotion end date, NULL if none given
);
CREATE TABLE IF NOT EXISTS promotion (
    id              TEXT PRIMARY KEY,       -- <source>-<source's id>
    source          TEXT NOT NULL,          -- awin, manual, partnerize, ...
    shop            TEXT NOT NULL,
    tier            TEXT NOT NULL,
    brand           TEXT,                   -- the brand it's for, at shops selling several
    title           TEXT NOT NULL,          -- the merchant's own wording
    description     TEXT,
    url             TEXT,
    starts_on       DATE,
    ends_on         DATE,                   -- last day of the offer; gone the day after
    pct             SMALLINT,               -- biggest "NN%" in its wording, for filters only
    exclusive_code  TEXT                    -- only codes exclusive to BuyBritish
);
ALTER TABLE promotion ADD COLUMN IF NOT EXISTS mixed_shop BOOLEAN NOT NULL DEFAULT FALSE;  -- shop also sells unrated brands
CREATE INDEX IF NOT EXISTS product_shelf_idx ON product (page, subcategory, type);
CREATE TABLE IF NOT EXISTS meta (
    key     TEXT PRIMARY KEY,
    value   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS product_search_idx   ON product USING GIN (search);
CREATE INDEX IF NOT EXISTS product_maker_idx    ON product (maker_id);
CREATE INDEX IF NOT EXISTS product_category_idx ON product (category);
CREATE INDEX IF NOT EXISTS product_tier_idx     ON product (tier_rank, in_stock);
CREATE INDEX IF NOT EXISTS offer_product_idx    ON offer (product_id);
"""

# The app's public key may read these tables and nothing else; only this loader writes.
READ_ONLY = """
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['maker', 'product', 'offer', 'category', 'shelf', 'meta', 'deal_shop', 'promotion', 'followable'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS "Public read" ON %I', t);
    EXECUTE format('CREATE POLICY "Public read" ON %I FOR SELECT TO anon, authenticated USING (true)', t);
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON %I FROM anon, authenticated', t);
    EXECUTE format('GRANT SELECT ON %I TO anon, authenticated', t);
  END LOOP;
END $$;
"""


# Website feedback form (contact.html#feedback). Visitors can only ADD feedback with the public
# key: they can never read, change or delete it. Read it in the Supabase dashboard (Table
# Editor > feedback). The loader never truncates this table. A flood guard refuses new feedback
# when more than 30 arrive within 10 minutes, so a spam bot can't fill the database.
FEEDBACK = r"""
CREATE TABLE IF NOT EXISTS feedback (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    kind        TEXT NOT NULL CHECK (kind IN ('brand', 'rating', 'site', 'other')),
    message     TEXT NOT NULL CHECK (char_length(message) BETWEEN 3 AND 2000),
    email       TEXT CHECK (email IS NULL OR (char_length(email) <= 200 AND email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$')),
    page        TEXT CHECK (page IS NULL OR char_length(page) <= 300),
    about       TEXT CHECK (about IS NULL OR char_length(about) <= 300),
    status      TEXT NOT NULL DEFAULT 'new'
);
ALTER TABLE feedback ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Anyone can send feedback" ON feedback;
CREATE POLICY "Anyone can send feedback" ON feedback FOR INSERT TO anon, authenticated WITH CHECK (status = 'new');
REVOKE ALL ON feedback FROM anon, authenticated;
GRANT INSERT (kind, message, email, page, about) ON feedback TO anon, authenticated;

CREATE OR REPLACE FUNCTION feedback_flood_guard() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
BEGIN
  IF (SELECT count(*) FROM feedback WHERE created_at > now() - interval '10 minutes') >= 30 THEN
    RAISE EXCEPTION 'Too much feedback right now, please try again later';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION feedback_flood_guard() FROM PUBLIC;
DROP TRIGGER IF EXISTS feedback_flood_guard ON feedback;
CREATE TRIGGER feedback_flood_guard BEFORE INSERT ON feedback FOR EACH ROW EXECUTE FUNCTION feedback_flood_guard();
"""


def maker_key(awin_id, feed_brand):
    return f"{awin_id}:{feed_brand}" if "makers" in BRANDS.get(awin_id, {}) else awin_id


def collect(db_path):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    cols = {r["name"] for r in db.execute("PRAGMA table_info(product)")}
    gender = "p.gender" if "gender" in cols else "NULL"
    ocols = {r["name"] for r in db.execute("PRAGMA table_info(offer)")}
    was = "o.was_price_gbp" if "was_price_gbp" in ocols else "NULL"
    rrp = "o.rrp_gbp" if "rrp_gbp" in ocols else "NULL"
    rows = db.execute(f"""
        SELECT p.id AS pid, p.brand, p.normalized_title, p.description, p.category_top, p.category_path,
               p.image_url, {gender} AS gender,
               o.id AS oid, o.item_price_gbp, o.delivery_price_gbp, o.total_price_gbp, o.availability,
               o.affiliate_url, o.last_seen_at, m.legal_name, m.awin_advertiser_id,
               {was} AS was_price_gbp, {rrp} AS rrp_gbp
        FROM product p JOIN offer o ON o.product_id = p.id JOIN merchant m ON m.id = o.merchant_id
        ORDER BY p.id, o.item_price_gbp
    """).fetchall()

    makers, products, offers = {}, {}, []
    for r in rows:
        b = brand_for(r["awin_advertiser_id"], r["brand"], r["normalized_title"])
        if not b:
            continue  # not listed, exactly as on the website
        direct = bool(b["direct"])
        key = maker_key(r["awin_advertiser_id"], r["brand"])
        medal = medal_json(b)
        if key not in makers:
            makers[key] = {"id": key, "name": b["name"], "tier": medal["tier"],
                           "tier_rank": TIER_RANK[medal["tier"]], "medal": medal,
                           "facts": [{"label": l, "value": v} for l, v in b.get("facts", [])],
                           "direct": direct, "products": set()}
        makers[key]["products"].add(r["pid"])
        offers.append((r["oid"], r["pid"], r["legal_name"], direct, r["item_price_gbp"], r["delivery_price_gbp"],
                       r["total_price_gbp"], r["availability"], r["affiliate_url"], r["last_seen_at"],
                       r["was_price_gbp"], r["rrp_gbp"]))
        p = products.get(r["pid"])
        in_stock = (r["availability"] or "") == "in_stock"
        if p is None:  # rows are cheapest-first, so the first listed offer sets the "from" price
            fb = r["brand"] or ""
            rng = fb if fb and fb.lower() not in b["name"].lower() and b["name"].lower() not in fb.lower() else None
            path, title = r["category_path"] or "", r["normalized_title"]
            page = section = kind = None
            for pg in site.pages_for(r["awin_advertiser_id"], r["brand"], path):
                section, kind = site.classify(pg, path, title, b["name"])
                if section:
                    page = pg
                    break
            tags = site.tags_for(page, section, path, title, b["name"]) if page else []
            kids_rx = site.PAGES[page].get("kids") if page else None
            kids = bool(kids_rx and re.search(kids_rx, f"{path} | {title} | brand:{b['name']}".lower()))
            products[r["pid"]] = {
                "row": [r["pid"], r["normalized_title"], r["description"], r["category_top"], r["category_path"],
                        r["gender"], r["image_url"], key, b["name"], rng, medal["tier"], TIER_RANK[medal["tier"]],
                        Jsonb(medal), direct, r["item_price_gbp"], r["total_price_gbp"], in_stock,
                        r["legal_name"], r["affiliate_url"], page, section, kind or "", tags, kids],
                "in_stock": in_stock,
                "was": r["was_price_gbp"],  # from the same offer as the "from" price
                "shop": b.get("retailer") or b["name"],
                "key": site.product_key(r["awin_advertiser_id"], r["brand"], r["normalized_title"]),
                "price": r["item_price_gbp"],
            }
        elif in_stock:
            products[r["pid"]]["row"][16] = True
    checked = db.execute("SELECT MAX(last_seen_at) FROM offer").fetchone()[0]
    return makers, products, offers, checked


def deal_data(db_path, feeds_dir=None):
    """The Deals page's shops and promotions, and everything followable, built by the website's own code."""
    import deals
    feeds_dir = feeds_dir or Path(__file__).resolve().parent / "feeds"
    rows, _ = site.load(db_path)
    pages = site.group(rows)
    promos, _, _, _ = deals.collect_promotions(feeds_dir, unrated=deals.unrated_brands(db_path))
    site.LOGOS.update(p.stem for p in (Path(__file__).resolve().parent.parent / "logos").glob("*.webp"))
    follow = json.loads(site.myshop_brands(site.collect_brands(pages), pages))
    return site.deal_shops(pages, promos), promos, follow


def first_seen_dates():
    """product key -> first-listed date, as build_site.py wrote it earlier in the same run."""
    out = {}
    if site.FIRST_SEEN.exists():
        for line in site.FIRST_SEEN.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#") and "\t" in line:
                k, d = line.split("\t", 1)
                out[k] = d.strip()
    return out


def load(db_path, url):
    makers, products, offers, checked = collect(db_path)
    with psycopg.connect(url, prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA)
            cur.execute(READ_ONLY)
            cur.execute(FEEDBACK)
        conn.commit()
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("TRUNCATE offer, product, maker, category, shelf, meta, deal_shop, promotion, followable")
            logos = Path(__file__).resolve().parent.parent / "logos"
            with cur.copy("COPY maker (id, name, tier, tier_rank, medal, facts, direct, product_count, logo_url, brand_key) FROM STDIN") as cp:
                for m in makers.values():
                    s = site.slug(m["name"])
                    logo = f"https://buybritish.co/logos/{s}.webp" if (logos / f"{s}.webp").exists() else None
                    cp.write_row((m["id"], m["name"], m["tier"], m["tier_rank"], Jsonb(m["medal"]),
                                  Jsonb(m["facts"]), m["direct"], len(m["products"]), logo, site.brand_key(m["name"])))
            with cur.copy("COPY product (id, title, description, category, category_path, gender, image_url, maker_id, "
                          "brand, range, tier, tier_rank, medal, direct, from_price_gbp, total_price_gbp, in_stock, "
                          "merchant_name, affiliate_url, page, subcategory, type, tags, kids, "
                          "was_price_gbp, on_sale, saving_pct, shop, product_key, first_seen, brand_key, shop_key) FROM STDIN") as cp:
                seen = first_seen_dates()
                for p in products.values():
                    was, now = p["was"], p["price"]
                    saving = round((was - now) / was * 100) if was else None
                    cp.write_row(p["row"] + [was, bool(was and p["row"][16]), saving, p["shop"], p["key"],
                                             seen.get(p["key"]), site.brand_key(p["row"][8]), site.shop_key(p["shop"])])
            # Deals: exactly what the website's deals.html shows (same code, same rules).
            shops, promos, follow = deal_data(db_path)
            with cur.copy("COPY followable (key, kind, name, tier, tiers, products, on_sale, logo_url, web_url) FROM STDIN") as cp:
                for f in follow:
                    cp.write_row((f["k"], "shop" if f.get("shop") else "brand", f["n"], f["m"], f.get("ms") or [f["m"]],
                                  f["c"], f["s"], f"https://buybritish.co/logos/{f['k'].split(':', 1)[1]}.webp" if f["l"] else None,
                                  "https://buybritish.co/" + f["u"]))
            with cur.copy("COPY deal_shop (shop, slug, position, tiers, summary, sale_items, promotions, best_pct, "
                          "ends_soonest) FROM STDIN") as cp:
                for i, sh in enumerate(shops):
                    cp.write_row((sh["name"], site.slug(sh["name"]), i, sh["tiers"], site.deal_summary(sh),
                                  len(sh["cards"]), len(sh["promos"]), sh["best"], sh["ends"]))
            with cur.copy("COPY promotion (id, source, shop, tier, brand, title, description, url, starts_on, ends_on, "
                          "pct, exclusive_code, mixed_shop) FROM STDIN") as cp:
                for pr in promos:
                    cp.write_row((pr["id"], pr["source"], pr["shop"], pr["tier"], pr["brand"], pr["title"],
                                  pr["description"] or None, pr["url"] or None, pr["starts"], pr["ends"], pr["pct"],
                                  pr.get("exclusive_code"), bool(pr.get("mixed"))))
            with cur.copy("COPY offer (id, product_id, merchant_name, direct, item_price_gbp, delivery_price_gbp, "
                          "total_price_gbp, availability, affiliate_url, last_seen_at, was_price_gbp, rrp_gbp) FROM STDIN") as cp:
                for o in offers:
                    cp.write_row(o)
            cats = {}
            for p in products.values():
                c = cats.setdefault(p["row"][3] or "Other", [0, 0])
                c[0] += 1
                c[1] += p["row"][16]
            with cur.copy("COPY category (name, products, in_stock) FROM STDIN") as cp:
                for name, (n, n_in) in sorted(cats.items()):
                    cp.write_row((name, n, n_in))
            shelves = {}
            for p in products.values():
                pg, sec, kind, in_stock = p["row"][19], p["row"][20], p["row"][21], p["row"][16]
                if pg:
                    n = shelves.setdefault((pg, sec, kind), [0, 0])
                    n[0] += 1
                    n[1] += in_stock
            position = {}
            for pg, cfg in site.PAGES.items():
                for label, _, types, other in site.display_sections(cfg):
                    for t in [t for t, _ in types] + [other]:
                        position.setdefault((pg, label, t), len(position))
            with cur.copy("COPY shelf (page, page_title, subcategory, type, position, products, in_stock) FROM STDIN") as cp:
                for (pg, sec, kind), (n, n_in) in sorted(shelves.items(), key=lambda kv: position.get(kv[0], 9999)):
                    cp.write_row((pg, site.PAGES[pg]["title"], sec, kind, position.get((pg, sec, kind), 9999), n, n_in))
            for k, v in {"prices_checked": checked or "", "loaded_at": datetime.now(timezone.utc).isoformat(),
                         "makers": str(len(makers)), "products": str(len(products)),
                         "offers": str(len(offers)),
                         "on_sale": str(sum(bool(p["was"] and p["row"][16]) for p in products.values())),
                         "deal_shops": str(len(shops)), "promotions": str(len(promos))}.items():
                cur.execute("INSERT INTO meta (key, value) VALUES (%s, %s)", (k, v))
    tiers = {}
    for p in products.values():
        tiers[p["row"][10]] = tiers.get(p["row"][10], 0) + 1
    print(f"Loaded {len(makers)} makers, {len(products)} products ({tiers}), {len(offers)} offers. "
          f"Prices checked {checked}.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not os.environ.get("DATABASE_URL"):
        print("Usage: DATABASE_URL=postgresql://... python cloud_load.py buybritish.db")
        sys.exit(1)
    load(sys.argv[1], os.environ["DATABASE_URL"])
