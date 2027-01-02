"""Build the whole buybritish.co site from the product database.

Usage (from D:\\Dev\\buybritish-poc, after running import.py):

    python build_site.py --db buybritish.db --out path\\to\\Buy-British-repo

Pages show "Prices checked <date>", taken from when import.py last ran. If a
feed file you imported was downloaded earlier than that, add
--checked YYYY-MM-DD with the oldest download date so the pages don't
overstate how fresh the prices are.

Writes every page (index, shop, search, clothing, bags, health-beauty,
for-brands, about, contact), one page per product under p/, plus site.css,
site.js and products.json (the search index) into --out. The p/ folder is
emptied and rebuilt on every run. Page wording for Home, About and
Contact lives in this file: edit it here, not in the generated .html files,
or the next run will overwrite your change.

MEDALS: nothing here is generated or guessed. A product only appears, and only
gets a medal, if its merchant is listed in BRANDS in brands.py with a tier and a
public source for the claim. Add a merchant there (after checking where it is
based and where it makes things) to put its products on the site and in the app.
"""
import argparse
import hashlib
import html
import json
import re
import sqlite3
from urllib.parse import quote
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

# --- Evidence: which merchants have a medal, and why, lives in brands.py -----
# (shared with api/app.py so the site and the app always agree).
from brands import BRANDS, brand_for

TIER_NAME = {"gold": "Gold", "silver": "Silver", "bronze": "Bronze"}
# Who a product is for. import.py records women | men | unisex, or nothing.
GENDER_NAME = OrderedDict([("women", "Women's"), ("men", "Men's"), ("kids", "Kids & baby"), ("unisex", "Unisex"),
                           ("", "Unspecified")])
TIER_COLOURS = {  # metal, dark ring -- from the app's theme.ts
    "gold": ("#F5B820", "#A8770A"),
    "silver": ("#D3DAE3", "#7F8B9B"),
    "bronze": ("#D4874A", "#8A4F22"),
}

# --- Pages: which products go where, and how they are grouped ---------------
# Each section is (heading, regex tested against "category_path | title").
# First match wins; products matching nothing on any page are left out.
PAGES = OrderedDict([
    ("clothing", {
        "file": "clothing.html",
        "title": "Clothing",
        "intro": "Socks, leather and sheepskin jackets, coats, gloves and accessories from British brands.",
        "cover": "Coats & jackets",
        "sections": [
            ("Kids & baby", r"baby, child & toys|\bbaby\b|toddler|\bkids?\b|children|\bboys?\b|\bgirls?\b"),
            ("Socks", r"\bsocks?\b"),
            ("Activewear", r"activewear|training top|running|base ?layer|cycling jersey"),
            ("Coats & jackets", r"coats & jackets|\bjacket|\bcoat\b"),
            ("Gilets", r"gilet"),
            ("Tops & knitwear", r"shirts & tops|\btop\b|t-shirt|jumper|cardigan|\bknit|polo|shirt|sweatshirt|hoodie|sweater|\btee\b"),
            ("Trousers & skirts", r"trousers|jeans|skirt|shorts|joggers|chinos"),
            ("Shoes & slippers", r"> shoes|slipper|\bboot|loafer|brogue|sandal|espadrille|trainer|sneaker"),
            ("Gloves", r"glove|mitten"),
            ("Belts", r"\bbelts?\b"),
            ("Hats & scarves", r"hats|scarves|\bhat\b|scarf|snood|\bcap\b|beanie"),
            ("Jewellery", r"\bring\b|necklace|earring|bracelet|bangle|pendant|jewel|anklet|brooch"),
            ("More clothing", r"^clothing & accessories > clothing|^fashion|brand:(lyle & scott|kite clothing)"),
        ],
    }),
    ("bags", {
        "file": "bags.html",
        "title": "Bags & leather goods",
        "intro": "Handbags, wallets, travel bags and small leather goods from British brands.",
        "cover": "Handbags",
        "sections": [
            ("Wallets & purses", r"wallets & money clips|\|.*(wallet|purse|card holder)"),
            ("Backpacks", r"backpack"),
            ("Holdalls & travel bags", r"duffel|holdall|weekend|^bags > luggage|\|.*suitcase"),
            ("Messenger & work bags", r"messenger|briefcase|reporter|laptop"),
            ("Wash bags", r"toiletry|washbag|wash bag"),
            ("Bum bags", r"bum bag"),
            ("Bag straps", r"bag strap"),
            ("Handbags", r"handbags|luggage & bags|\bbag\b"),
            ("Small leather goods", r"glasses case|phone|airtag|keyring|passport|luggage tag|pen case|pouch"),
        ],
    }),
    ("health-beauty", {
        "file": "health-beauty.html",
        "title": "Health & beauty",
        "intro": "Soaps, shampoo bars, skincare and bath products made in Britain.",
        "cover": "Gift sets",
        "sections": [
            ("Gift sets", r"gift|\bset\b|\bduo\b|collection|trio|bundle|\d+ pack|mixed pack"),
            ("Hand wash", r"hand wash|liquid hand soap|hand & body wash"),
            ("Hand creams & lotions", r"hand cream|lotion|moisturis|body butter|body cream|hand therapy"),
            ("Soap bars", r"bar soap|soap bar|\|.*\bsoap\b|body bar|hand blocks|off cuts"),
            ("Hair care", r"^(?!.*\bdogs?\b).*(haircare|shampoo|conditioner|hair mask|hair serum|hair mousse|hair & scalp)"),
            ("For dogs", r"\bdogs?\b"),
            ("Period care", r"\bpads?\b|tampon|period|panty ?liners?|menstrual"),
            ("Oral care", r"toothpaste|toothbrush|dental floss|\bfloss\b|mouthwash"),
            ("Deodorant", r"deodorant"),
            ("Make-up & lips", r"lipstick|lip balm|mascara|foundation|eyeliner|make-?up|blush|concealer|nail"),
            ("Vitamins & wellbeing", r"vitamin|supplement|capsule|tablets|tincture|essential oil|aromatherapy"),
            ("Bath, shower & body", r"."),
        ],
    }),
])
PAGES["cycling"] = {
    "file": "cycling.html",
    "title": "Cycling",
    "intro": "Bikes, frames, parts and accessories from British brands.",
    "cover": "Road bikes",
    "sections": [
        ("Ex-demo & clearance bikes", r"^outlet >"),
        ("Electric bikes", r"electric|e-bike"),
        ("Gravel & adventure bikes", r"gravel|adventure"),
        ("Commuter & hybrid bikes", r"commuter|hybrid"),
        ("Road bikes", r"^bikes >|^cycling"),
        ("Frames & forks", r"frames & forks|frameset"),
        ("Parts", r"^parts >|parts & accessories"),
        ("Accessories", r"."),
    ],
}
PAGES["outdoors"] = {
    "file": "outdoors.html",
    "title": "Outdoors & water sports",
    "intro": "Camping gear, paddleboards and outdoor kit from British brands.",
    "cover": "Paddleboards",
    "sections": [
        ("Paddleboards", r"paddle ?board|\bsup\b|kayak"),
        ("Paddleboard spares", r"sports equipment"),
        ("Tents & awnings", r"\btents?\b|awning|gazebo|shelter"),
        ("Camping furniture", r"chair|table|\bbed\b|stool|camp kitchen"),
        ("For dogs", r"\bdogs?\b"),
        ("Outdoor clothing", r"clothing|jacket|hoodie|beanie|\bhat\b"),
        ("More outdoor gear", r"."),
    ],
}
PAGES["crafts"] = {
    "file": "crafts.html",
    "title": "Knitting & crafts",
    "intro": "Yarn and craft supplies from British brands.",
    "cover": "Yarn",
    "sections": [
        ("Value packs", r"value pack|\d+ ball"),
        ("Yarn", r"."),
    ],
}
PAGES["food"] = {
    "file": "food.html",
    "title": "Food & drink",
    "intro": "Meat, cheese, chocolate, honey and larder favourites from British producers.",
    "cover": "Meat & poultry",
    # Matched against "path | title | brand:<maker>", so a producer can be placed by name
    # when its product titles don't say what they are (e.g. cheeses called "Blencathra").
    "sections": [
        ("Gift sets & bundles", r"bundle|\bduo\b|\btrio\b|big brine|gift|collection|selection|tasting|taster"),
        ("Kitchenware", r"brand:netherton foundry"),
        ("Charcuterie", r"salami|chorizo|nduja|pepperoni|bresaola|coppa|pancetta|p[âa]t[ée]|rillettes|croute"
                        r"|beer sticks|salumi|fromage de tete|jambon|meateors|charcuterie|brand:(bray cured|cobble lane)"),
        ("Meat & poultry", r"beef|lamb|pork|turkey|chicken|venison|steak|bacon|sausage|burger|gammon|\bham\b|wagyu"
                           r"|brisket|goose|mince|black pudding|haggis|chipolata|oxtail|barnsley|chateaubriand"),
        ("Fish & seafood", r"salmon|trout|sardine|whelk|caviar|brand:(ullapool smokehouse|sea sisters)"),
        ("Cheese", r"cheese|brie|brand:(appleby creamery|cote hill|usk valley|feltham)"),
        ("Tea, coffee & soft drinks", r"\btea\b|coffee|kefir|hot chocolate|aperitivo|brand:(botivo|tetrim teas|piqi)"),
        ("Chocolate & sweet treats", r"chocolate|fudge|caramel|welsh ?cakes|ballotin|shards|granola|spread"),
        ("Honey", r"honey"),
        ("Oils, vinegars & dressings", r"\boil\b|vinegar|dressing|mayonnaise"),
        ("Pasta, bread & snacks", r"pasta|conchiglie|fusilli|penne|maniche|crispbread|pitta|biscuit|crackers"),
        ("Sea salt & seasonings", r"brand:cornish sea salt|salt flakes|salt crystals|\bsalt\b|seasoning|rub"),
        ("Larder & store cupboard", r"^groceries"),
        ("Sauces, chutneys & jams", r"."),
    ],
}
PAGES["home"] = {
    "file": "home.html",
    "title": "Home & garden",
    "intro": "Household cleaning, homeware, garden and pet products from British brands.",
    "cover": "Laundry",
    "sections": [
        ("Laundry", r"laundry|washing powder|washing liquid|fabric conditioner|fabric softener|stain|non-bio|bio laundry"),
        ("Washing up & dishwasher", r"washing up|dishwasher|rinse aid"),
        ("Household cleaners", r"cleaner|spray|limescale|toilet|bleach|sanitiser|degreaser|descaler|floor|glass|polish"),
        ("Pets", r"^pets|\bdogs?\b|\bcats?\b|\bpet\b"),
        ("Garden & wildlife", r"\|.*(gardening|garden\b(?!.*brand:)|seeds?\b|seedball|\bbird|solar|planter|plant pot|grow|wildflower|hedgehog|bee hotel|watering)"),
        ("Rugs, mats & textiles", r"\brug\b|\bmat\b|doormat|cushion|throw|blanket|towel|bedding|duvet|pillow|sheet"),
        ("Kitchen & dining", r"kitchen|\bmug\b|\bcup\b|bowl|plate|cutlery|bottle|lunch|food storage|\bwrap|tea towel|coaster"),
        ("Candles & home decor", r"candle|diffuser|decor|vase|frame|basket|ornament|decoration"),
        ("Books", r"\bbook|paperback|hardback"),
        ("More for the home", r"."),
    ],
}
PAGES["kids"] = {
    "file": "kids.html",
    "title": "Toys & baby",
    "intro": "Toys, games and baby care from British brands.",
    "cover": "Toys & games",
    "sections": [
        # Matched on the title only (after the first "|"): the category name itself says "Toys".
        ("Toys & games", r"\|.*(\btoys?\b|\bgames?\b|puzzle|jigsaw|\bblocks\b|\btrains?\b|\bdolls?\b|teddy|soft toy"
                         r"|\bplay ?(set|mat|dough|house)|craft kit|stacking|rattle|comforter)"),
        ("Baby & kids' care", r"\|.*(nappy|nappies|wipes|\bwash\b|lotion|balm|salve|shampoo|conditioner|toothpaste"
                              r"|toothbrush|cream|\boil\b|sun ?screen|spf|bubble bath|\bpads?\b|\bbath\b|fizzers?|moisturiser"
                              r"|detangler|hand foam|bath dust)"),
    ],
}
PAGES["tech"] = {
    "file": "tech.html",
    "title": "Tech & accessories",
    "intro": "Phones, earbuds, phone cases and tech accessories from British brands.",
    "cover": "Phone cases",
    "sections": [
        ("Phones", r"> phones \|"),
        ("Headphones & earbuds", r"> headphones & earbuds \|"),
        ("Speakers & watches", r"> (speakers|smartwatches) \|"),
        ("Case add-ons", r"add-on|kickstand|lanyard|strap|grip"),
        ("Phone cases", r"\bcases?\b"),
        ("Screen protection", r"screen|protector|tempered glass"),
        ("Charging & power", r"charg|power|cable|battery|magsafe"),
        ("More tech", r"."),
    ],
}
# Sub-categories and types for the bigger pages live in taxonomy.py (approved 9 Dec 2026).
import taxonomy as tx  # noqa: E402

PAGES["food"].update(sections=tx.FOOD, match_order=tx.FOOD_MATCH, tags=tx.FOOD_TAGS, tags_title="Dietary",
                     cover="Meat, fish & dairy")
PAGES["clothing"].update(sections=tx.CLOTHING, match_order=tx.CLOTHING_MATCH, kids=tx.CLOTHING_KIDS,
                         cover="Coats & jackets")
PAGES["health-beauty"].update(sections=tx.HEALTH, match_order=tx.HEALTH_MATCH, cover="Gift sets")
PAGES["home"].update(sections=tx.HOME, match_order=tx.HOME_MATCH, cover="Cleaning")
PAGES["outdoors"].update(sections=tx.OUTDOORS, match_order=tx.OUTDOORS_MATCH, cover="Paddleboards & watersports")
PAGES["cycling"].update(sections=tx.CYCLING, match_order=tx.CYCLING_MATCH, display=tx.CYCLING_DISPLAY,
                        tags=tx.CYCLING_TAGS, tags_title="Bike features", cover="Road bikes")


def sections_of(cfg):
    """Every section as (label, path regex, [(type, regex)], label for products the path placed)."""
    out = []
    for s in cfg["sections"]:
        out.append(s if len(s) == 4 else (s[0], s[1], [], ""))
    return out


def display_sections(cfg):
    secs = {s[0]: s for s in sections_of(cfg)}
    order = cfg.get("display") or [s[0] for s in cfg["sections"]]
    return [secs[k] for k in order]


def classify(page, path, title, maker):
    """(section, type) for a product on a page, or (None, None) if it has no place there."""
    cfg = PAGES[page]
    secs = {s[0]: s for s in sections_of(cfg)}
    order = [secs[k] for k in (cfg.get("match_order") or [s[0] for s in cfg["sections"]])]
    short = f"{title} | brand:{maker}".lower()
    full = f"{path} | {short}".lower()
    for label, _, types, _ in order:
        for t, rx in types:
            if re.search(rx, short):
                return label, t
    for label, rx, _, other in order:
        if rx and re.search(rx, full):
            return label, other
    return None, None


def tags_for(page, section, path, title, maker):
    short = f"{title} | brand:{maker}".lower()
    full = f"{path} | {short}".lower()
    out = []
    for tag in PAGES[page].get("tags", []):
        label, rx, on = tag[:3]
        only = tag[3] if len(tag) > 3 else None
        if (only is None or section in only) and re.search(rx, full if on == "full" else short):
            out.append(slug(label))
    return out


def pages_for(mid, feed_brand, path):
    top = path.split(">")[0].strip()
    return (PAGE_FOR_MERCHANT.get(f"{mid}:{feed_brand}") or CATEGORY_PAGES.get(mid, {}).get(top)
            or PAGE_FOR_MERCHANT.get(mid, []))


# Which pages each merchant's products can appear on. Awin merchants are keyed
# by advertiser ID, brand-direct shops by their brands.py key ("direct:...").
PAGE_FOR_MERCHANT = {"101517": ["health-beauty"], "26373": ["bags", "clothing"], "105045": ["bags"],
                     "27626": ["clothing"], "118257": ["health-beauty"], "72943": ["health-beauty"],
                     "5923": ["cycling"], "129207": ["bags", "clothing"],
                     "112254": ["food"], "11300": ["outdoors"], "36890": ["outdoors"],
                     "5010": ["clothing", "outdoors"], "114768": ["crafts"], "75682": ["food"],
                     "24469": ["bags", "clothing"], "125558": ["clothing"],
                     "123482": ["bags"], "28863": ["food"], "3578": ["food"],
                     "direct:mous": ["tech"], "direct:nothing": ["tech"],
                     # Multi-brand retailers can place each maker separately, keyed "<id>:<feed brand>".
                     "3651:Kite Clothing": ["clothing"],
                     # Moved with the sub-categories (9 Dec 2026): cast-iron pans to Home, firehose
                     # wallets and bags to Bags (their homeware stays in Home), wake-up lights to Home.
                     "75682:Netherton Foundry": ["home"], "3651:Elvis & Kresse": ["bags", "home"],
                     "3651:Lumie": ["home"]}

# A multi-brand retailer's products can go by the retailer's own top-level category
# (the part of category_path before " > "), when no "<id>:<brand>" entry says otherwise.
CATEGORY_PAGES = {"3651": {"Beauty, Health & Wellbeing": ["health-beauty"], "Groceries & Everyday": ["food"],
                           "Cleaning & Household": ["home"], "Home & Garden": ["home"], "Pets": ["home"],
                           "Christmas Gifts": ["home"], "Fashion": ["clothing", "bags"],
                           "Baby, Child & Toys": ["kids", "clothing"]},
                  "direct:mous": {"Electronics": ["tech"], "Bags": ["bags"]}}

# Home page rails: (page, section, how many). Picks are spread evenly through
# each section, so they change as stock changes but not on every run.
POPULAR = [("clothing", "Coats & jackets", 3), ("bags", "Handbags", 2), ("health-beauty", "Gift sets", 2),
           ("clothing", "Accessories", 1), ("bags", "Wallets & purses", 1), ("health-beauty", "Hands", 1),
           ("clothing", "Shoes & slippers", 1), ("bags", "Holdalls & travel bags", 1)]
GOLD_PICKS = 10

SMALL_WORDS = {"and", "in", "of", "with", "for", "the", "a", "to", "on"}


def esc(s):
    return html.escape(str(s), quote=True)


def title_case(s):
    words = re.sub(r"\s+", " ", s.strip()).split(" ")
    out = []
    for i, w in enumerate(words):
        if re.match(r"^\d", w) or (i and w in SMALL_WORDS) or w in {"ml", "g", "kg", "cm"}:
            out.append(w)
        elif w in {"ii", "iii", "iv", "uk", "xl"}:
            out.append(w.upper())
        else:
            out.append("-".join(p[:1].upper() + p[1:] for p in w.split("-")))
    return " ".join(out)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def product_key(mid, feed_brand, title):
    """Stable id for a product across daily rebuilds (database row ids are not). A product here is
    one tile: the merchant's sizes and colours grouped by (merchant, feed brand, product name),
    exactly as group() does, so the key is a short hash of those three. Feed item ids aren't used
    because each size has its own and the cheapest one changes."""
    raw = f"{mid}|{(feed_brand or '').strip().lower()}|{(title or '').strip().lower()}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def brand_key(name):
    """Followable maker (the brand with the medal rating): brand:<slug>, as in brands/<slug>.html."""
    return f"brand:{slug(name)}"


def shop_key(name):
    return f"shop:{slug(name)}"


def multi_brand_shops():
    """Shops that sell several makers we rate (Farmfetch, Ethical Superstore...): these can be
    followed as a shop as well as brand by brand."""
    return {b.get("retailer") or b["name"] for b in BRANDS.values() if "makers" in b and b.get("listed") is not False}


MULTI_SHOPS = multi_brand_shops()


def price(p):
    return f"£{p:,.2f}"


def image(url, width=480):
    """A product photo at tile size, served from a worldwide cache.

    Shopify photos are already resized and cached worldwide by Shopify. Everything else
    (Ethical Superstore, Ribble, BigCommerce shops) comes from the shop's own server at full
    size, so it goes through wsrv.nl, a free image cache that resizes it, converts it to WebP
    and serves it from servers near the visitor. If wsrv.nl fails, the page script falls back
    to the original photo (see photoFailed)."""
    if not url:
        return url
    if "cdn.shopify.com" in url:
        return url + ("&" if "?" in url else "?") + f"width={width}"
    return f"https://wsrv.nl/?url={quote(url, safe='')}&w={width}&we&output=webp&q=80"


def load(db_path):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    # A database built before import.py recorded gender has no such column.
    has_gender = any(r["name"] == "gender" for r in con.execute("PRAGMA table_info(product)"))
    has_was = any(r["name"] == "was_price_gbp" for r in con.execute("PRAGMA table_info(offer)"))
    rows = con.execute(f"""
        SELECT m.awin_advertiser_id AS mid, p.brand, p.normalized_title AS title,
               COALESCE(p.category_path, '') AS path, p.image_url, p.description,
               {"p.gender" if has_gender else "NULL"} AS gender,
               o.delivery_price_gbp AS delivery, o.item_price_gbp AS price, o.affiliate_url, o.last_seen_at,
               {"o.was_price_gbp" if has_was else "NULL"} AS was
        FROM offer o JOIN product p ON p.id = o.product_id
                     JOIN merchant m ON m.id = o.merchant_id
        WHERE o.availability = 'in_stock' AND o.item_price_gbp > 0
          AND p.image_url IS NOT NULL AND p.image_url != ''
          AND (o.affiliate_url LIKE 'https://www.awin1.com/%' OR m.awin_advertiser_id LIKE 'direct:%')
        ORDER BY o.item_price_gbp""").fetchall()
    checked = con.execute("SELECT MAX(last_seen_at) FROM offer").fetchone()[0]
    return rows, datetime.fromisoformat(checked)


def group(rows):
    """One card per (merchant, brand, title): sizes and colours collapse together."""
    pages = {k: OrderedDict((s[0], []) for s in display_sections(cfg)) for k, cfg in PAGES.items()}
    seen = {}
    for r in rows:
        b = brand_for(r["mid"], r["brand"], r["title"])
        if not b:
            continue
        key = (r["mid"], r["brand"], r["title"])
        if key in seen:  # rows are cheapest-first, so the first one is the "from" price
            if r["price"] > seen[key]["price"]:
                seen[key]["varies"] = True
            seen[key]["_genders"].append(r["gender"] or "")
            continue
        for page in pages_for(r["mid"], r["brand"], r["path"]):
            heading, kind = classify(page, r["path"], r["title"], b["name"])
            if heading:
                card = dict(r, b=b, varies=False, page=page, section=heading, type=kind,
                            id=product_key(r["mid"], r["brand"], r["title"]),
                            tags=tags_for(page, heading, r["path"], r["title"], b["name"]))
                kids = PAGES[page].get("kids")
                card["_kids"] = bool(kids and re.search(kids, f'{r["path"]} | {r["title"]} | brand:{b["name"]}'.lower()))
                # On sale only when the retailer supplied a higher earlier price for the price we show.
                # The saving is worked out from the two supplied prices for sorting only; we never show
                # it as our own claim.
                card["save"] = round((r["was"] - r["price"]) / r["was"] * 100) if r["was"] else 0
                if r["was"]:
                    card["tags"] = card["tags"] + ["on-sale"]
                card["_genders"] = [card["gender"] or ""]
                seen[key] = card
                pages[page][heading].append(card)
                break
    for key, page in pages.items():
        rank = {}
        for label, _, types, other in sections_of(PAGES[key]):
            rank.update({t: i for i, (t, _) in enumerate(types)})
            rank.setdefault(other, len(types))
        for cards in page.values():
            cards.sort(key=lambda c: (rank.get(c["type"], 99), c["title"]))
    # Who each card is for, across its sizes and colours: men's and women's
    # versions under one name make it unisex; otherwise it takes the gender only
    # if at least half its variants state it (one "Mens Edit" pack doesn't make
    # every scent men's).
    for page in pages.values():
        for cards in page.values():
            for c in cards:
                stated = [g for g in c["_genders"] if g]
                kinds = set(stated)
                if len(kinds) > 1:
                    c["gender"] = "unisex"
                elif kinds and len(stated) * 2 >= len(c["_genders"]):
                    c["gender"] = kinds.pop()
                else:
                    c["gender"] = ""
                if c.get("_kids"):
                    c["gender"] = "kids"
    used = set()
    for page in pages.values():
        for cards in page.values():
            for c in cards:
                base = slug(c["title"]) or "product"
                c["slug"], n = base, 1
                while c["slug"] in used:
                    n += 1
                    c["slug"] = f"{base}-{n}"
                used.add(c["slug"])
    return pages


def spread(cards, n):
    """n cards spaced evenly through a list."""
    if not cards:
        return []
    n = min(n, len(cards))
    return [cards[(2 * i + 1) * len(cards) // (2 * n)] for i in range(n)]


def medal_symbols():
    out = ['<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>']
    for tier, (metal, dark) in TIER_COLOURS.items():
        out.append(f'''<symbol id="medal-{tier}" viewBox="0 0 40 46">
<path d="M11 27 L6 43.5 L11.8 40.6 L15.2 45 L19.5 30.5 Z" fill="#C8102E" stroke="#0B2545" stroke-width="2" stroke-linejoin="round"/>
<path d="M29 27 L34 43.5 L28.2 40.6 L24.8 45 L20.5 30.5 Z" fill="#1D4E9E" stroke="#0B2545" stroke-width="2" stroke-linejoin="round"/>
<path d="M13.2 29 L10 39.6M26.8 29 L30 39.6" stroke="#fff" stroke-width="1.4" stroke-linecap="round"/>
<circle cx="20" cy="18.5" r="17" fill="{metal}" stroke="#0B2545" stroke-width="2.4"/>
<circle cx="20" cy="18.5" r="13.4" fill="none" stroke="{dark}" stroke-width="1.3" stroke-dasharray="1.8 2.2"/>
<g transform="translate(10.5 13.75) scale(.3167)"><rect width="60" height="30" fill="#012169"/>
<path d="M0 0 L60 30 M60 0 L0 30" stroke="#fff" stroke-width="7"/><path d="M0 0 L60 30 M60 0 L0 30" stroke="#C8102E" stroke-width="3"/>
<path d="M30 0 V30 M0 15 H60" stroke="#fff" stroke-width="11"/><path d="M30 0 V30 M0 15 H60" stroke="#C8102E" stroke-width="6"/></g>
<rect x="10.5" y="13.75" width="19" height="9.5" rx="1.2" fill="none" stroke="#0B2545" stroke-width="1.5"/>
<path d="M7.6 12.4 C9 8.6 12 5.6 15.8 4.4" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" opacity=".85"/>
<circle cx="20" cy="30" r="1.6" fill="{dark}"/></symbol>''')
    out.append('<symbol id="heart" viewBox="0 0 24 24"><path d="M12 20.6s-7.6-4.6-9.3-9.4C1.5 7.8 3.6 4.4 7 4.2c2-.1 3.8 1 5 2.7 1.2-1.7 3-2.8 5-2.7 3.4.2 5.5 3.6 4.3 7-1.7 4.8-9.3 9.4-9.3 9.4z"/></symbol>')
    out.append("</defs></svg>")
    return "".join(out)


def medal(tier, size, decorative=False):
    label = 'aria-hidden="true"' if decorative else f'role="img" aria-label="{TIER_NAME[tier]} medal rating"'
    return (f'<svg class="medal" width="{size}" height="{round(size * 46 / 40)}" {label}>'
            f'<use href="#medal-{tier}"/></svg>')


def podium():
    return ('<div class="podium" aria-hidden="true">'
            f'<span>{medal("silver", 64, True)}</span><span class="first">{medal("gold", 92, True)}</span>'
            f'<span>{medal("bronze", 64, True)}</span></div>')


NAV = [("index.html", "Home"), ("shop.html", "Products"), ("brands.html", "Brands"), ("deals.html", "Deals"),
       ("myshop.html", "My Shop")]  # Contact us is in the footer


def search_form(root, cls="", value="", form_id=""):
    return f'''<form class="search {cls}" action="{root}search.html" method="get" role="search"{f' id="{form_id}"' if form_id else ""}>
      <input type="search" name="q" value="{esc(value)}" placeholder="Search British brands and products" aria-label="Search British brands and products" autocomplete="off">
      <button type="button" class="search-clear" aria-label="Clear search" hidden>✕</button>
      <button type="submit" class="search-go">Go</button>
    </form>'''


def layout(file, title, description, body, current, root="", header_search=True):
    def nav_link(h, t):
        cur = ' aria-current="page"' if h == current else ""
        if h == "myshop.html":  # count of saved products and followed brands, filled in by site.js
            return (f'      <a class="nav-myshop" href="{root}{h}"{cur}><svg class="nav-heart" width="18" height="18" aria-hidden="true">'
                    f'<use href="#heart"/></svg><span class="nav-label">{t}</span><span class="nav-count" hidden></span></a>')
        return f'      <a href="{root}{h}"{cur}>{t}</a>'
    links = "\n".join(nav_link(h, t) for h, t in NAV)
    r = root
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(title)}</title>
  <link rel="icon" type="image/png" href="{r}favicon.png">
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="https://buybritish.co/{"" if file == "index.html" else file}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="preconnect" href="https://wsrv.nl">
  <link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;700&family=Source+Serif+4:wght@600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="{r}site.css?v={ASSET_V}">
  <!-- Cloudflare Web Analytics: cookie-free visit counts -->
  <script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{{"token": "baa12abd27ff42b4baea81982227c0eb"}}'></script>
</head>
<body>
{medal_symbols()}
<header class="header">
  <nav class="nav" aria-label="Main navigation">
    <a class="logo" href="{r}index.html"><picture><source type="image/webp" srcset="{r}buybritish-logo-dark-360.webp?v={LOGO_V} 2x, {r}buybritish-logo-dark-540.webp?v={LOGO_V} 3x"><img src="{r}buybritish-logo-dark-360.png?v={LOGO_V}" alt="BuyBritish — Supporting British Brands" class="site-logo" width="180" height="60" fetchpriority="high"></picture></a>
    {search_form(r, "search-header") if header_search else ""}
    <div class="nav-links">
{links}
    </div>
  </nav>
</header>
<main class="container">
{body}
</main>
<footer class="footer">
  <div class="footer-inner">
    <nav class="footer-links" aria-label="Footer">
      <a href="{r}about.html">About us</a>
      <a href="{r}for-brands.html">For brands and retailers</a>
      <a href="{r}contact.html">Contact us</a>
      <a href="{r}contact.html#feedback">Feedback</a>
    </nav>
    <p class="footer-social">{social_footer()}</p>
    <p class="copy">© {datetime.now().year} BuyBritish</p>
  </div>
</footer>
<script src="{r}site.js?v={ASSET_V}" defer></script>
</body>
</html>
'''


def chips(b, size=20, sale=False):
    tier = b["tier"]
    direct = '<span class="chip chip-direct">Direct</span>' if b["direct"] else ""
    badge = '<span class="chip chip-sale">Sale</span>' if sale else ""
    return f'<span class="chip chip-{tier}">{medal(tier, size)}{TIER_NAME[tier]}</span>{direct}{badge}'


SALE_TAG = ' <span class="sale-tag">Sale</span>'


def fav_button(name, cls="fav", text=""):
    """Heart that saves a product to My Shop (site.js does the saving; it starts unpressed)."""
    label = f'<span class="fav-text">{text}</span>' if text else ""
    return (f'<button type="button" class="{cls}" aria-pressed="false" aria-label="Save {esc(name)}">'
            f'<svg width="20" height="20" aria-hidden="true"><use href="#heart"/></svg>{label}</button>')


def follow_button(key, name, tier, url, small=False, named=False):
    """Follow a brand (the maker with the medal rating) or a multi-brand shop. url is from the site root.
    named: say whose ("Follow Ethical Superstore"), where it sits next to another Follow button."""
    label = f' data-label="{esc(name)}"' if named else ""
    text = f"Follow {esc(name)}" if named else "Follow"
    return (f'<button type="button" class="follow{" follow-sm" if small else ""}{" follow-shop" if key.startswith("shop:") else ""}" data-follow="{key}" data-name="{esc(name)}" '
            f'data-m="{tier or ""}" data-u="{esc(url)}"{label} aria-pressed="false" aria-label="Follow {esc(name)}">{text}</button>')


def brand_follow(b, small=False, named=False):
    return follow_button(brand_key(b["name"]), b["name"], b["tier"], f'brands/{slug(b["name"])}.html', small, named)


def shop_follow(name, tier=None, small=False, named=False):
    return follow_button(shop_key(name), name, tier, f"search.html?shop={quote(name)}", small, named)


def card_html(c, root=""):
    b = c["b"]
    tier = b["tier"]
    name = title_case(c["title"])
    amount = ("From " if c["varies"] else "") + price(c["price"])
    kind = f' data-t="{slug(c["section"])}--{slug(c["type"])}"' if c.get("type") else ""
    tags = f' data-tags="{" ".join(c["tags"])}"' if c.get("tags") else ""
    save = f' data-save="{c["save"]}"' if c.get("save") else ""
    sale = f' data-w="{c["was"]}"' if c.get("was") else ""
    return f'''<li class="card" data-id="{c["id"]}" data-pr="{c["price"]}"{sale} data-g="{c["gender"]}" data-m="{tier}" data-p="{c["page"]}" data-sc="{slug(c["section"])}"{kind}{tags}{save}>
  <a href="{root}p/{c["slug"]}.html">
    <div class="thumb"><img src="{esc(image(c["image_url"]))}" alt="{esc(name)}" loading="lazy" width="480" height="600">
      <span class="chips">{chips(b)}</span></div>
    <div class="card-body">
      <span class="brand">{esc(b["name"])}</span>
      <span class="name">{esc(name)}</span>
      <span class="price">{amount}{f' <s class="was">{price(c["was"])}</s>' + SALE_TAG if c.get("was") else ""}</span>
      <span class="origin">{esc(b["origin"])}</span>
      <span class="strip"><span>{esc(b.get("retailer") or b["name"])}</span><b>View ›</b></span>
    </div>
  </a>
  {fav_button(name)}
</li>'''


def rail(heading, kicker, cards, link, link_text):
    return f'''  <section class="rail-section">
    <div class="rail-head">
      <div><p class="kicker">{esc(kicker)}</p><h2>{esc(heading)}</h2></div>
      <div class="rail-controls">
        <a class="text-link" href="{link}">{esc(link_text)} ›</a>
        <button type="button" class="rail-btn" data-dir="-1" aria-label="Scroll {esc(heading)} back">‹</button>
        <button type="button" class="rail-btn" data-dir="1" aria-label="Scroll {esc(heading)} forward">›</button>
      </div>
    </div>
    <ul class="rail">
{chr(10).join(card_html(c) for c in cards)}
    </ul>
  </section>'''


def brand_panel(b):
    status = "Verified" if b["status"] == "verified" else "Brand claimed"
    return f'''<div class="brand-panel">
  {medal(b["tier"], 44)}
  <div>
    <h3>{esc(b["name"])} <span class="status status-{b["status"]}">{status}</span></h3>
    <p><strong>{TIER_NAME[b["tier"]]} medal rating:</strong> {esc(b["reason"])}. {esc(b["summary"])}
    <a href="{esc(b["source"])}" rel="noopener" target="_blank">Read their statement</a></p>
  </div>
</div>'''


def category_tiles(pages, counts):
    tiles = []
    for key, cfg in PAGES.items():
        candidates = pages[key][cfg["cover"]] or [c for cards in pages[key].values() for c in cards]
        if not candidates:
            continue  # nothing in stock on this page yet
        cover = spread(candidates, 1)[0]
        tiles.append(f'''<li class="tile"><a href="{cfg["file"]}">
  <div class="thumb"><img src="{esc(image(cover["image_url"]))}" alt="" loading="lazy" width="480" height="600"></div>
  <div class="tile-body"><span class="name">{esc(cfg["title"])}</span>
  <span class="count">{counts[key]} products ›</span></div>
</a></li>''')
    return '<ul class="tiles">\n' + "\n".join(tiles) + "\n  </ul>"


def gender_filters(present=None):
    """Chips for who a product is for. `present` limits them to values on the page."""
    chips = "".join(
        f'<button type="button" class="filter" data-gender="{g or "unspecified"}" data-label="{label}" aria-pressed="false">{label} <span class="n"></span></button>'
        for g, label in GENDER_NAME.items() if present is None or g in present)
    return f'<h3 id="f-for">Who it\'s for</h3><div class="filters" role="group" aria-labelledby="f-for">{chips}</div>'


# FILTER LAYOUT: filters live in a sheet opened from one "Filter" button (a
# bottom sheet on phones, a side panel on wider screens), so products start as
# high up the page as possible. The button shows how many filters are on, and
# each one also appears as a removable chip in a single row that is hidden when
# nothing is on. A new filter is another group inside the sheet.
FILTER_BUTTON = ('<button type="button" class="tool" id="open-filters" aria-haspopup="dialog">Filter '
                 '<span class="badge" id="filter-badge" hidden></span></button>')
ACTIVE_ROW = '<div class="active-filters" id="active-filters" aria-label="Filters applied" hidden></div>'


def filter_sheet(groups):
    return f'''<dialog class="sheet" id="filter-sheet" aria-labelledby="sheet-title">
    <div class="sheet-head"><h2 id="sheet-title">Filters</h2>
      <button type="button" class="sheet-close" id="sheet-close" aria-label="Close filters">✕</button></div>
    <div class="sheet-body">{groups}</div>
    <div class="sheet-foot">
      <button type="button" class="btn btn-outline" id="sheet-clear">Clear all</button>
      <button type="button" class="btn btn-navy" id="sheet-done">Show results</button>
    </div>
  </dialog>'''


def producers_note(brands):
    """Instead of a panel per maker when a page has many (the food page): a summary."""
    golds = sum(b["tier"] == "gold" for b in brands)
    return f'''<div class="brand-panel">
  {medal("gold", 44)}
  <div>
    <h3>{len(brands)} British producers</h3>
    <p>{golds} of them hold a Gold medal rating for things made in Britain; the rest are British brands rated Silver (made abroad, or origin not stated).
    Each product shows its producer's medal rating, and the reason for it on the product page.</p>
  </div>
</div>'''


def category_page(key, cfg, sections, checked):
    sections = OrderedDict((h, c) for h, c in sections.items() if c)
    total = sum(len(c) for c in sections.values())
    brands = []
    for cards in sections.values():
        for c in cards:
            if c["b"] not in brands:
                brands.append(c["b"])
    present = {c["gender"] for cards in sections.values() for c in cards}
    # Sub-category chips filter the page to one sub-category (tap again to show everything);
    # choosing one shows a second row of chips for its types. Both are also dropdowns in the
    # filter sheet. Cards carry data-t="<section>--<type>" and data-tags for the tag filters.
    jump = " ".join(f'<button type="button" class="jump-chip" data-section="{slug(h)}" data-label="{esc(h)}" '
                    f'aria-pressed="false">{esc(h)} <span>{len(c)}</span></button>' for h, c in sections.items())
    type_rows, type_options = [], []
    for h, cards in sections.items():
        kinds = OrderedDict()
        for c in cards:
            if c.get("type"):
                kinds[c["type"]] = kinds.get(c["type"], 0) + 1
        if len(kinds) < 2:
            continue
        chips_ = " ".join(f'<button type="button" class="jump-chip type-chip" data-type="{slug(h)}--{slug(t)}" '
                          f'data-label="{esc(t)}" aria-pressed="false">{esc(t)} <span>{n}</span></button>'
                          for t, n in kinds.items())
        type_rows.append(f'<nav class="jump type-row" data-parent="{slug(h)}" aria-label="Types of {esc(h.lower())}" hidden>'
                         f'{chips_}</nav>')
        type_options += [f'<option value="{slug(h)}--{slug(t)}" data-parent="{slug(h)}">{esc(t)}</option>' for t in kinds]
    section_options = "".join(f'<option value="{slug(h)}">{esc(h)}</option>' for h in sections)
    groups = (f'<h3><label for="section-select">Category</label></h3>'
              f'<div class="select-wrap"><select id="section-select" class="section-select">'
              f'<option value="">All categories</option>{section_options}</select></div>')
    if type_options:
        groups += (f'<h3><label for="type-select">Type</label></h3>'
                   f'<div class="select-wrap"><select id="type-select" class="section-select" disabled>'
                   f'<option value="">All types</option>{"".join(type_options)}</select></div>')
    if len(present) > 1:
        groups += gender_filters(present)
    tag_counts = OrderedDict()
    for tag in cfg.get("tags", []):
        n = sum(slug(tag[0]) in c.get("tags", []) for cards in sections.values() for c in cards)
        if n:
            tag_counts[tag[0]] = n
    n_sale = sum("on-sale" in c.get("tags", []) for cards in sections.values() for c in cards)
    if n_sale:
        groups += (f'<h3 id="f-price">Price</h3><div class="filters" role="group" aria-labelledby="f-price">'
                   f'<button type="button" class="filter" data-tag="on-sale" data-label="On sale" aria-pressed="false">'
                   f'On sale <span class="n">{n_sale}</span></button></div>'
                   f'<h3><label for="page-sort">Sort</label></h3><div class="select-wrap"><select id="page-sort" class="section-select">'
                   f'<option value="">Recommended</option><option value="saving">Biggest saving</option></select></div>')
    if tag_counts:
        tchips = "".join(f'<button type="button" class="filter" data-tag="{slug(t)}" data-label="{esc(t)}" '
                         f'aria-pressed="false">{esc(t)} <span class="n">{n}</span></button>' for t, n in tag_counts.items())
        groups += (f'<h3 id="f-tags">{esc(cfg.get("tags_title", "More filters"))}</h3>'
                   f'<div class="filters" role="group" aria-labelledby="f-tags">{tchips}</div>')
    body = [f'''  <p class="crumb"><a href="shop.html">Products</a> / {esc(cfg["title"])}</p>
  <h1>{esc(cfg["title"])}</h1>
  <p class="lede">{esc(cfg["intro"])} {total} products in stock, each with a medal rating showing how British it is.</p>
  {"".join(brand_panel(b) for b in brands) if len(brands) <= 4 else producers_note(brands)}
  <p class="note">Prices checked {checked:%-d %B %Y}, delivery not included. <a href="for-brands.html#medals">How medal ratings work</a></p>
  <nav class="jump" aria-label="Show one category">{jump}</nav>
  {"".join(type_rows)}
  <div class="tools">{FILTER_BUTTON}</div>
  {ACTIVE_ROW}
  {filter_sheet(groups)}''']
    for heading, cards in sections.items():
        body.append(f'  <h2 id="{slug(heading)}">{esc(heading)}</h2>\n  <ul class="grid">\n'
                    + "\n".join(card_html(c) for c in cards) + "\n  </ul>")
    return layout(cfg["file"], f'British {cfg["title"].lower()} | BuyBritish', cfg["intro"], "\n".join(body), "shop.html"), total


def home_page(pages, counts, checked, offers=""):
    popular, used = [], set()
    for page, section, n in POPULAR:
        for c in spread(pages[page][section], n):
            popular.append(c)
            used.add(id(c))
    gold = [c for cards in pages["health-beauty"].values() for c in spread(cards, 3)
            if c["b"]["tier"] == "gold" and id(c) not in used][:GOLD_PICKS]
    total = sum(counts.values())
    body = f'''  <section class="hero">
    <div class="hero-text">
      <p class="kicker">Supporting British brands</p>
      <h1>Find products that back British business.</h1>
      <p>Discover British brands and UK-made products. Every product carries a medal rating showing how British it is.</p>
      {search_form("", "search-hero")}
      <div class="hero-actions">
        <a class="btn btn-ghost" href="shop.html">Browse by category</a>
        <a class="btn btn-ghost" href="for-brands.html#medals">What do medal ratings mean?</a>
      </div>
    </div>
    {podium()}
  </section>

  <section>
    <div class="rail-head"><div><p class="kicker">{total} products in stock</p><h2>Browse by category</h2></div></div>
    {category_tiles(pages, counts)}
  </section>

{offers}

{rail("Popular British finds", "Featured", popular, "shop.html", "See all")}

{rail("Gold standard picks", "Made in Britain", gold, "health-beauty.html", "See all")}
  <p class="note centre">Prices checked {checked:%-d %B %Y}, delivery not included.</p>

  <section class="mission">
    <div><h3><a href="brands.html">Discover brands ›</a></h3><p>Explore British businesses and the products they offer. <a class="text-link" href="brands.html">See all brands</a></p></div>
    <div><h3>See how British it is</h3><p>Every product carries a medal rating showing where its brand is based and where it is made.</p></div>
    <div><h3>Shop with intent</h3><p>Make intentional choices about the businesses and products you support.</p></div>
  </section>

  <section class="app-band">
    <div>
      <p class="kicker">Coming soon</p>
      <h2>The BuyBritish app</h2>
      <p>We are building the BuyBritish mobile app, so you can find British products and check their medal ratings wherever you shop.</p>
    </div>
    <div class="app-shots" tabindex="0" aria-label="Screens from the BuyBritish app">
      <figure><img src="app-home.jpg" alt="App home screen with a search bar, categories and popular British finds" width="480" height="809" loading="lazy"><figcaption>Find British products</figcaption></figure>
      <figure><img src="app-search.jpg" alt="Search results for soap, each showing its medal rating" width="480" height="809" loading="lazy"><figcaption>A medal rating on every result</figcaption></figure>
      <figure><img src="app-coat.jpg" alt="Search results for coats from British brands" width="480" height="809" loading="lazy"><figcaption>Search across British brands</figcaption></figure>
      <figure><img src="app-medals.jpg" alt="Screen explaining what gold, silver and bronze medal ratings mean" width="480" height="809" loading="lazy"><figcaption>Know what each medal means</figcaption></figure>
    </div>
  </section>'''
    return layout("index.html", "BuyBritish | Find and support British businesses",
                  "Discover British retailers, British brands and UK-made products with BuyBritish.",
                  body, "index.html", header_search=False)


DEAL_PRODUCTS = 4  # best-reduced products shown under each shop (the rest via "See all")
DEAL_STEPS = [(10, "10% or more"), (25, "25% or more"), (50, "50% or more")]


def shop_of(b):
    return b.get("retailer") or b["name"]


def deal_shops(pages, promos):
    """Every shop with a current deal: its reduced products (best saving first) and promotions.
    Shops are ordered by their biggest saving; the page can re-sort."""
    seen, shops = set(), OrderedDict()
    for sections in pages.values():
        for cards in sections.values():
            for c in cards:
                if not c.get("was") or c["slug"] in seen:
                    continue
                seen.add(c["slug"])
                s = shops.setdefault(shop_of(c["b"]), {"name": shop_of(c["b"]), "cards": [], "promos": []})
                s["cards"].append(c)
    for p in promos:
        s = shops.setdefault(p["shop"], {"name": p["shop"], "cards": [], "promos": []})
        s["promos"].append(p)
    for s in shops.values():
        s["cards"].sort(key=lambda c: (-c["save"], c["price"]))
        if s["name"] in MULTI_SHOPS:
            s["follow"] = shop_follow(s["name"], small=True)
        else:
            b = next((c["b"] for c in s["cards"]), None) or BRANDS.get(s["promos"][0]["merchant_key"])
            s["follow"] = brand_follow(b, small=True) if b else ""
        s["tiers"] = [t for t in TIER_NAME if t in {c["b"]["tier"] for c in s["cards"]} | {p["tier"] for p in s["promos"]}]
        s["best"] = max([c["save"] for c in s["cards"]] + [p["pct"] or 0 for p in s["promos"]] + [0])
        s["ends"] = min((p["ends"] for p in s["promos"] if p["ends"]), default=None)
        s["cats"] = sorted({c["page"] for c in s["cards"]})
    return sorted(shops.values(), key=lambda s: (-s["best"], s["name"].lower()))


def deal_summary(s):
    """What's on, in the shop's own terms: its promotion titles, and 'Up to N% off' worked out from
    the was-prices it supplies (the page says the prices are the retailer's)."""
    parts = []
    if s["cards"]:
        top = max(c["save"] for c in s["cards"])
        parts.append(f"Up to {top}% off" if top >= 5 else "Reduced prices")
    parts += [p["title"] for p in s["promos"][:2]]
    return " · ".join(parts)


def ends_html(day, today):
    from deals import ends_label
    return f'<span class="ends" data-ends="{day.isoformat()}">{ends_label(day, today)}</span>' if day else ""


def promo_card(p, today):
    desc = p["description"]
    if desc.lower().startswith(p["title"].lower()):
        desc = desc[len(p["title"]):].lstrip(" .:-–")
    if len(desc) > 180:
        desc = desc[:177].rsplit(" ", 1)[0] + "…"
    mixed = (f'<p class="promo-note">Offer from {esc(p["shop"])}, which also sells brands without a medal rating. '
             f'Look for the medal rating on each product.</p>') if p.get("mixed") else ""
    code = (f'<p class="promo-code">Code for BuyBritish shoppers: <b>{esc(p["exclusive_code"])}</b></p>'
            if p.get("exclusive_code") else "")
    link = (f'<a class="btn btn-navy promo-btn" href="{esc(p["url"])}" rel="sponsored noopener" target="_blank">'
            f'See the offer at {esc(p["shop"])}</a>') if p["url"] else ""
    return f'''<li class="promo" data-m="{p["tier"]}" data-pct="{p["pct"] or 0}" data-ends="{p["ends"].isoformat() if p["ends"] else ""}">
        <p class="promo-title">{esc(p["title"])}</p>
        {f'<p class="promo-desc">{esc(desc)}</p>' if desc else ""}{code}
        <p class="promo-meta">{ends_html(p["ends"], today) or "No end date given"}</p>{mixed}
        {link}
      </li>'''


FIRST_SEEN = Path(__file__).resolve().parent / "first_seen.tsv"


def apply_first_seen(pages, path, today):
    """Give every product the date it first appeared on the site. The database is rebuilt from scratch
    each day, so the dates live in first_seen.tsv (product key, date), which the daily run commits.
    Keys of products that have left are kept, so a product that comes back isn't "new" again."""
    seen = {}
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#") and "\t" in line:
                k, d = line.split("\t", 1)
                seen[k] = d.strip()
    for sections in pages.values():
        for cards in sections.values():
            for c in cards:
                c["first_seen"] = seen.setdefault(c["id"], today.isoformat())
    path.write_text("# product key (see build_site.product_key)\tdate first listed on buybritish.co\n"
                    + "".join(f"{k}\t{d}\n" for k, d in sorted(seen.items())), encoding="utf-8")


def myshop_brands(makers, pages):
    """brands.json: everything My Shop can show for a followed brand or multi-brand shop."""
    out = []
    for name, m in makers.items():
        cards = {c["id"]: c for cs in m["cards"].values() for c in cs}
        out.append({"k": brand_key(name), "n": name, "m": m["b"]["tier"], "c": len(cards),
                    "s": sum(1 for c in cards.values() if c.get("was")), "l": 1 if slug(name) in LOGOS else 0,
                    "u": f"brands/{slug(name)}.html"})
    shops = OrderedDict()
    for sections in pages.values():
        for cards in sections.values():
            for c in cards:
                sh = c["b"].get("retailer")
                if sh in MULTI_SHOPS:
                    shops.setdefault(sh, {})[c["id"]] = c
    for sh, cards in shops.items():
        tiers = [t for t in TIER_NAME if t in {c["b"]["tier"] for c in cards.values()}]
        out.append({"k": shop_key(sh), "n": sh, "m": tiers[0], "ms": tiers, "c": len(cards),
                    "s": sum(1 for c in cards.values() if c.get("was")), "l": 1 if slug(sh) in LOGOS else 0,
                    "u": f"search.html?shop={quote(sh)}", "shop": 1})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def myshop_promotions(promos):
    """promotions.json: the Deals page's promotions, each tagged with the follow keys it belongs to."""
    out = []
    for p in promos:
        b = BRANDS.get(p["merchant_key"], {})
        if p["shop"] in MULTI_SHOPS:
            keys = [shop_key(p["shop"])]
            for fb, m in b.get("makers", {}).items():
                if p["brand"] and p["brand"].lower() in (fb.lower(), m["name"].lower()):
                    keys.append(brand_key(m["name"]))
        else:
            keys = [brand_key(b.get("name") or p["shop"])]
        out.append({"k": keys, "r": p["shop"], "t": p["title"], "d": p["description"][:180], "e": p["ends"].isoformat() if p["ends"] else "",
                    "u": p["url"], "m": p["tier"], "x": 1 if p.get("mixed") else 0})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


def myshop_page():
    body = '''  <p class="crumb"><a href="index.html">Home</a> / My Shop</p>
  <div class="myshop-head">
    <div><h1>My Shop</h1>
      <p class="lede">The products you've saved and the British brands you follow, in one place: what's on sale, what's new, and everything you've saved.</p></div>
    <p class="device-note">Saved on this device only</p>
  </div>
  <p class="note" id="ms-blocked" hidden>Your browser is blocking storage for this site, so anything you save will be forgotten when you leave the page.</p>
  <p class="note" id="ms-loading">Loading your shop…</p>
  <div id="ms-empty" hidden>
    <section class="ms-empty">
      <h2>Build your own British shop</h2>
      <p>Tap the heart on any product to save it, or follow a brand you like. My Shop then shows you when they're on sale, what's new from your brands since your last visit, and everything you've saved. No account needed.</p>
    </section>
    <div class="rail-head"><div><p class="kicker">Get started</p><h2>British brands to follow</h2></div><a class="text-link" href="brands.html">All brands ›</a></div>
    <ul class="ms-merchants" id="ms-suggest"></ul>
  </div>
  <div id="ms-full" hidden>
    <section id="ms-sale" hidden>
      <div class="rail-head"><div><p class="kicker">From your brands and saves</p><h2>On sale now</h2></div><a class="text-link" href="deals.html">All deals ›</a></div>
      <ul class="promos" id="ms-promos"></ul>
      <p class="note" id="ms-promo-note" hidden>We may earn a small commission when you buy through offer links. It never affects a medal rating.</p>
      <ul class="grid" id="ms-sale-grid"></ul>
      <button type="button" class="btn btn-navy ms-more" id="ms-sale-more" hidden>Show more</button>
    </section>
    <section id="ms-new" hidden>
      <div class="rail-head"><div><p class="kicker" id="ms-new-since">Since your last visit</p><h2>New from your brands</h2></div></div>
      <ul class="grid" id="ms-new-grid"></ul>
      <button type="button" class="btn btn-navy ms-more" id="ms-new-more" hidden>Show more</button>
    </section>
    <section id="ms-saved" hidden>
      <div class="rail-head"><div><p class="kicker" id="ms-saved-count"></p><h2>Your saved products</h2></div></div>
      <div class="deal-tools">
        <div class="select-wrap deal-select"><label class="sr-only" for="ms-sort">Sort</label><select id="ms-sort">
          <option value="recent">Recently saved</option><option value="price_asc">Price: low to high</option>
          <option value="price_desc">Price: high to low</option><option value="saving">Biggest saving</option></select></div>
        <div class="select-wrap deal-select"><label class="sr-only" for="ms-shop">Merchant</label><select id="ms-shop"><option value="">All merchants</option></select></div>
      </div>
      <ul class="grid" id="ms-saved-grid"></ul>
      <div id="ms-gone"></div>
    </section>
    <section id="ms-follows" hidden>
      <div class="rail-head"><div><p class="kicker">Following</p><h2>Your merchants</h2></div><a class="text-link" href="brands.html">Find more brands ›</a></div>
      <ul class="ms-merchants" id="ms-merchants"></ul>
    </section>
  </div>'''
    return layout("myshop.html", "My Shop | BuyBritish", "Your saved British products and the brands you follow.", body, "myshop.html")


def deals_page(shops, checked, today):
    n_cards = sum(len(s["cards"]) for s in shops)
    n_promos = sum(len(s["promos"]) for s in shops)
    cats = OrderedDict((k, PAGES[k]["title"]) for k in PAGES if any(k in s["cats"] for s in shops))
    tiers = [t for t in TIER_NAME if any(t in s["tiers"] for s in shops)]
    cat_opts = "".join(f'<option value="{k}">{esc(t)}</option>' for k, t in cats.items())
    tier_btns = "".join(f'<button type="button" class="filter" data-tier="{t}" aria-pressed="false">{medal(t, 20, True)}{TIER_NAME[t]}</button>'
                        for t in tiers)
    step_btns = "".join(f'<button type="button" class="filter" data-min="{n}" aria-pressed="false">{esc(label)}</button>'
                        for n, label in DEAL_STEPS)
    blocks = []
    for s in shops:
        tiers_html = "".join(f'<span class="chip chip-{t}">{medal(t, 20)}{TIER_NAME[t]}</span>' for t in s["tiers"])
        promos = "".join(promo_card(p, today) for p in s["promos"])
        grid = "\n".join(card_html(c) for c in s["cards"])
        n = len(s["cards"])
        more = (f'<a class="text-link deal-all" href="search.html?shop={quote(s["name"])}&amp;sale=1">'
                f'See all {n} sale item{"s" if n != 1 else ""} at {esc(s["name"])} ›</a>') if n > DEAL_PRODUCTS else ""
        counts = " · ".join(x for x in (f'{n} reduced item{"s" if n != 1 else ""}' if n else "",
                                        f'{len(s["promos"])} offer{"s" if len(s["promos"]) != 1 else ""}' if s["promos"] else "") if x)
        blocks.append(f'''  <section class="deal-shop" id="{slug(s["name"])}" data-best="{s["best"]}" data-ends="{s["ends"].isoformat() if s["ends"] else ""}">
    <div class="deal-head">
      <div><h2>{esc(s["name"])}</h2><p class="deal-summary">{esc(deal_summary(s))}</p><p class="deal-count">{counts}</p></div>
      <div class="deal-side"><div class="chip-row">{tiers_html}</div>{s["follow"]}</div>
    </div>
    {f'<ul class="promos">{promos}</ul>' if promos else ""}
    {f'<ul class="grid deal-grid">{grid}</ul>' if grid else ""}
    {more}
  </section>''')
    body = f'''  <p class="crumb"><a href="index.html">Home</a> / Deals</p>
  <h1>Deals on British brands</h1>
  <p class="lede">Current offers and reduced prices from the British brands and retailers we list, each with a medal rating. Updated every morning: offers disappear when they end, and products drop off once they're back to full price.</p>
  <p class="note">We may earn a small commission when you buy through the links on this page. It never affects a medal rating. Was-prices and offers are as given by each retailer; we don't set them. Prices checked {checked:%-d %B %Y}, delivery not included. Check the price at the store before you buy.</p>
  <div class="deal-tools">
    {f'<div class="select-wrap deal-select"><label class="sr-only" for="deal-cat">Category</label><select id="deal-cat"><option value="">All categories</option>{cat_opts}</select></div>' if cats else ""}
    <div class="filters" role="group" aria-label="Medal rating">{tier_btns}</div>
    <div class="filters" role="group" aria-label="Size of discount">{step_btns}</div>
    <div class="select-wrap deal-select"><label class="sr-only" for="deal-sort">Sort</label><select id="deal-sort"><option value="saving">Biggest saving</option><option value="ending">Ending soonest</option></select></div>
  </div>
  <p class="deal-total" id="deal-total" aria-live="polite">{len(shops)} shops · {n_cards + n_promos} deals</p>
  <div id="deal-list">
{chr(10).join(blocks)}
  </div>
  <p class="empty" id="deal-empty" {"hidden" if shops else ""}>No deals match. Try fewer filters.</p>'''
    return layout("deals.html", "Deals on British brands | BuyBritish",
                  "Current offers and sale prices from British brands and retailers, each with a medal rating.",
                  body, "deals.html")


def offers_strip(shops, today):
    """'Current offers' on the home page: one tile per shop, biggest saving first."""
    if not shops:
        return ""
    tiles = []
    for s in shops[:10]:
        chip = "".join(f'<span class="chip chip-{t}">{medal(t, 18)}{TIER_NAME[t]}</span>' for t in s["tiers"][:2])
        n = len(s["cards"]) + len(s["promos"])
        tiles.append(f'''      <li class="card offer-tile"><a href="deals.html#{slug(s["name"])}">
        <span class="chips">{chip}</span>
        <span class="offer-shop">{esc(s["name"])}</span>
        <span class="offer-summary">{esc(deal_summary(s))}</span>
        <span class="offer-meta">{n} deal{"s" if n != 1 else ""}{(" · " + ends_html(s["ends"], today)) if s["ends"] else ""}</span>
        <b>See deals ›</b></a></li>''')
    return f'''  <section class="rail-section">
    <div class="rail-head">
      <div><p class="kicker">Deals</p><h2>Current offers</h2></div>
      <div class="rail-controls">
        <a class="text-link" href="deals.html">All deals ›</a>
        <button type="button" class="rail-btn" data-dir="-1" aria-label="Scroll current offers back">‹</button>
        <button type="button" class="rail-btn" data-dir="1" aria-label="Scroll current offers forward">›</button>
      </div>
    </div>
    <ul class="rail">
{chr(10).join(tiles)}
    </ul>
  </section>'''


def shop_page(pages, counts):
    body = f'''  <p class="kicker">Products</p>
  <h1>British products</h1>
  <p class="lede">Browse products from British brands. Every product carries a medal rating showing how British it is, and a link to buy it from the retailer.</p>
  {category_tiles(pages, counts)}
  <p class="note">We are adding retailers category by category. A product is only listed once we have checked where its brand is based and where it is made. <a href="for-brands.html#medals">How medal ratings work</a></p>'''
    return layout("shop.html", "British products | BuyBritish", "Browse products from British brands, each with a medal rating showing how British it is.", body, "shop.html")


SORTS = [("most_british", "Most British first"), ("price_asc", "Price: low to high"), ("price_desc", "Price: high to low"),
         ("saving", "Biggest saving"), ("name_asc", "Name: A to Z"), ("name_desc", "Name: Z to A")]
TRY = ["leather jacket", "soap", "gloves", "tote bag", "hand cream", "wallet"]


def search_page():
    filters = "".join(
        f'<button type="button" class="filter" data-tier="{t}" data-label="{TIER_NAME[t]} medal rating" aria-pressed="false">{medal(t, 20, True)}{TIER_NAME[t]} <span class="n"></span></button>'
        for t in TIER_NAME)
    groups = f'''<h3 id="f-medal">Medal rating</h3><div class="filters" role="group" aria-labelledby="f-medal">{filters}</div>
      {gender_filters()}
      <h3 id="f-seller">Seller</h3><div class="filters" role="group" aria-labelledby="f-seller"><button type="button" class="filter" data-direct="1" data-label="Direct only" aria-pressed="false">Direct only</button></div>
      <h3 id="f-price">Price</h3><div class="filters" role="group" aria-labelledby="f-price"><button type="button" class="filter" data-sale="1" data-label="On sale" aria-pressed="false">On sale <span class="n"></span></button></div>'''
    options = "".join(f'<option value="{v}">{esc(label)}</option>' for v, label in SORTS)
    tries = "".join(f'<button type="button" class="try">{esc(t)}</button>' for t in TRY)
    body = f'''  <p class="crumb"><a href="index.html">Home</a> / Search</p>
  <h1 class="sr-only">Search</h1>
  {search_form("", "search-page", form_id="search-form")}
  <div class="tries" id="tries"><span>Try:</span> {tries}</div>
  <div class="meta-row">
    <div><p class="kicker" id="kicker">All British finds</p><p class="count" id="count" aria-live="polite">Loading…</p></div>
    <div class="tools">{FILTER_BUTTON}
      <label class="sort"><span class="sr-only">Sort</span><select id="sort" aria-label="Sort results">{options}</select></label></div>
  </div>
  {ACTIVE_ROW}
  {filter_sheet(groups)}
  <ul class="grid" id="results"></ul>
  <div class="empty" id="empty" hidden>
    <p>No products match your search and filters.</p>
    <p>Know a British brand we should list? <a href="contact.html?type=brand#feedback">Suggest it</a>.</p>
    <button type="button" class="btn btn-navy" id="reset">Clear search and filters</button>
  </div>
  <p class="centre"><button type="button" class="btn btn-navy" id="more" hidden>Show more</button></p>
  <noscript><p class="note">Search needs JavaScript. You can <a href="shop.html">browse by category</a> instead.</p></noscript>'''
    return layout("search.html", "Search | BuyBritish", "Search British brands and products on BuyBritish.",
                  body, "", header_search=False)


def clean(text):
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def snapshot(c):
    """What My Shop keeps about a saved product, so it can still show it once it leaves the feed."""
    b = c["b"]
    return {"t": title_case(c["title"]), "b": b["name"], "r": b.get("retailer") or b["name"], "m": b["tier"],
            "p": c["price"], "w": c.get("was") or 0, "v": 1 if c["varies"] else 0, "i": image(c["image_url"]),
            "u": f'p/{c["slug"]}.html', "pg": c["page"], "sc": slug(c["section"])}


def was_line(c, b):
    """'Was £80.00 at Ribble Cycles': the retailer's own earlier price, as they supply it.
    Worded as the retailer's price, never as a saving we claim."""
    if not c.get("was"):
        return ""
    shop = esc(b.get("retailer") or b["name"])
    which = " for the lowest-priced option" if c["varies"] else ""
    return (f'<p class="was-price">Was <s>{price(c["was"])}</s> at {shop}{which}</p>'
            f'<p class="was-note">Earlier price as given by {shop}. Check the current price at the store.</p>')


def product_page(c, related, checked):
    b, cfg, root = c["b"], PAGES[c["page"]], "../"
    tier, name = b["tier"], title_case(c["title"])
    amount = ("From " if c["varies"] else "") + price(c["price"])
    status = "Verified" if b["status"] == "verified" else "Brand claimed"
    desc = clean(c["description"])
    affiliate = c["affiliate_url"].startswith("https://www.awin1.com/")
    if c["delivery"] is None:
        delivery = "Delivery cost not shown by this retailer"
    elif c["delivery"] == 0:
        delivery = "Free delivery"
    else:
        delivery = f"+{price(c['delivery'])} delivery"
    sizes = "<p class=\"note\">Price varies by size or colour. Choose yours at the store.</p>" if c["varies"] else ""
    more = ""
    if related:
        more = f'''
  <section>
    <div class="rail-head"><div><p class="kicker">{esc(cfg["title"])}</p><h2>More {esc((c.get("type") or c["section"]).lower().removeprefix("more "))}</h2></div>
      <a class="text-link" href="{root}{cfg["file"]}#{slug(c["section"]) + ("--" + slug(c["type"]) if c.get("type") else "")}">See all ›</a></div>
    <ul class="grid">
{chr(10).join(card_html(r, root) for r in related)}
    </ul>
  </section>'''
    body = f'''  <p class="crumb"><a href="{root}shop.html">Products</a> / <a href="{root}{cfg["file"]}">{esc(cfg["title"])}</a> / <a href="{root}{cfg["file"]}#{slug(c["section"])}">{esc(c["section"])}</a> / {esc(name)}</p>
  <section class="product">
    <div class="product-image"><img src="{esc(image(c["image_url"], 900))}" alt="{esc(name)}" width="900" height="900"></div>
    <div class="product-info">
      <div class="chip-row">{chips(b, 24, sale=bool(c.get("was")))}</div>
      <p class="brand brand-follow"><a href="{root}brands/{slug(b["name"])}.html">{esc(b["name"])}</a> {brand_follow(b, small=True)}</p>
      <h1>{esc(name)}</h1>
      <p class="origin">{(GENDER_NAME[c["gender"]] + " · ") if c["gender"] else ""}{esc(b["origin"])}</p>
      <p class="product-price">{amount}</p>
      {was_line(c, b)}
      <div class="save-row" data-id="{c["id"]}" data-snap="{esc(json.dumps(snapshot(c), ensure_ascii=False, separators=(",", ":")))}">{fav_button(name, "fav fav-big", "Save")}</div>
      {f'<p class="description">{esc(desc)}</p>' if desc else ""}

      <div class="why">
        <h2>{medal(tier, 28)} Why it's rated {TIER_NAME[tier]}</h2>
        <p><strong>{esc(b["reason"])}.</strong> <span class="status status-{b["status"]}">{status}</span></p>
        <p>{esc(b["summary"])} <a href="{esc(b["source"])}" rel="noopener" target="_blank">Read their statement</a></p>
        <p><a class="text-link" href="{root}brands/{slug(b["name"])}.html">All products from {esc(b["name"])} ›</a></p>
        <p><a class="text-link" href="{root}for-brands.html#medals">What do medal ratings mean? ›</a></p>
        <p class="report-link"><a href="{root}contact.html?type=rating&amp;about={quote(b["name"] + " – " + name)}#feedback">Something wrong with this rating? Tell us</a></p>
      </div>

      <h2>Where to buy</h2>
      <div class="offer">
        <div>
          <p class="offer-merchant">{esc(b.get("retailer") or b["name"])} {shop_follow(b["retailer"], small=True, named=True) if b.get("retailer") in MULTI_SHOPS else ""}</p>
          <p class="offer-direct">{"Direct from the maker" if b["direct"] else "British retailer"}</p>
          <p class="in-stock">In stock</p>
          <p class="delivery">{delivery}</p>
        </div>
        <div class="offer-buy">
          <p class="offer-price">{amount}</p>
          <a class="btn btn-red" href="{esc(c["affiliate_url"])}" rel="{"sponsored nofollow noopener" if affiliate else "noopener"}" target="_blank">Go to store</a>
        </div>
      </div>
      {sizes}
      <p class="note">Price checked {checked:%-d %B %Y}.</p>
    </div>
  </section>{more}
  {'<p class="disclosure-note">We may earn a small commission when you buy through the store link on this page. It never affects a medal rating.</p>' if affiliate else ''}'''
    return layout(f'p/{c["slug"]}.html', f'{name} by {b["name"]} | BuyBritish',
                  (desc or name)[:155], body, "shop.html", root=root)


# BRANDS: brands.html lists every brand with products on the site (A to Z, searchable,
# filterable by medal rating); brands/<slug>.html shows one brand's medal rating, its
# facts and all its products, grouped by shop page. The feeds carry no brand logos, so
# each brand gets a monogram tile coloured by its medal rating.
def monogram(name):
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name) if w.lower() not in ("the", "and", "of", "co", "ltd")]
    letters = "".join(w[0] for w in words[:2]).upper() or name[:1].upper()
    return letters


def collect_brands(pages):
    makers = OrderedDict()
    for key, sections in pages.items():
        for cards in sections.values():
            for c in cards:
                m = makers.setdefault(c["b"]["name"], {"b": c["b"], "cards": OrderedDict(), "shops": []})
                m["cards"].setdefault(key, []).append(c)
                shop = c["b"].get("retailer") or c["b"]["name"]
                if shop not in m["shops"]:
                    m["shops"].append(shop)
    return OrderedDict(sorted(makers.items(), key=lambda kv: kv[0].lower().removeprefix("the ")))


LOGOS = set()  # brand slugs with a logo in logos/ (filled in main from the output folder)


def brand_tile(name, tier, root="", large=False):
    """The brand's logo (collected by fetch_logos.py), or a monogram tile if it has none."""
    s, cls = slug(name), f"mono mono-{tier}" + (" mono-lg" if large else "")
    if s in LOGOS:
        px = 72 if large else 44
        return (f'<span class="{cls} mono-logo"><picture><source type="image/webp" srcset="{root}logos/{s}.webp">'
                f'<img src="{root}logos/{s}.png" alt="{esc(name)} logo" width="{px}" height="{px}" decoding="async"'
                f'{"" if large else " fetchpriority=" + chr(34) + "low" + chr(34)}></picture></span>')
    return f'<span class="{cls}" aria-hidden="true">{esc(monogram(name))}</span>'


def brand_letter(name):
    first = name.lower().removeprefix("the ")[:1].upper()
    return first if first.isalpha() else "#"


def brand_directory(makers):
    tiers = OrderedDict((t, sum(m["b"]["tier"] == t for m in makers.values())) for t in ("gold", "silver", "bronze"))
    letters = OrderedDict()
    for name, m in makers.items():
        letters.setdefault(brand_letter(name), []).append((name, m))
    alphabet = ["#"] + [chr(i) for i in range(65, 91)]
    jump = "".join(f'<a href="#letter-{"0" if l == "#" else l}">{l}</a>' if l in letters
                   else f'<span aria-hidden="true">{l}</span>' for l in alphabet if l in letters or l != "#")
    filters = "".join(f'<button type="button" class="filter" data-tier="{t}" aria-pressed="false">'
                      f'{medal(t, 18)}{TIER_NAME[t]} <span class="n">{n}</span></button>' for t, n in tiers.items() if n)
    groups = []
    for l, rows in letters.items():
        items = []
        for name, m in rows:
            b, n = m["b"], sum(len(v) for v in m["cards"].values())
            items.append(f'''<li class="brand-row" data-name="{esc(name.lower())}" data-tier="{b["tier"]}">
  <a href="brands/{slug(name)}.html">{brand_tile(name, b["tier"])}
  <span class="bl-main"><span class="bl-name">{esc(name)}</span><span class="bl-meta">{esc(b["origin"])} · {n} product{"s" if n != 1 else ""}</span></span>
  <span class="chip chip-{b["tier"]}">{medal(b["tier"], 18)}{TIER_NAME[b["tier"]]}</span></a>
</li>''')
        groups.append(f'<section class="brand-group" data-letter="{l}"><h2 id="letter-{"0" if l == "#" else l}">{l}</h2>'
                      f'<ul class="brand-list">\n{chr(10).join(items)}\n</ul></section>')
    body = f'''  <p class="crumb"><a href="index.html">Home</a> / Brands</p>
  <h1>Brands</h1>
  <p class="lede">{len(makers)} British brands on BuyBritish, each with a medal rating showing how British it is. Search, or pick a letter, then choose a brand to see everything it makes.</p>
  <div class="brand-tools">
    <div class="search brand-search"><input type="search" id="brand-search" placeholder="Search brands" aria-label="Search brands" autocomplete="off"><button type="button" class="search-clear" aria-label="Clear search" hidden>✕</button></div>
    <div class="filters" role="group" aria-label="Medal rating">{filters}</div>
  </div>
  <nav class="az" aria-label="Brands by letter">{jump}</nav>
  <p class="note" id="brand-count" aria-live="polite"></p>
  {"".join(groups)}
  <p class="empty" id="brand-empty" hidden>No brands match. Try a shorter search, or <a href="search.html">search all products</a>. Know a British brand we should list? <a href="contact.html?type=brand#feedback">Suggest it</a>.</p>'''
    return layout("brands.html", "British brands A to Z | BuyBritish",
                  f"{len(makers)} British brands, each with a medal rating. Find a brand and see all its products.",
                  body, "brands.html")


def brand_detail(name, m, checked):
    b, root = m["b"], "../"
    total = sum(len(v) for v in m["cards"].values())
    facts = "".join(f"<div><dt>{esc(k)}</dt><dd>{esc(v)}</dd></div>" for k, v in b.get("facts", []))
    shops = ", ".join(esc(s) for s in m["shops"])
    sold = f"Sold direct by {esc(name)}" if b["direct"] and m["shops"] == [b.get("retailer") or name] else f"Sold by {shops}"
    sections = []
    for key, cards in m["cards"].items():
        cfg = PAGES[key]
        heading = cfg["title"] if len(m["cards"]) > 1 else "All products"
        sections.append(f'''  <section>
    <div class="rail-head"><div><h2>{esc(heading)} <span class="count-n">{len(cards)}</span></h2></div>
      <a class="text-link" href="{root}{cfg["file"]}">Browse {esc(cfg["title"].lower())} ›</a></div>
    <ul class="grid">
{chr(10).join(card_html(c, root) for c in sorted(cards, key=lambda c: (c["section"], c.get("type") or "", c["title"])))}
    </ul>
  </section>''')
    body = f'''  <p class="crumb"><a href="{root}brands.html">Brands</a> / {esc(name)}</p>
  <div class="brand-hero">
    {brand_tile(name, b["tier"], root, large=True)}
    <div><h1>{esc(name)}</h1>
      <p class="lede">{total} product{"s" if total != 1 else ""} in stock · {sold}</p>
      <div class="follow-row">{brand_follow(b, named=any(sh in MULTI_SHOPS for sh in m["shops"]))}{"".join(shop_follow(sh, named=True) for sh in m["shops"] if sh in MULTI_SHOPS)}</div></div>
  </div>
  {brand_panel(b)}
  {f'<dl class="facts">{facts}</dl>' if facts else ""}
  <p class="note">Prices checked {checked:%-d %B %Y}, delivery not included. <a href="{root}for-brands.html#medals">How medal ratings work</a></p>
{chr(10).join(sections)}'''
    return layout(f"brands/{slug(name)}.html", f"{name}: British products and medal rating | BuyBritish",
                  f"{name} has a {TIER_NAME[b['tier']]} medal rating: {b['reason']}. See all {total} products on BuyBritish.",
                  body, "brands.html", root=root)


def search_index(pages):
    out = []
    for key, sections in pages.items():
        for heading, cards in sections.items():
            for c in cards:
                b = c["b"]
                out.append({"s": c["slug"], "t": title_case(c["title"]), "b": b["name"], "r": b.get("retailer") or b["name"], "o": b["origin"],
                            "m": b["tier"], "g": c["gender"], "d": 1 if b["direct"] else 0, "p": c["price"], "v": 1 if c["varies"] else 0,
                            "i": image(c["image_url"]), "w": c.get("was") or 0, "sv": c.get("save") or 0,
                            "id": c["id"], "f": c.get("first_seen", ""), "pg": key, "sc": slug(heading),
                            "k": f'{c["title"]} {b["name"]} {PAGES[key]["title"]} {heading}'.lower()})
    return json.dumps(out, ensure_ascii=False, separators=(",", ":"))


TIERS = [
    ("gold", "Gold · British brand, made in Britain", "A British brand that makes the product in Britain."),
    ("silver", "Silver · British brand, made abroad", "A British brand that makes the product abroad. A British brand that "
               "doesn't say where it makes things is rated Silver until it does."),
    ("bronze", "Bronze · Global brand, made or assembled in Britain", "A brand owned from abroad that makes or assembles "
               "the product in Britain."),
]


def tier_panels():
    return "".join(
        f'<div class="brand-panel">{medal(t, 52)}<div><h3>{esc(label)}</h3><p>{esc(rule)}</p></div></div>'
        for t, label, rule in TIERS)


def brands_page(counts):
    links = [f'<a href="{cfg["file"]}">{esc(cfg["title"])}</a>' for k, cfg in PAGES.items() if counts.get(k)]
    live_pages = ", ".join(links[:-1]) + " and " + links[-1] if len(links) > 1 else "".join(links)
    total = sum(counts.values())
    body = f'''  <p class="kicker">Partners</p>
  <h1>For brands and retailers</h1>
  <p class="lede">BuyBritish helps UK shoppers find products from British brands and see, at a glance, how British each one is. This page explains how your products appear here and what we do and don't do.</p>

  <section class="content-card">
    <h2>How BuyBritish works</h2>
    <p>Shoppers browse or search by category on this site and in our mobile app, which is in development. Each product shows its brand, its price, a medal rating, and a link to buy it from the retailer. We don't sell anything ourselves and never handle orders, payment or delivery: every purchase happens on your site.</p>
    <p>There are currently {total} in-stock products live across {live_pages}. We are adding retailers category by category so that shoppers can find more British products in one place.</p>
  </section>

  <section class="content-card" id="medals">
    <h2>Medal ratings</h2>
    <p>"British" can mean several things: where a company is based, or where a product is designed, assembled or made. The medal rating makes that distinction visible instead of blurring it.</p>
    {tier_panels()}
    <p>Products that don't meet any of these don't get a medal rating.</p>
    <h3 id="rules">How we decide a medal rating</h3>
    <p>Every medal rating answers two questions: is the brand British, and where was the product made?</p>
    <p><strong>Is the brand British?</strong> A brand is British when it is headquartered in Britain and its ultimate owner is British. A brand founded here but now owned from abroad counts as a global brand, and we name its owner on the brand page.</p>
    <p><strong>Where was it made?</strong> We use the test customs authorities use to decide where a product comes from: a product is made where it last underwent substantial processing, meaning the step that turned its materials into a new product or completed an important stage of its manufacture. Its raw materials can come from anywhere.</p>
    <p>Following customs practice, these steps don't make a product British on their own:</p>
    <ul class="plain">
      <li>packing, repacking, bottling or labelling</li>
      <li>sorting, cleaning, sifting or cutting up</li>
      <li>putting products together into sets, gift boxes or hampers</li>
      <li>simple assembly of finished parts</li>
      <li>simple blending or mixing, for example blending imported tea</li>
    </ul>
    <p>Some examples:</p>
    <ul class="plain">
      <li><strong>A Sheffield knife</strong> forged, ground and finished in Sheffield is made in Britain, wherever its steel came from.</li>
      <li><strong>Gin</strong> distilled in Britain is made in Britain, even though juniper is imported.</li>
      <li><strong>Tea</strong> grown and processed abroad, then blended and packed here, is made abroad.</li>
      <li><strong>Ketchup</strong> made here from tomatoes grown here is made in Britain, and we also note the British-grown ingredients.</li>
      <li><strong>A hamper</strong> doesn't get a medal rating of its own: each product inside is judged on its own.</li>
      <li><strong>A kettle</strong> made or put together in Britain by a global brand is Bronze.</li>
      <li><strong>A jumper</strong> designed by a British brand and knitted abroad is Silver.</li>
    </ul>
    <p>Where a brand shows that its main ingredients or materials are British too, we say so on the product. That's a note, not a higher medal rating.</p>
    <h3>How we check</h3>
    <p><span class="status status-claimed">Brand claimed</span> means the medal rating rests on the brand's own published statement about where it is based and where it makes its products. We link to that statement on the page.</p>
    <p><span class="status status-verified">Verified</span> means we have confirmed it independently, for example through a certification scheme, a checked factory address or a Companies House record.</p>
    <p>Every medal rating on the site today is Brand claimed. We show the status next to each brand so shoppers know exactly what a medal rating rests on.</p>
    <p class="pledge">Brands can't pay for a medal rating, for a higher medal rating, or for Verified status. A medal rating depends only on where the brand is based and where the product is made.</p>
  </section>

  <section class="content-card">
    <h2>How partner products appear</h2>
    <ul class="plain">
      <li><strong>Your own data.</strong> Titles, images and prices come straight from your own product listings. We don't rewrite your descriptions or alter your prices.</li>
      <li><strong>In stock only.</strong> Products your feed marks as out of stock aren't shown.</li>
      <li><strong>One listing per product.</strong> Sizes and colours are grouped into a single listing showing the lowest current price.</li>
      <li><strong>Dated prices.</strong> Each category page states when prices were last checked, and says that delivery is extra where your feed doesn't give a delivery cost.</li>
      <li><strong>Straight to your site.</strong> Each product page has a "Go to store" button that takes shoppers straight to the product on your own site.</li>
      <li><strong>Medal ratings by brand, not by retailer.</strong> If you stock several brands, each one is assessed separately. Brands we haven't checked yet aren't listed.</li>
    </ul>
  </section>

  <section class="content-card">
    <h2>Get in touch</h2>
    <p>To have your products listed, to correct a listing, or to send us evidence of where your products are made, email <a class="email-link" href="mailto:hello@buybritish.co">hello@buybritish.co</a>.</p>
    <p>If you think a medal rating is wrong, for your brand or anyone else's, tell us and we will review it.</p>
  </section>
  <p class="disclosure-note">We may earn a small commission when you buy through some of our links. It never affects a medal rating. Brand names and logos belong to their owners.</p>'''
    return layout("for-brands.html", "For brands and retailers | BuyBritish",
                  "How BuyBritish works for brands and retailers: medal ratings and how partner products appear.",
                  body, "")


def about_page():
    body = f'''  <section class="hero">
    <div class="hero-text">
      <p class="kicker">Our mission</p>
      <h1>Discover British brands. Shop with purpose.</h1>
      <p>BuyBritish helps consumers discover British retailers, British brands and UK-made products.</p>
    </div>
    {podium()}
  </section>

  <section class="two-col">
    <div class="content-card">
      <p class="kicker">Why we exist</p>
      <h2>Our mission</h2>
      <p>We believe shoppers should be able to easily source the best of British products, see how British they are and make informed decisions about the businesses they choose to support.</p>
    </div>
    <div class="content-card">
      <p class="kicker">Where we are</p>
      <h2>What we're building</h2>
      <p>We're developing BuyBritish to make it easier to discover products from British businesses, explore available options and see how British each one is.</p>
      <p>The first categories are live on this site, and the mobile app is on its way.</p>
    </div>
  </section>

  <section class="content-card">
    <p class="kicker">Medal ratings</p>
    <h2>What we mean by British</h2>
    <p>British businesses and products can have different connections to the UK. A brand may be British-owned or headquartered here, while a product may be designed, assembled or manufactured in the UK.</p>
    <p>We want to make these distinctions clear, helping shoppers understand what sits behind the products they discover. That is what medal ratings are for.</p>
    {tier_panels()}
    <p class="pledge">Brands can never pay for a medal rating.</p>
    <p><a class="text-link" href="for-brands.html#medals">How we check ›</a></p>
  </section>

  <section class="cta-band">
    <h2>See what's in the shop</h2>
    <a class="btn btn-red" href="shop.html">Start browsing</a>
  </section>
  <p class="disclosure-note">We may earn a small commission when you buy through some of our links. It never affects a medal rating. Brand names and logos belong to their owners.</p>'''
    return layout("about.html", "About us | BuyBritish",
                  "BuyBritish helps consumers discover British retailers, British brands and UK-made products.",
                  body, "about.html")


# BuyBritish social accounts (checked 15 Dec 2026). Shown on the Contact page and in every footer.
SOCIALS = [("Instagram", "@buybritishco", "https://www.instagram.com/buybritishco/"),
           ("TikTok", "@buybritishco", "https://www.tiktok.com/@buybritishco"),
           ("YouTube", "@BuyBritishCo", "https://www.youtube.com/@BuyBritishCo"),
           ("X", "@BuyBritishCo", "https://x.com/BuyBritishCo")]


def social_list():
    return "\n".join(f'      <li><a href="{u}" rel="me noopener" target="_blank"><strong>{n}</strong><span>{h}</span></a></li>'
                     for n, h, u in SOCIALS)


SOCIAL_ICONS = {  # official marks, from the Simple Icons set (simpleicons.org)
    "Instagram": '<path fill="currentColor" d="M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077"/>',
    "TikTok": '<path fill="currentColor" d="M12.525.02c1.31-.02 2.61-.01 3.91-.02.08 1.53.63 3.09 1.75 4.17 1.12 1.11 2.7 1.62 4.24 1.79v4.03c-1.44-.05-2.89-.35-4.2-.97-.57-.26-1.1-.59-1.62-.93-.01 2.92.01 5.84-.02 8.75-.08 1.4-.54 2.79-1.35 3.94-1.31 1.92-3.58 3.17-5.91 3.21-1.43.08-2.86-.31-4.08-1.03-2.02-1.19-3.44-3.37-3.65-5.71-.02-.5-.03-1-.01-1.49.18-1.9 1.12-3.72 2.58-4.96 1.66-1.44 3.98-2.13 6.15-1.72.02 1.48-.04 2.96-.04 4.44-.99-.32-2.15-.23-3.02.37-.63.41-1.11 1.04-1.36 1.75-.21.51-.15 1.07-.14 1.61.24 1.64 1.82 3.02 3.5 2.87 1.12-.01 2.19-.66 2.77-1.61.19-.33.4-.67.41-1.06.1-1.79.06-3.57.07-5.36.01-4.03-.01-8.05.02-12.07z"/>',
    "YouTube": '<path fill="currentColor" d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/>',
    "X": '<path fill="currentColor" d="M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z"/>',
}


def social_footer():
    return "".join(f'<a href="{u}" rel="me noopener" target="_blank" aria-label="BuyBritish on {n}" title="{n}">'
                   f'<svg width="19" height="19" viewBox="0 0 24 24" aria-hidden="true">{SOCIAL_ICONS[n]}</svg></a>' for n, _, u in SOCIALS)


def contact_page():
    body = '''  <p class="kicker">Get in touch</p>
  <h1>Contact us</h1>
  <p class="lede">Have a question about BuyBritish, interested in working with us, or want to suggest a British brand or product for the platform? We'd love to hear from you.</p>

  <section class="two-col">
    <div class="content-card">
      <p class="kicker">Shoppers</p>
      <h2>General enquiries</h2>
      <p>Questions, or anything you'd rather email about. For feedback and brand suggestions, the <a href="#feedback">feedback form</a> is quickest.</p>
      <p><a class="btn btn-navy" href="mailto:hello@buybritish.co">hello@buybritish.co</a></p>
    </div>
    <div class="content-card">
      <p class="kicker">Partners</p>
      <h2>Brand and retailer enquiries</h2>
      <p>Interested in having your business or products featured on BuyBritish? Get in touch and tell us a little about your business.</p>
      <p><a class="btn btn-navy" href="mailto:hello@buybritish.co?subject=Brand%20enquiry">Email the team</a></p>
      <p><a class="text-link" href="for-brands.html">How BuyBritish works for brands ›</a></p>
    </div>
  </section>

  <section class="content-card feedback-card" id="feedback">
    <p class="kicker">Feedback</p>
    <h2>Tell us what you think</h2>
    <p>Suggest a British brand, tell us if a medal rating looks wrong, or let us know how the site could be better. We read everything.</p>
    <form id="feedback-form" novalidate>
      <label for="fb-kind">What's it about?</label>
      <div class="select-wrap"><select id="fb-kind" name="kind">
        <option value="brand">Suggest a British brand or product</option>
        <option value="rating">A medal rating looks wrong</option>
        <option value="site">The website</option>
        <option value="other">Something else</option>
      </select></div>
      <p class="fb-about" id="fb-about-row" hidden>About: <strong id="fb-about"></strong></p>
      <label for="fb-message">Your message</label>
      <textarea id="fb-message" name="message" rows="5" maxlength="2000" required></textarea>
      <label for="fb-email">Your email <span class="opt">(optional, only if you'd like a reply)</span></label>
      <input type="email" id="fb-email" name="email" maxlength="200" autocomplete="email">
      <div class="hp" aria-hidden="true"><label for="fb-website">Leave this empty</label><input type="text" id="fb-website" name="website" tabindex="-1" autocomplete="off"></div>
      <button type="submit" class="btn btn-navy" id="fb-send">Send feedback</button>
      <p class="fb-status" id="fb-status" role="status" aria-live="polite"></p>
    </form>
    <p class="note">We only use your email to reply to you. Feedback is stored securely on servers in London.</p>
  </section>

  <section class="content-card socials-card">
    <p class="kicker">Follow us</p>
    <h2>BuyBritish on social media</h2>
    <p>Short videos about finding British-made products, new brands on the site, and why buying British matters.</p>
    <ul class="socials">
''' + social_list() + '''
    </ul>
  </section>'''
    return layout("contact.html", "Contact us | BuyBritish", "Get in touch with BuyBritish.", body, "contact.html")


# Design tokens follow the app (BuyBritish-Design-Handover.md section 4).
CSS = """:root{--navy:#0E2F5A;--ink:#0B2545;--red:#D42A2A;--red-text:#C4262A;--cream:#F6F2EA;--white:#FFFFFF;--muted:#5A6B82;--body:#4E5F78;--border:#C9D2DE;--tile:#EEF1F5;--gold-bg:#FFEDB8;--silver-bg:#E6EBF1;--bronze-bg:#F6DCC6;--serif:'Source Serif 4',Georgia,serif;--sans:'DM Sans',Arial,sans-serif;--shadow:0 2px 10px rgba(11,37,69,.08);--radius:21px}
*{box-sizing:border-box}
body{margin:0;font-family:var(--sans);font-size:16px;background:var(--cream);color:var(--body);line-height:1.6;min-height:100vh;display:flex;flex-direction:column}
main{flex:1;width:100%}
h1,h2,h3{font-family:var(--serif);font-weight:700;line-height:1.15;color:var(--ink);margin:0}
h1{font-size:clamp(2rem,4.2vw,2.9rem);margin-bottom:14px;text-wrap:balance}
h2{font-size:1.55rem;scroll-margin-top:16px}
h3{font-size:1.1rem}
a{color:inherit}
p{margin:0 0 12px}
.kicker{font-size:.8rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--red-text);margin:0 0 6px}
.header{background:var(--navy)}
.nav{max-width:1140px;margin:auto;padding:14px 20px;display:flex;align-items:center;justify-content:space-between;gap:24px}
.site-logo{display:block;width:180px;max-width:100%;height:auto}
.nav-links{display:flex;gap:6px;flex-wrap:wrap}
.nav-links a{color:#fff;text-decoration:none;font-weight:500;padding:8px 16px;border-radius:999px}
.nav-links a:hover{background:rgba(255,255,255,.12)}
.nav-links a[aria-current="page"]{background:#fff;color:var(--navy);font-weight:700}
.container{max-width:1140px;margin:auto;padding:32px 20px 56px}
.container>section{margin-top:44px}
.container>section:first-child{margin-top:0}
.crumb{margin:0 0 8px;font-size:.9rem;color:var(--muted)}
.lede{font-size:1.1rem;max-width:720px;margin:0 0 24px}
.note{font-size:.88rem;color:var(--muted);margin:16px 0}
.centre{text-align:center}
.btn{display:inline-flex;align-items:center;justify-content:center;min-height:48px;padding:0 26px;border-radius:999px;font-weight:700;text-decoration:none;transition:transform .15s}
.btn:hover{transform:translateY(-2px)}
.btn-red{background:var(--red);color:#fff}
.btn-navy{background:var(--navy);color:#fff}
.btn-ghost{background:rgba(255,255,255,.12);border:1px solid rgba(255,255,255,.35);color:#fff;font-weight:500}
.text-link{font-weight:700;color:var(--red-text);text-decoration:none;white-space:nowrap}
.text-link:hover{text-decoration:underline}
.hero{background:var(--navy);border-radius:var(--radius);padding:48px;display:flex;align-items:center;justify-content:space-between;gap:32px;color:rgba(255,255,255,.88);overflow:hidden}
.hero h1{color:#fff;max-width:14em}
.hero .kicker{color:#FFB3B3}
.hero-text p{max-width:34em;font-size:1.08rem}
.hero-actions{display:flex;flex-wrap:wrap;gap:12px;margin-top:24px}
.podium{display:flex;align-items:flex-end;gap:14px;flex:none;padding:0 12px}
.podium span{display:flex;background:rgba(255,255,255,.1);border-radius:18px 18px 0 0;padding:16px 14px 20px}
.podium .first{padding-bottom:52px}
.rail-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin-bottom:16px}
.rail-controls{display:flex;align-items:center;gap:8px}
.rail-controls .text-link{margin-right:8px}
.rail-btn{width:44px;height:44px;border-radius:50%;border:1px solid var(--border);background:var(--white);color:var(--ink);font-size:1.4rem;line-height:1;cursor:pointer;font-family:var(--sans)}
.rail-btn:hover{border-color:var(--ink)}
.rail{list-style:none;margin:0 -20px;padding:4px 20px 18px;display:flex;gap:16px;overflow-x:auto;scroll-snap-type:x mandatory;scroll-padding:0 20px;scrollbar-width:none}
.rail::-webkit-scrollbar{display:none}
.rail .card{flex:0 0 250px;scroll-snap-align:start}
.grid{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:18px}
.grid > li{min-width:0}
.card a,.tile a{display:flex;flex-direction:column;height:100%;background:var(--white);border-radius:var(--radius);overflow:hidden;text-decoration:none;box-shadow:var(--shadow);transition:transform .15s,box-shadow .15s}
.card a:hover,.tile a:hover{transform:translateY(-3px);box-shadow:0 8px 22px rgba(11,37,69,.14)}
a:focus-visible,button:focus-visible{outline:3px solid #6FB7FF;outline-offset:2px}
.thumb{position:relative;aspect-ratio:1/1;background:var(--tile)}
.thumb img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;object-position:center;color:transparent}
.thumb.noimg img,.product-image.noimg img{display:none}
.thumb.noimg::after,.product-image.noimg::after{content:"Photo coming soon";position:absolute;inset:0;display:flex;align-items:center;justify-content:center;font-size:.85rem;font-weight:500;color:var(--muted)}
.product-image{position:relative}
.product-image img{color:transparent}
.chips{position:absolute;top:10px;left:10px;display:flex;flex-direction:column;align-items:flex-start;gap:6px}
.chip-row{display:flex;gap:8px;margin-bottom:12px}
.chip-direct{background:var(--red);color:#fff !important;padding:3px 11px !important}
.chip{display:inline-flex;align-items:center;gap:5px;border:1.5px solid var(--ink);border-radius:999px;padding:2px 11px 2px 5px;font-size:.78rem;font-weight:700;color:var(--ink);box-shadow:2px 2px 0 var(--ink)}
.chip-gold{background:var(--gold-bg)}.chip-silver{background:var(--silver-bg)}.chip-bronze{background:var(--bronze-bg)}
.card-body{display:flex;flex-direction:column;flex:1;padding:12px 14px 14px}
.brand{font-size:.78rem;font-weight:500;color:var(--muted)}
.name{font-family:var(--serif);font-weight:700;font-size:1.06rem;color:var(--ink);line-height:1.25;margin-top:2px}
.price{font-family:var(--serif);font-weight:700;font-size:1.15rem;color:var(--navy);margin-top:4px}
.origin{font-size:.82rem;color:var(--body);margin-top:2px;flex:1}
.strip{display:flex;justify-content:space-between;gap:8px;background:var(--cream);border-radius:10px;padding:6px 10px;margin-top:10px;font-size:.78rem}
.strip b{color:var(--red-text);white-space:nowrap}
.tiles{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:18px}
.tile .thumb{aspect-ratio:4/3}
.tile-body{padding:14px 18px 18px;display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}
.tile .name{font-size:1.3rem;margin:0}
.tile .count{color:var(--red-text);font-weight:700;font-size:.88rem;white-space:nowrap}
.mission{display:grid;grid-template-columns:repeat(3,1fr);gap:28px;background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:32px 40px}
.mission h3{margin-bottom:4px}
.mission h3 a{color:inherit;text-decoration:none}
.mission h3 a:hover{text-decoration:underline}
.mission p{margin:0;font-size:.92rem}
.app-band{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:32px 40px 36px;overflow:hidden}
.app-band p{max-width:34em}
.app-shots{display:grid;grid-template-columns:repeat(4,1fr);gap:20px;margin-top:24px}
.app-shots figure{margin:0;min-width:0}
.app-shots img{display:block;width:100%;height:auto;aspect-ratio:480/809;border-radius:20px;border:1px solid var(--border);box-shadow:0 6px 20px rgba(11,37,69,.14);background:#F5F0E8}
.app-shots figcaption{margin-top:10px;font-size:.88rem;font-weight:600;color:var(--ink);text-align:center}
.two-col{display:grid;grid-template-columns:1fr 1fr;gap:18px}
.two-col .content-card{margin:0}
.content-card{background:var(--white);border-radius:var(--radius);padding:28px;margin:18px 0;box-shadow:var(--shadow)}
.content-card h2{margin-bottom:12px}
.content-card h3{margin:22px 0 8px}
.content-card>p:last-child{margin-bottom:0}
.content-card.quiet{background:none;box-shadow:none;border:1px solid var(--border);font-size:.9rem}
.content-card.quiet h2{font-size:1.1rem}
.brand-panel{display:flex;gap:16px;align-items:flex-start;background:var(--white);border-radius:16px;padding:16px 20px;margin:12px 0;box-shadow:var(--shadow)}
.brand-panel h3{margin:0 0 4px}
.brand-panel p{margin:0;font-size:.95rem}
.content-card .brand-panel{background:var(--cream);box-shadow:none}
.medal{flex:none;display:block}
.status{display:inline-block;font-family:var(--sans);font-size:.72rem;font-weight:700;padding:2px 9px;border-radius:999px;vertical-align:middle;white-space:nowrap}
.status-claimed{background:#FFF4DC;border:1px solid #D9A441;color:#7A4B00}
.status-verified{background:#E3F3E8;border:1px solid #4C9A66;color:#1F5A35}
.jump{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0 0}
.jump a{background:var(--white);border:1px solid var(--border);border-radius:999px;padding:7px 15px;text-decoration:none;font-size:.86rem;font-weight:500;color:var(--ink)}
.jump a:hover{border-color:var(--ink)}
.jump-chip{display:inline-flex;align-items:center;gap:6px;min-height:40px;background:var(--white);border:1.5px solid var(--border);border-radius:999px;padding:6px 14px;font-family:var(--sans);font-size:.86rem;font-weight:700;color:var(--ink);cursor:pointer;transition:box-shadow .12s,border-color .12s}
.jump-chip span{font-weight:400;color:var(--muted)}
.jump-chip:hover{border-color:var(--ink)}
.jump-chip[aria-pressed="true"]{background:var(--navy);border-color:var(--ink);color:#fff;box-shadow:2px 2px 0 var(--ink)}
.jump-chip[aria-pressed="true"] span{color:rgba(255,255,255,.75)}
.jump-chip[aria-pressed="true"]::after{content:"✕";font-size:.7rem;margin-left:2px;opacity:.8}
.jump-chip[hidden]{display:none}
.type-row{margin:10px 0 0;padding:10px;background:var(--tile);border-radius:16px}
.type-row[hidden]{display:none}
.type-chip{min-height:34px;font-size:.8rem;font-weight:600;padding:4px 12px}
.select-wrap select:disabled{opacity:.5;cursor:not-allowed}
.select-wrap{position:relative}
.select-wrap::after{content:"";position:absolute;right:18px;top:50%;width:8px;height:8px;margin-top:-6px;border-right:2px solid var(--ink);border-bottom:2px solid var(--ink);transform:rotate(45deg);pointer-events:none}
.select-wrap select{width:100%;min-height:44px;-webkit-appearance:none;appearance:none;font-family:var(--sans);font-size:.92rem;font-weight:700;color:var(--ink);background:var(--white);border:1.5px solid var(--border);border-radius:999px;padding:8px 44px 8px 16px;cursor:pointer}
.select-wrap select:hover{border-color:var(--ink)}
.select-wrap select.on{border-color:var(--ink);box-shadow:2px 2px 0 var(--ink)}
.jump span{color:var(--muted)}
.jump+h2,.grid+h2,dialog+h2{margin:40px 0 16px}
.plain{padding-left:20px;margin:0}
.plain li{margin-bottom:10px}
.pledge{border-left:4px solid var(--red);padding:10px 16px;background:var(--cream);font-weight:700;color:var(--ink);border-radius:0 10px 10px 0}
.email-link{font-weight:700;color:var(--navy)}
.cta-band{text-align:center;background:var(--navy);border-radius:var(--radius);padding:40px 24px}
.cta-band h2{color:#fff;margin-bottom:18px}
.search{display:flex;align-items:center;background:var(--white);border:1px solid var(--border);border-radius:999px;padding:0 5px 0 16px;height:46px;box-shadow:var(--shadow)}
.search input{flex:1;min-width:0;border:0;outline:0;background:none;font:inherit;font-size:.95rem;color:var(--ink);-webkit-appearance:none;appearance:none}
.search input::-webkit-search-cancel-button{display:none}
.search input::placeholder{color:var(--muted)}
.search:focus-within{outline:3px solid #6FB7FF;outline-offset:2px}
.search-clear{width:32px;height:32px;border:0;border-radius:50%;background:var(--tile);color:var(--ink);cursor:pointer;margin-right:6px;font-size:.8rem;flex:none}
.search-go{height:36px;padding:0 18px;border:0;border-radius:999px;background:var(--red);color:#fff;font:inherit;font-weight:700;font-size:.85rem;cursor:pointer;flex:none}
.search-header{flex:1;max-width:400px;height:42px;border:0}
.search-header .search-go{height:32px}
.search-hero{max-width:520px;height:54px;margin-top:20px}
.search-hero .search-go{height:42px;padding:0 22px}
.search-page{height:54px;max-width:720px}
.search-page .search-go{height:42px;padding:0 22px}
.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.tries{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:14px;font-size:.9rem}
.tries[hidden],.empty[hidden]{display:none}
.try{background:var(--white);border:1px solid var(--border);border-radius:999px;padding:6px 14px;font:inherit;font-size:.86rem;color:var(--ink);cursor:pointer}
.try:hover{border-color:var(--ink)}
.meta-row{display:flex;justify-content:space-between;align-items:flex-end;gap:16px;margin:28px 0 14px}
.count{font-family:var(--serif);font-weight:700;font-size:1.55rem;color:var(--ink);margin:0}
.sort{font-size:.9rem;font-weight:500;color:var(--ink);display:flex;align-items:center;gap:8px}
.sort select{font:inherit;color:var(--ink);background:var(--white);border:1px solid var(--border);border-radius:999px;padding:9px 14px;cursor:pointer}
.filters{display:flex;flex-wrap:wrap;gap:10px;margin-bottom:22px}
.filter{display:inline-flex;align-items:center;gap:6px;background:var(--white);border:1.5px solid var(--border);border-radius:999px;padding:6px 14px 6px 10px;font:inherit;font-size:.86rem;font-weight:700;color:var(--ink);cursor:pointer;min-height:40px}
.filter .medal{opacity:.4}
.filter .n{font-weight:400;color:var(--muted)}
.filter[data-direct]{padding-left:14px}
.filter[aria-pressed="true"]{border-color:var(--ink);box-shadow:2px 2px 0 var(--ink)}
.filter[aria-pressed="true"] .medal{opacity:1}
.filter[data-tier="gold"][aria-pressed="true"]{background:var(--gold-bg)}
.filter[data-tier="silver"][aria-pressed="true"]{background:var(--silver-bg)}
.filter[data-tier="bronze"][aria-pressed="true"]{background:var(--bronze-bg)}
.filter[data-direct][aria-pressed="true"]{background:var(--red);color:#fff}
.filter[data-gender]{padding-left:14px}
.filter[data-gender][aria-pressed="true"]{background:var(--navy);color:#fff}
.filter[data-gender][aria-pressed="true"] .n{color:rgba(255,255,255,.75)}
.tools{display:flex;align-items:center;gap:10px}
.jump+.tools{margin-top:16px}
.tool{display:inline-flex;align-items:center;gap:8px;min-height:42px;padding:0 18px;border:1px solid var(--border);border-radius:999px;background:var(--white);font:inherit;font-size:.9rem;font-weight:700;color:var(--ink);cursor:pointer}
.tool:hover{border-color:var(--ink)}
.tool.on{background:var(--navy);border-color:var(--navy);color:#fff}
.badge{min-width:20px;height:20px;border-radius:10px;padding:0 5px;background:var(--red);color:#fff;font-size:.72rem;line-height:20px;text-align:center}
.badge[hidden],.active-filters[hidden]{display:none}
.active-filters{display:flex;gap:8px;margin:12px 0 0;overflow-x:auto;scrollbar-width:none;padding-bottom:2px}
.active-filters::-webkit-scrollbar{display:none}
.active-chip{flex:none;border:0;border-radius:999px;background:var(--silver-bg);color:var(--ink);font:inherit;font-size:.82rem;font-weight:500;padding:6px 12px;cursor:pointer;white-space:nowrap}
.active-chip:hover{background:var(--border)}
.active-filters+.grid,.meta-row+.active-filters+dialog+.grid{margin-top:18px}
.sheet{border:0;padding:0;background:var(--white);color:var(--body);width:400px;max-width:100%;height:100%;max-height:none;margin:0 0 0 auto;border-radius:var(--radius) 0 0 var(--radius);box-shadow:0 10px 40px rgba(11,37,69,.3)}
.sheet[open]{display:flex;flex-direction:column}
.sheet::backdrop{background:rgba(11,37,69,.45)}
.sheet-head{display:flex;align-items:center;justify-content:space-between;padding:20px 24px 8px}
.sheet-head h2{margin:0;font-size:1.4rem}
.sheet-close{width:40px;height:40px;border:0;border-radius:50%;background:var(--tile);color:var(--ink);font-size:.9rem;cursor:pointer}
.sheet-body{flex:1;overflow-y:auto;padding:0 24px 16px}
.sheet-body h3{font-family:var(--sans);font-size:.78rem;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);margin:22px 0 10px}
.sheet-body .filters{margin:0}
.sheet-foot{display:flex;gap:10px;padding:16px 24px 20px;border-top:1px solid var(--border)}
.sheet-foot .btn{border:0;font:inherit;font-weight:700;cursor:pointer}
.sheet-foot #sheet-done{flex:1}
.btn-outline{background:var(--white);color:var(--ink);box-shadow:inset 0 0 0 1px var(--border)}
.btn-outline:disabled{opacity:.45;cursor:default;transform:none}
.jump a[hidden],.grid[hidden],.grid li[hidden]{display:none}
.filters+h2{margin:40px 0 16px}
.empty{text-align:center;padding:48px 16px}
#more{border:0;cursor:pointer;font:inherit;font-weight:700;margin-top:28px}
#more[hidden]{display:none}
#reset{border:0;cursor:pointer;font:inherit;font-weight:700}
.product{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:40px;align-items:start}
.product-image{background:var(--tile);border-radius:var(--radius);aspect-ratio:1/1;overflow:hidden;position:sticky;top:20px}
.product-image img{width:100%;height:100%;object-fit:contain;mix-blend-mode:multiply;display:block}
.product-info h1{font-size:clamp(1.7rem,3.2vw,2.3rem);margin-bottom:6px}
.product-info h2{font-size:1.25rem;margin:28px 0 12px}
.product-info .brand{font-size:.95rem;font-weight:700;color:var(--red-text);margin:0 0 2px}
.product-info .origin{margin:0}
.product-price{font-family:var(--serif);font-weight:700;font-size:1.7rem;color:var(--navy);margin:10px 0 14px}
.why{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:20px 22px;margin-top:22px}
.why h2{display:flex;align-items:center;gap:10px;margin:0 0 10px}
.why p:last-child{margin:0}
.offer{display:flex;justify-content:space-between;align-items:center;gap:16px;background:var(--white);border:2px solid var(--ink);border-radius:var(--radius);padding:18px 22px}
.offer p{margin:0;font-size:.88rem}
.offer-merchant{font-weight:700;color:var(--ink);font-size:1rem !important}
.offer-direct{color:var(--red-text);font-weight:700}
.in-stock{color:#1F6B3A;font-weight:500}
.offer-buy{text-align:right;flex:none}
.offer-price{font-family:var(--serif);font-weight:700;font-size:1.3rem !important;color:var(--navy);margin-bottom:8px !important}
.footer{background:var(--navy);color:rgba(255,255,255,.8);margin-top:24px}
.footer-inner{max-width:1140px;margin:auto;padding:32px 20px;text-align:center}
.footer-links{display:flex;flex-wrap:wrap;justify-content:center;gap:8px 26px;margin-bottom:18px}
.footer-links a{color:#fff;text-decoration:none;font-weight:500}
.footer-links a:hover{text-decoration:underline}
.disclosure{max-width:620px;margin:0 auto 10px;font-size:.8rem}
.copy{font-size:.8rem;margin:0}
@media (max-width:760px){
.nav{flex-direction:column;gap:10px;padding:14px 12px}
.search-header{width:100%;max-width:none;flex:none}
.product{grid-template-columns:1fr;gap:20px}
.product-image{position:static}
.offer{flex-direction:column;align-items:stretch}
.offer-buy{text-align:left}
.offer-buy .btn{width:100%}
.meta-row{margin-top:20px}
.sheet{width:100%;height:fit-content;max-height:85vh;margin:auto 0 0;border-radius:var(--radius) var(--radius) 0 0}
.meta-row{flex-wrap:wrap;gap:12px}
.meta-row>div:first-child{flex:1 1 100%;display:flex;align-items:baseline;justify-content:space-between;gap:12px}
.meta-row .kicker{margin:0}
.count{font-size:1.1rem}
.tools{width:100%;justify-content:space-between}
.sort select{padding:9px 10px;max-width:150px}
.jump{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;margin-right:-16px;padding-right:16px}
.jump::-webkit-scrollbar{display:none}
.jump a,.jump-chip{flex:none}
.jump{padding-bottom:3px}
.nav-links a{padding:7px 12px;font-size:.95rem}
.container{padding:20px 16px 40px}
.container>section{margin-top:36px}
.hero{flex-direction:column-reverse;align-items:flex-start;padding:28px 22px;gap:20px}
.podium{padding:0;gap:10px}
.podium span{padding:10px 10px 12px}
.podium .first{padding-bottom:30px}
.podium svg{width:44px;height:51px}
.podium .first svg{width:60px;height:69px}
.rail{margin:0 -16px;padding:4px 16px 16px;scroll-padding:0 16px}
.rail .card{flex-basis:220px}
.rail-btn{display:none}
.grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.card-body{padding:10px 10px 12px}
.name{font-size:.98rem}
.chips{top:8px;left:8px}
.tiles{grid-template-columns:1fr}
.tile .thumb{aspect-ratio:16/9}
.mission{grid-template-columns:1fr;gap:16px;padding:24px 22px}
.app-band{padding:24px 22px 26px}
.app-shots{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;gap:14px;margin:20px -22px 0;padding:0 22px 6px;scrollbar-width:thin}
.app-shots figure{flex:0 0 62%;scroll-snap-align:center}
.two-col{grid-template-columns:1fr}
.content-card{padding:22px}
.brand-panel{padding:14px}
}
@media (prefers-reduced-motion:reduce){.card a,.tile a,.btn{transition:none}}

.product-info .brand a{color:inherit;text-decoration:underline;text-decoration-color:var(--border);text-underline-offset:3px}
.brand-tools{display:flex;flex-wrap:wrap;gap:14px 20px;align-items:center;margin:8px 0 4px}
.brand-search{flex:1 1 320px;max-width:520px;margin:0}
.brand-search input{width:100%}
.brand-tools .filters{margin:0}
.filter .medal{flex:none}
.az{display:flex;flex-wrap:wrap;gap:4px;margin:18px 0 4px}
.az a,.az span{display:inline-flex;align-items:center;justify-content:center;min-width:34px;height:34px;border-radius:10px;font-weight:700;font-size:.9rem}
.az a{background:var(--white);color:var(--navy);text-decoration:none;box-shadow:var(--shadow)}
.az a:hover{background:var(--navy);color:#fff}
.az span{color:var(--border)}
.brand-group h2{margin:26px 0 10px;scroll-margin-top:16px}
.brand-group[hidden],.brand-row[hidden]{display:none}
.brand-list{list-style:none;margin:0;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}
.brand-row a{display:flex;align-items:center;gap:14px;background:var(--white);border-radius:16px;padding:12px 14px;box-shadow:var(--shadow);text-decoration:none;color:var(--ink);min-height:68px}
.brand-row a:hover{box-shadow:0 4px 16px rgba(11,37,69,.16)}
.brand-row .chip{position:static;flex:none;margin-left:auto}
.brand-list li{min-width:0}
.bl-main{display:flex;flex-direction:column;min-width:0;flex:1}
.bl-name{font-weight:700;font-size:1rem;line-height:1.25}
.bl-meta{font-size:.82rem;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mono{flex:none;display:inline-flex;align-items:center;justify-content:center;width:44px;height:44px;border-radius:12px;font-family:var(--serif);font-weight:700;font-size:1.05rem;color:var(--navy);border:1.5px solid rgba(11,37,69,.12)}
.mono-gold{background:var(--gold-bg)}.mono-silver{background:var(--silver-bg)}.mono-bronze{background:var(--bronze-bg)}
.mono-lg{width:72px;height:72px;border-radius:18px;font-size:1.7rem}
.mono-logo{background:#fff;overflow:hidden;border-width:2px}
.mono-logo.mono-gold{border-color:#E8B53A}.mono-logo.mono-silver{border-color:#AEB9C7}.mono-logo.mono-bronze{border-color:#C98A55}
.mono-logo picture{display:block;width:100%;height:100%}
.mono-logo img{display:block;width:100%;height:100%;object-fit:contain}
.brand-hero{display:flex;align-items:center;gap:18px;margin:4px 0 8px}
.brand-hero h1{margin:0}
.brand-hero .lede{margin:4px 0 0}
.facts{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.facts div{background:var(--white);border-radius:14px;padding:10px 14px;box-shadow:var(--shadow)}
.facts dt{font-size:.75rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
.facts dd{margin:2px 0 0;font-weight:600}
.count-n{font-family:var(--sans);font-size:.9rem;font-weight:600;color:var(--muted)}
.empty{padding:24px;text-align:center;color:var(--muted)}
@media (max-width:760px){
.nav-links{justify-content:center;gap:2px}
.nav-links{flex-wrap:nowrap}
.nav-links a{padding:7px 9px;font-size:.95rem;white-space:nowrap}
}
@media (max-width:374px){
.nav-links a{padding:6px 6px;font-size:.86rem}
.brand-list{grid-template-columns:1fr}
.az a,.az span{min-width:30px;height:32px}
}

.socials-card{margin-top:24px}
.socials{list-style:none;margin:16px 0 0;padding:0;display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}
.socials a{display:flex;flex-direction:column;gap:2px;padding:14px 16px;border-radius:14px;background:var(--tile);color:var(--navy);text-decoration:none;border:1px solid var(--border)}
.socials a:hover{background:var(--navy);color:#fff}
.socials a span{font-size:.85rem;opacity:.8}
.footer-social{display:flex;justify-content:center;gap:14px;margin:6px 0 14px}
.footer-social a{display:inline-flex;align-items:center;justify-content:center;width:42px;height:42px;border-radius:50%;color:#fff;border:1.5px solid rgba(255,255,255,.45);transition:background .15s,border-color .15s}
.footer-social a:hover{background:rgba(255,255,255,.12);border-color:#fff}
.disclosure-note{max-width:680px;margin:28px auto 8px;text-align:center;font-size:.82rem;color:var(--muted)}

.feedback-card{margin-top:24px;scroll-margin-top:16px}
#feedback-form{display:flex;flex-direction:column;gap:6px;max-width:640px;margin-top:12px}
#feedback-form label{font-weight:700;color:var(--navy);margin-top:10px}
#feedback-form .opt{font-weight:400;color:var(--muted)}
#feedback-form textarea,#feedback-form input[type=email]{width:100%;font:inherit;padding:12px 14px;border:1.5px solid var(--border);border-radius:14px;background:#fff;color:var(--ink)}
#feedback-form textarea:focus,#feedback-form input:focus{outline:2px solid var(--navy);outline-offset:1px}
#feedback-form .btn{align-self:flex-start;margin-top:16px;border:0;font:inherit;font-weight:700;cursor:pointer}
#feedback-form .btn[disabled]{opacity:.6;cursor:wait}
.fb-about{margin:8px 0 0;font-size:.92rem}
.fb-status{margin:8px 0 0;font-weight:600}
.fb-status.ok{color:#1d7a46}.fb-status.err{color:var(--red,#c8202f)}
.hp{position:absolute;left:-9999px;width:1px;height:1px;overflow:hidden}
.report-link{font-size:.85rem;margin-top:4px}
.report-link a{color:var(--muted)}

.chip-sale{background:var(--gold-bg,#FFF1C9);color:var(--red) !important;border-color:var(--red) !important;padding:3px 11px !important;box-shadow:2px 2px 0 var(--red) !important}
.price s.was{font-family:var(--sans);font-size:.86rem;font-weight:500;color:var(--muted);margin-left:4px;text-decoration-thickness:1.5px}
.promo-note{font-size:.8rem;color:var(--muted)}
.sale-tag{display:inline-block;vertical-align:2px;margin-left:6px;padding:1px 8px;border:1.5px solid var(--red);border-radius:999px;background:#FFF1C9;color:var(--red);font-size:.72rem;font-weight:700;line-height:1.4}
.was-price{margin:-4px 0 0;font-size:1rem;color:var(--ink)}
.was-price s{color:var(--muted);text-decoration-thickness:1.5px}
.was-note{margin:2px 0 10px;font-size:.8rem;color:var(--muted)}

.sr-only{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.deal-tools{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:center;margin:22px 0 6px}
.deal-tools .filters{margin:0}
.deal-select{min-width:200px}
.deal-total{font-weight:700;color:var(--ink);margin:10px 0 18px}
.deal-shop{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:24px 28px 26px;margin:0 0 24px}
.deal-shop[hidden]{display:none}
.deal-head{display:flex;justify-content:space-between;gap:16px;align-items:flex-start;margin-bottom:16px}
.deal-head h2{margin:0 0 4px}
.deal-summary{margin:0;font-weight:700;color:var(--red-text);font-size:1.02rem}
.deal-count{margin:4px 0 0;font-size:.88rem;color:var(--muted)}
.deal-head .chip-row{flex:none;display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end}
.promos{list-style:none;margin:0 0 18px;padding:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px}
.promo{border:1.5px solid var(--ink);border-radius:16px;padding:16px 18px;background:var(--cream);box-shadow:3px 3px 0 var(--ink);display:flex;flex-direction:column;gap:6px}
.promo[hidden]{display:none}
.promo p{margin:0}
.promo-title{font-family:var(--serif);font-weight:700;font-size:1.12rem;color:var(--ink)}
.promo-desc{font-size:.9rem;color:var(--body)}
.promo-meta{font-size:.85rem;color:var(--muted)}
.promo-code{font-size:.9rem}
.promo-btn{margin-top:6px;min-height:40px;padding:0 18px;font-size:.9rem;align-self:flex-start}
.ends{font-weight:700;color:var(--ink)}
.ends.soon{color:var(--red-text)}
.deal-grid{margin-bottom:6px}
.deal-grid li[hidden]{display:none}
.deal-all{display:inline-block;margin-top:14px;font-weight:700;white-space:normal}
.offer-tile a{display:flex;flex-direction:column;gap:8px;height:100%;padding:18px;text-decoration:none;color:var(--ink)}
.offer-tile .chips{position:static;display:flex;flex-direction:row;gap:6px;flex-wrap:wrap}
.offer-shop{font-family:var(--serif);font-weight:700;font-size:1.15rem}
.offer-summary{font-weight:700;color:var(--red-text)}
.offer-meta{font-size:.86rem;color:var(--muted)}
.offer-tile b{margin-top:auto;color:var(--red-text);font-size:.9rem}
.rail .offer-tile{flex:0 0 240px}
@media (max-width:700px){
.deal-shop{padding:18px 16px 20px;border-radius:16px}
.deal-head{flex-direction:column;gap:8px}
.deal-head .chip-row{justify-content:flex-start}
.deal-select{min-width:0;flex:1 1 140px}
.deal-tools{gap:8px}
.deal-tools .filters{gap:8px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;max-width:100%;min-width:0;flex:1 1 100%}
.deal-tools .filter{flex:none;min-height:36px}
.rail .offer-tile{flex:0 0 210px}
}

.card{position:relative}
.card > .fav{position:absolute;top:10px;right:10px;width:38px;height:38px;border-radius:50%;border:1.5px solid var(--ink);background:var(--white);display:flex;align-items:center;justify-content:center;cursor:pointer;box-shadow:2px 2px 0 var(--ink);padding:0;z-index:2}
.fav svg{fill:none;stroke:var(--ink);stroke-width:2;overflow:visible}
.fav[aria-pressed="true"] svg{fill:var(--red);stroke:var(--red)}
.fav:focus-visible,.follow:focus-visible{outline:3px solid var(--navy);outline-offset:2px}
.fav-big{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 18px;border-radius:999px;border:1.5px solid var(--ink);background:var(--white);font:inherit;font-weight:700;color:var(--ink);cursor:pointer;box-shadow:2px 2px 0 var(--ink)}
.fav-big[aria-pressed="true"]{background:#FFF1F1}
.save-row{margin:6px 0 16px}
.follow{display:inline-flex;align-items:center;min-height:40px;padding:0 18px;border-radius:999px;border:1.5px solid var(--navy);background:var(--navy);color:#fff;font:inherit;font-size:.9rem;font-weight:700;cursor:pointer;vertical-align:middle}
.follow[aria-pressed="true"]{background:var(--white);color:var(--navy)}
.follow::before{content:"";display:inline-block;width:1.05em;height:1.05em;margin-right:7px;flex:none;background:currentColor;-webkit-mask:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 20.6s-7.6-4.6-9.3-9.4C1.5 7.8 3.6 4.4 7 4.2c2-.1 3.8 1 5 2.7 1.2-1.7 3-2.8 5-2.7 3.4.2 5.5 3.6 4.3 7-1.7 4.8-9.3 9.4-9.3 9.4z' fill='none' stroke='black' stroke-width='2.2'/%3E%3C/svg%3E\") center/contain no-repeat;mask:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 20.6s-7.6-4.6-9.3-9.4C1.5 7.8 3.6 4.4 7 4.2c2-.1 3.8 1 5 2.7 1.2-1.7 3-2.8 5-2.7 3.4.2 5.5 3.6 4.3 7-1.7 4.8-9.3 9.4-9.3 9.4z' fill='none' stroke='black' stroke-width='2.2'/%3E%3C/svg%3E\") center/contain no-repeat}
.follow[aria-pressed="true"]::before{background:var(--red);-webkit-mask-image:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 20.6s-7.6-4.6-9.3-9.4C1.5 7.8 3.6 4.4 7 4.2c2-.1 3.8 1 5 2.7 1.2-1.7 3-2.8 5-2.7 3.4.2 5.5 3.6 4.3 7-1.7 4.8-9.3 9.4-9.3 9.4z' fill='black'/%3E%3C/svg%3E\");mask-image:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E%3Cpath d='M12 20.6s-7.6-4.6-9.3-9.4C1.5 7.8 3.6 4.4 7 4.2c2-.1 3.8 1 5 2.7 1.2-1.7 3-2.8 5-2.7 3.4.2 5.5 3.6 4.3 7-1.7 4.8-9.3 9.4-9.3 9.4z' fill='black'/%3E%3C/svg%3E\")}
.follow-row .follow-shop,.offer-merchant .follow-shop{background:var(--white);color:var(--navy)}
.follow-row .follow-shop[aria-pressed="true"],.offer-merchant .follow-shop[aria-pressed="true"]{background:var(--tile)}
.follow-sm{min-height:32px;padding:0 13px;font-size:.8rem}
.brand-follow{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.follow-row{display:flex;gap:10px;flex-wrap:wrap;margin-top:10px}
.offer-merchant .follow{margin-left:8px}
.deal-side{display:flex;flex-direction:column;align-items:flex-end;gap:10px}
.nav-myshop{display:inline-flex;align-items:center;gap:6px}
.nav-heart{fill:none;stroke:currentColor;stroke-width:2;flex:none}
.nav-count{min-width:20px;height:20px;padding:0 6px;border-radius:999px;background:var(--red);color:#fff;font-size:.75rem;font-weight:700;display:inline-flex;align-items:center;justify-content:center}
.nav-count[hidden]{display:none}
.myshop-head{display:flex;justify-content:space-between;align-items:flex-start;gap:16px}
.device-note{flex:none;margin-top:14px;font-size:.82rem;font-weight:700;color:var(--muted);background:var(--white);border-radius:999px;padding:6px 14px;box-shadow:var(--shadow)}
#ms-full section,#ms-empty{margin:28px 0 36px}
#ms-full section[hidden],#ms-empty[hidden],#ms-full[hidden]{display:none}
.ms-empty{background:var(--white);border-radius:var(--radius);box-shadow:var(--shadow);padding:28px 32px;margin-bottom:28px}
.ms-empty p{max-width:680px}
.ms-more{margin-top:18px}
.ms-more[hidden]{display:none}
.promo-shop{font-size:.78rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--red-text)}
.promos[hidden]{display:none}
.ms-merchants{list-style:none;margin:0;padding:4px 0 8px;display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:14px}
.ms-merchant{background:var(--white);border-radius:16px;box-shadow:var(--shadow);padding:16px;display:flex;flex-direction:column;gap:10px}
.ms-merchant a{display:flex;flex-direction:column;align-items:flex-start;gap:6px;text-decoration:none;color:var(--ink)}
.ms-merchant img,.ms-mono{width:56px;height:56px;border-radius:12px;object-fit:contain;background:var(--tile)}
.ms-mono{display:flex;align-items:center;justify-content:center;font-family:var(--serif);font-weight:700;font-size:1.5rem}
.ms-mname{font-family:var(--serif);font-weight:700;font-size:1.08rem}
.ms-mcount{font-size:.85rem;color:var(--muted)}
.ms-merchant .sale-tag{margin-left:0}
.ms-merchant .follow{align-self:flex-start}
.ms-merchant.is-gone{opacity:.7}
.ms-gone-item{margin-top:22px;background:var(--white);border-radius:16px;box-shadow:var(--shadow);padding:16px 18px}
.ms-gone-card{display:flex;gap:14px;align-items:center;margin-bottom:12px}
.ms-gone-card img{width:72px;height:90px;object-fit:cover;border-radius:10px;filter:grayscale(1);opacity:.6;background:var(--tile)}
.ms-gone-card p{margin:0}
.ms-gone-name{font-family:var(--serif);font-weight:700;color:var(--muted)}
.ms-gone-status{font-weight:700;color:var(--red-text);font-size:.9rem;margin-top:2px !important}
.ms-remove{background:none;border:0;padding:0;margin-top:6px;font:inherit;font-size:.88rem;font-weight:700;cursor:pointer;color:var(--ink);text-decoration:underline}
.ms-similar{margin-top:8px}
@media (max-width:700px){
.card > .fav{width:34px;height:34px;top:8px;right:8px}
.myshop-head{flex-direction:column;gap:0}
.deal-side{align-items:flex-start}
.ms-merchants{grid-template-columns:repeat(2,1fr);gap:10px}
.ms-empty{padding:20px}
}
@media (max-width:480px){
.nav-links{max-width:100%;overflow-x:auto;scrollbar-width:none;gap:0}
.nav-links::-webkit-scrollbar{display:none}
.nav-links a{padding:6px 6px;font-size:.88rem}
.nav-myshop{gap:3px}
.nav-count{min-width:17px;height:17px;padding:0 4px;font-size:.68rem}
}
@media (max-width:374px){
.nav-links a{padding:5px 4px;font-size:.78rem}
.nav-count{min-width:15px;height:15px;font-size:.62rem}
.nav-heart{width:16px;height:16px}
}
"""


JS = r"""(function () {
  // Search boxes: show the clear button only when there is text.
  document.querySelectorAll('.search').forEach(function (form) {
    var input = form.querySelector('input'), clear = form.querySelector('.search-clear');
    function update() { clear.hidden = !input.value; }
    input.addEventListener('input', update);
    clear.addEventListener('click', function () {
      input.value = '';
      update();
      input.focus();
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    update();
  });

  // A product photo that fails to load (the shop has deleted it) becomes a
  // tidy "Photo coming soon" tile instead of a broken image and its alt text.
  function photoFailed(img) {
    // A logo in a <picture> whose WebP version failed: drop the WebP and use the PNG fallback.
    var pic = img.parentNode && img.parentNode.tagName === 'PICTURE' && img.parentNode;
    if (pic && pic.querySelector('source')) {
      Array.prototype.forEach.call(pic.querySelectorAll('source'), function (s) { s.remove(); });
      img.src = img.getAttribute('src');
      return;
    }
    // A resized copy from the image cache failed: try the shop's original photo once.
    var cached = img.src.indexOf('https://wsrv.nl/') === 0 && /[?&]url=([^&]+)/.exec(img.src);
    if (cached) { img.src = decodeURIComponent(cached[1]); return; }
    var box = img.closest('.thumb, .product-image');
    if (box) box.classList.add('noimg');
  }
  document.addEventListener('error', function (e) {
    if (e.target.tagName === 'IMG') photoFailed(e.target);
  }, true);
  // Photos that had already failed before this script ran.
  document.querySelectorAll('.thumb img, .product-image img, picture img').forEach(function (img) {
    if (img.complete && img.naturalWidth === 0 && img.getAttribute('src')) photoFailed(img);
  });

  // Product rails: arrow buttons.
  document.querySelectorAll('.rail-section').forEach(function (s) {
    var rail = s.querySelector('.rail');
    s.querySelectorAll('.rail-btn').forEach(function (b) {
      b.addEventListener('click', function () {
        rail.scrollBy({ left: Number(b.dataset.dir) * rail.clientWidth * 0.8, behavior: 'smooth' });
      });
    });
  });

  // Filter sheet: one "Filter" button opens it; active filters show as removable chips.
  var sheet = document.getElementById('filter-sheet');
  var sheetUI = null;
  if (sheet) {
    var opener = document.getElementById('open-filters'), badge = document.getElementById('filter-badge');
    var activeRow = document.getElementById('active-filters'), done = document.getElementById('sheet-done');
    var clearAll = document.getElementById('sheet-clear'), onClear = function () {};
    opener.addEventListener('click', function () { sheet.showModal(); });
    document.getElementById('sheet-close').addEventListener('click', function () { sheet.close(); });
    done.addEventListener('click', function () { sheet.close(); });
    sheet.addEventListener('click', function (e) { if (e.target === sheet) sheet.close(); });
    clearAll.addEventListener('click', function () { onClear(); });
    sheetUI = {
      // active: [{label, remove}], count: results showing, clear: turns every filter off
      update: function (active, count, clear) {
        onClear = clear;
        badge.hidden = !active.length;
        badge.textContent = active.length;
        opener.classList.toggle('on', active.length > 0);
        opener.setAttribute('aria-label', active.length ? 'Filter, ' + active.length + ' on' : 'Filter');
        clearAll.disabled = !active.length;
        done.textContent = 'Show ' + count + (count === 1 ? ' result' : ' results');
        activeRow.hidden = !active.length;
        activeRow.textContent = '';
        active.forEach(function (a) {
          var chip = document.createElement('button');
          chip.type = 'button';
          chip.className = 'active-chip';
          chip.setAttribute('aria-label', 'Remove filter: ' + a.label);
          chip.textContent = a.label + ' ✕';
          chip.addEventListener('click', a.remove);
          activeRow.appendChild(chip);
        });
      }
    };
  }

  // Category pages: filter the cards already on the page by category (the chips under
  // the intro, or the dropdown in the filter sheet), by type within a category (a second
  // row of chips, or the Type dropdown), by who they are for and by tags (dietary,
  // bike features). A link can open a category or type: page.html#category or #category--type.
  var list = document.getElementById('results');
  var sectionChips = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.jump-chip[data-section]'));
  var typeChips = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.type-chip'));
  var typeRows = Array.prototype.slice.call(document.querySelectorAll('.type-row'));
  var sectionSelect = document.getElementById('section-select');
  var typeSelect = document.getElementById('type-select');
  var pageFilters = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.filter[data-gender]'));
  var tagFilters = list ? [] : Array.prototype.slice.call(document.querySelectorAll('.filter[data-tag]'));
  if (!list && sheetUI && (sectionChips.length || pageFilters.length || tagFilters.length)) {
    var grids = Array.prototype.slice.call(document.querySelectorAll('main ul.grid'));
    var chosen = [], tags = [], section = '', kind = '';
    var passes = function (li) {
      if (chosen.length && chosen.indexOf(li.dataset.g || 'unspecified') === -1) return false;
      var have = ' ' + (li.dataset.tags || '') + ' ';
      return tags.every(function (t) { return have.indexOf(' ' + t + ' ') !== -1; });
    };
    var apply = function () {
      var total = 0, typeCounts = {};
      grids.forEach(function (grid) {
        var visible = 0;
        Array.prototype.forEach.call(grid.children, function (li) {
          var ok = passes(li);
          if (ok && li.dataset.t) typeCounts[li.dataset.t] = (typeCounts[li.dataset.t] || 0) + 1;
          var show = ok && (!kind || li.dataset.t === kind);
          li.hidden = !show;
          if (show) visible++;
        });
        var heading = grid.previousElementSibling;
        var chip = heading.id && document.querySelector('.jump-chip[data-section="' + heading.id + '"]');
        if (chip) {
          var all = 0;
          Array.prototype.forEach.call(grid.children, function (li) { if (passes(li)) all++; });
          chip.querySelector('span').textContent = all;
          chip.hidden = !all && section !== heading.id;
          chip.setAttribute('aria-pressed', section === heading.id);
        }
        var inSection = !section || section === heading.id;
        grid.hidden = heading.hidden = !visible || !inSection;
        if (inSection) total += visible;
      });
      typeRows.forEach(function (row) { row.hidden = row.dataset.parent !== section; });
      typeChips.forEach(function (chip) {
        var n = typeCounts[chip.dataset.type] || 0;
        chip.querySelector('span').textContent = n;
        chip.hidden = !n && kind !== chip.dataset.type;
        chip.setAttribute('aria-pressed', kind === chip.dataset.type);
      });
      // On phones the chip rows scroll sideways: bring the chosen chips into view.
      ['.jump-chip[data-section][aria-pressed="true"]', '.type-chip[aria-pressed="true"]'].forEach(function (sel) {
        var on = document.querySelector(sel);
        if (!on || on.offsetParent === null) return;
        var row = on.parentNode, r = on.getBoundingClientRect(), rr = row.getBoundingClientRect();
        if (row.scrollWidth > row.clientWidth) row.scrollLeft += (r.left - rr.left) - (rr.width - r.width) / 2;
      });
      if (sectionSelect) { sectionSelect.value = section; sectionSelect.classList.toggle('on', !!section); }
      if (typeSelect) {
        Array.prototype.forEach.call(typeSelect.options, function (o) {
          if (o.value) o.hidden = o.disabled = o.dataset.parent !== section;
        });
        typeSelect.disabled = !section || !typeSelect.querySelector('option[data-parent="' + section + '"]');
        typeSelect.value = kind;
        typeSelect.classList.toggle('on', !!kind);
      }
      var active = [];
      if (section) {
        var on = document.querySelector('.jump-chip[data-section="' + section + '"]');
        active.push({ label: on ? on.dataset.label : section, remove: function () { setSection(''); } });
      }
      if (kind) {
        var tOn = document.querySelector('.type-chip[data-type="' + kind + '"]');
        active.push({ label: tOn ? tOn.dataset.label : kind, remove: function () { setType(''); } });
      }
      pageFilters.forEach(function (f) {
        var isOn = chosen.indexOf(f.dataset.gender) !== -1;
        f.setAttribute('aria-pressed', isOn);
        if (isOn) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      });
      tagFilters.forEach(function (f) {
        var isOn = tags.indexOf(f.dataset.tag) !== -1;
        f.setAttribute('aria-pressed', isOn);
        if (isOn) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      });
      sheetUI.update(active, total, function () { chosen = []; tags = []; section = ''; kind = ''; apply(); });
    };
    var scrollToChips = function () {
      var tools = document.querySelector('.jump');
      if (tools && tools.getBoundingClientRect().top < 0) tools.scrollIntoView({ block: 'start' });
    };
    var setSection = function (value) {
      section = value;
      kind = '';
      apply();
      if (value) scrollToChips();
    };
    var setType = function (value) {
      kind = value;
      if (value) section = value.split('--')[0];
      apply();
      if (value) scrollToChips();
    };
    sectionChips.forEach(function (chip) {
      chip.addEventListener('click', function () {
        setSection(section === chip.dataset.section ? '' : chip.dataset.section);
      });
    });
    typeChips.forEach(function (chip) {
      chip.addEventListener('click', function () { setType(kind === chip.dataset.type ? '' : chip.dataset.type); });
    });
    if (sectionSelect) sectionSelect.addEventListener('change', function () { setSection(sectionSelect.value); });
    if (typeSelect) typeSelect.addEventListener('change', function () { setType(typeSelect.value); });
    pageFilters.forEach(function (f) {
      f.querySelector('.n').textContent = document.querySelectorAll(
        'main ul.grid > li[data-g="' + (f.dataset.gender === 'unspecified' ? '' : f.dataset.gender) + '"]').length;
      f.addEventListener('click', function () {
        var i = chosen.indexOf(f.dataset.gender);
        if (i === -1) chosen.push(f.dataset.gender); else chosen.splice(i, 1);
        apply();
      });
    });
    tagFilters.forEach(function (f) {
      f.addEventListener('click', function () {
        var i = tags.indexOf(f.dataset.tag);
        if (i === -1) tags.push(f.dataset.tag); else tags.splice(i, 1);
        apply();
      });
    });
    // "Biggest saving" puts products whose retailer gives a higher earlier price first, biggest
    // difference first; "Recommended" restores the page's own order.
    var pageSort = document.getElementById('page-sort');
    if (pageSort) {
      grids.forEach(function (grid) {
        Array.prototype.forEach.call(grid.children, function (li, i) { li.dataset.pos = i; });
      });
      pageSort.addEventListener('change', function () {
        grids.forEach(function (grid) {
          var items = Array.prototype.slice.call(grid.children);
          items.sort(pageSort.value === 'saving'
            ? function (a, b) { return (+b.dataset.save || 0) - (+a.dataset.save || 0) || a.dataset.pos - b.dataset.pos; }
            : function (a, b) { return a.dataset.pos - b.dataset.pos; });
          items.forEach(function (li) { grid.appendChild(li); });
        });
        pageSort.classList.toggle('on', !!pageSort.value);
      });
    }
    // A link to a category or type (e.g. "See all" on a product page) opens with it chosen.
    var start = decodeURIComponent(location.hash.slice(1));
    if (start && document.querySelector('.type-chip[data-type="' + start + '"]')) { kind = start; section = start.split('--')[0]; }
    else if (start && document.querySelector('.jump-chip[data-section="' + start.split('--')[0] + '"]')) section = start.split('--')[0];
    apply();
  }

  // Brands page: search by name and filter by medal rating; letters with no match hide.
  var brandSearch = document.getElementById('brand-search');
  if (brandSearch) {
    var rows = Array.prototype.slice.call(document.querySelectorAll('.brand-row'));
    var groupsB = Array.prototype.slice.call(document.querySelectorAll('.brand-group'));
    var tierBtns = Array.prototype.slice.call(document.querySelectorAll('.filter[data-tier]'));
    var count = document.getElementById('brand-count'), empty = document.getElementById('brand-empty');
    var tiersOn = [];
    var norm = function (t) { return t.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ''); };
    rows.forEach(function (r) { r.dataset.key = norm(r.dataset.name); });
    var applyB = function () {
      var q = norm(brandSearch.value.trim()), shown = 0;
      rows.forEach(function (r) {
        var ok = (!q || r.dataset.key.indexOf(q) !== -1) && (!tiersOn.length || tiersOn.indexOf(r.dataset.tier) !== -1);
        r.hidden = !ok;
        if (ok) shown++;
      });
      groupsB.forEach(function (g) { g.hidden = !g.querySelector('.brand-row:not([hidden])'); });
      tierBtns.forEach(function (b) { b.setAttribute('aria-pressed', tiersOn.indexOf(b.dataset.tier) !== -1); });
      count.textContent = (q || tiersOn.length) ? shown + ' of ' + rows.length + ' brands' : rows.length + ' brands';
      empty.hidden = shown > 0;
    };
    brandSearch.addEventListener('input', applyB);
    tierBtns.forEach(function (b) {
      b.addEventListener('click', function () {
        var i = tiersOn.indexOf(b.dataset.tier);
        if (i === -1) tiersOn.push(b.dataset.tier); else tiersOn.splice(i, 1);
        applyB();
      });
    });
    applyB();
  }

  // Feedback form (contact.html#feedback): sends to the BuyBritish database, which only lets
  // visitors add feedback. Links can preset the topic: contact.html?type=rating&about=...#feedback
  var fbForm = document.getElementById('feedback-form');
  if (fbForm) {
    var FB_URL = 'https://emnnkcmpyrlfiszhwjsw.supabase.co/rest/v1/feedback';
    var FB_KEY = 'sb_publishable_EXFik5Db02VRpCshGHCJLg_7_Fou_-g';
    var params = new URLSearchParams(location.search);
    var kindSel = document.getElementById('fb-kind'), msg = document.getElementById('fb-message');
    var email = document.getElementById('fb-email'), status = document.getElementById('fb-status');
    var send = document.getElementById('fb-send'), about = (params.get('about') || '').slice(0, 300);
    if (['brand', 'rating', 'site', 'other'].indexOf(params.get('type')) !== -1) kindSel.value = params.get('type');
    if (about) {
      document.getElementById('fb-about').textContent = about;
      document.getElementById('fb-about-row').hidden = false;
    }
    var hints = { brand: 'Which brand or product? Where is it made, if you know?',
                  rating: 'What looks wrong? A link to where the brand says otherwise helps us check.',
                  site: 'What could be better, or what went wrong?', other: '' };
    var hint = function () { msg.placeholder = hints[kindSel.value] || ''; };
    kindSel.addEventListener('change', hint);
    hint();
    var say = function (text, ok) { status.textContent = text; status.className = 'fb-status ' + (ok ? 'ok' : 'err'); };
    fbForm.addEventListener('submit', function (e) {
      e.preventDefault();
      var text = msg.value.trim(), mail = email.value.trim();
      if (text.length < 3) { say('Please write a little more.', false); msg.focus(); return; }
      if (mail && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail)) { say('That email address doesn\'t look right.', false); email.focus(); return; }
      if (document.getElementById('fb-website').value) { say('Thank you, your feedback has been sent.', true); fbForm.reset(); return; }
      send.disabled = true;
      say('Sending…', true);
      fetch(FB_URL, {
        method: 'POST',
        headers: { apikey: FB_KEY, 'Content-Type': 'application/json', Prefer: 'return=minimal' },
        body: JSON.stringify({ kind: kindSel.value, message: text, email: mail || null,
                               page: (document.referrer || '').replace(/^https?:\/\/[^/]+/, '').slice(0, 300) || null,
                               about: about || null })
      }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        say('Thank you, your feedback has been sent.', true);
        msg.value = '';
      }).catch(function () {
        say('Sorry, that didn\'t send. Please try again, or email hello@buybritish.co.', false);
      }).then(function () { send.disabled = false; });
    });
  }

  // Search page.
  if (!list) return;
  var form = document.getElementById('search-form'), input = form.querySelector('input');
  var sortEl = document.getElementById('sort'), countEl = document.getElementById('count');
  var kicker = document.getElementById('kicker'), empty = document.getElementById('empty');
  var more = document.getElementById('more'), tries = document.getElementById('tries');
  var filters = document.querySelectorAll('.filter');
  var ORDER = { gold: 0, silver: 1, bronze: 2 }, NAMES = { gold: 'Gold', silver: 'Silver', bronze: 'Bronze' };
  var GENDERS = ['women', 'men', 'kids', 'unisex', 'unspecified'];
  var PAGE = 48, products = [], shown = PAGE;
  var params = new URLSearchParams(location.search);
  var state = {
    q: params.get('q') || '',
    tiers: (params.get('tier') || '').split(',').filter(function (t) { return t in ORDER; }),
    direct: params.get('direct') === '1',
    sale: params.get('sale') === '1',
    shop: params.get('shop') || '',
    genders: (params.get('for') || '').split(',').filter(function (x) { return GENDERS.indexOf(x) !== -1; }),
    sort: params.get('sort') || 'most_british'
  };
  input.value = state.q;
  input.dispatchEvent(new Event('input'));
  sortEl.value = state.sort;
  if (!sortEl.value) { sortEl.value = state.sort = 'most_british'; }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(p) { return '£' + p.toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function card(p) { return window.bbCard(p, ''); }
  function syncUrl() {
    var u = new URLSearchParams();
    if (state.q) u.set('q', state.q);
    if (state.tiers.length) u.set('tier', state.tiers.join(','));
    if (state.direct) u.set('direct', '1');
    if (state.sale) u.set('sale', '1');
    if (state.shop) u.set('shop', state.shop);
    if (state.genders.length) u.set('for', state.genders.join(','));
    if (state.sort !== 'most_british') u.set('sort', state.sort);
    var qs = u.toString();
    history.replaceState(null, '', qs ? '?' + qs : location.pathname);
  }
  function render() {
    var words = state.q.toLowerCase().split(/\s+/).filter(Boolean);
    var matched = products.filter(function (p) {
      return words.every(function (w) { return p.k.indexOf(w) !== -1; });
    });
    function inName(p) { var t = p.t.toLowerCase(); return words.every(function (w) { return t.indexOf(w) !== -1; }) ? 1 : 0; }
    var counts = { gold: 0, silver: 0, bronze: 0 };
    var forCounts = { women: 0, men: 0, kids: 0, unisex: 0, unspecified: 0 };
    var saleCount = 0;
    matched.forEach(function (p) { counts[p.m]++; forCounts[p.g || 'unspecified']++; if (p.w) saleCount++; });
    var out = matched.filter(function (p) {
      return (!state.tiers.length || state.tiers.indexOf(p.m) !== -1) && (!state.direct || p.d) && (!state.sale || p.w) && (!state.shop || p.r === state.shop) &&
        (!state.genders.length || state.genders.indexOf(p.g || 'unspecified') !== -1);
    });
    var by = {
      // Products whose own name matches come before ones matched only by brand or category.
      most_british: function (a, b) { return inName(b) - inName(a) || ORDER[a.m] - ORDER[b.m] || a.p - b.p; },
      price_asc: function (a, b) { return a.p - b.p; },
      price_desc: function (a, b) { return b.p - a.p; },
      // Biggest saving between the retailer's was-price and today's price; products not on sale last.
      saving: function (a, b) { return (b.sv || 0) - (a.sv || 0) || ORDER[a.m] - ORDER[b.m] || a.p - b.p; },
      name_asc: function (a, b) { return a.t.localeCompare(b.t); },
      name_desc: function (a, b) { return b.t.localeCompare(a.t); }
    };
    out.sort(by[state.sort] || by.most_british);
    var active = [];
    filters.forEach(function (f) {
      var on = f.dataset.tier ? state.tiers.indexOf(f.dataset.tier) !== -1
        : f.dataset.gender ? state.genders.indexOf(f.dataset.gender) !== -1
        : f.dataset.sale ? state.sale : state.direct;
      f.setAttribute('aria-pressed', on);
      if (on) active.push({ label: f.dataset.label, remove: function () { f.click(); } });
      var n = f.querySelector('.n');
      if (n) n.textContent = f.dataset.tier ? counts[f.dataset.tier] : f.dataset.sale ? saleCount : forCounts[f.dataset.gender];
    });
    if (state.shop) active.push({ label: state.shop, remove: function () { state.shop = ''; change(); } });
    kicker.textContent = state.q ? 'Results for "' + state.q + '"' : state.shop ? (state.sale ? 'Sale items at ' : 'Products at ') + state.shop : 'All British finds';
    countEl.textContent = out.length + (out.length === 1 ? ' result' : ' results');
    tries.hidden = !!state.q;
    list.innerHTML = out.slice(0, shown).map(card).join('');
    if (window.bbSaved) window.bbSaved.mark(list);
    empty.hidden = out.length > 0;
    more.hidden = out.length <= shown;
    sheetUI.update(active, out.length, function () {
      state.tiers = []; state.genders = []; state.direct = false; state.sale = false; state.shop = ''; change();
    });
    syncUrl();
  }
  function change() { shown = PAGE; render(); }

  input.addEventListener('input', function () { state.q = input.value.trim(); change(); });
  form.addEventListener('submit', function (e) { e.preventDefault(); input.blur(); });
  sortEl.addEventListener('change', function () { state.sort = sortEl.value; change(); });
  filters.forEach(function (f) {
    f.addEventListener('click', function () {
      var set = f.dataset.tier ? state.tiers : f.dataset.gender ? state.genders : null;
      var value = f.dataset.tier || f.dataset.gender;
      if (set) {
        var i = set.indexOf(value);
        if (i === -1) set.push(value); else set.splice(i, 1);
      } else if (f.dataset.sale) { state.sale = !state.sale; } else { state.direct = !state.direct; }
      change();
    });
  });
  document.querySelectorAll('.try').forEach(function (b) {
    b.addEventListener('click', function () { input.value = b.textContent; input.dispatchEvent(new Event('input')); });
  });
  document.getElementById('reset').addEventListener('click', function () {
    state.tiers = []; state.genders = []; state.direct = false; state.sale = false; state.shop = ''; input.value = ''; input.dispatchEvent(new Event('input'));
  });
  more.addEventListener('click', function () { shown += PAGE; render(); });

  fetch('products.json').then(function (r) { return r.json(); }).then(function (data) {
    products = data; render();
  }).catch(function () { countEl.textContent = 'Search could not load. Please refresh the page.'; });
})();

// "Ends today" / "Ends in 3 days", worked out from today's UK date so a cached page stays right.
(function () {
  var ends = document.querySelectorAll('.ends[data-ends]');
  if (!ends.length) return;
  var ukToday;
  try { ukToday = new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London' }).format(new Date()); }
  catch (e) { ukToday = new Date().toISOString().slice(0, 10); }
  var t0 = Date.parse(ukToday + 'T00:00:00Z'), MONTHS = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ');
  ends.forEach(function (el) {
    var d = Date.parse(el.dataset.ends + 'T00:00:00Z'), days = Math.round((d - t0) / 864e5);
    if (days < 0) { var item = el.closest('.promo'); if (item) item.dataset.expired = '1'; el.textContent = 'Ended'; return; }
    el.textContent = days === 0 ? 'Ends today' : days === 1 ? 'Ends tomorrow' : days <= 14 ? 'Ends in ' + days + ' days'
      : 'Ends ' + new Date(d).getUTCDate() + ' ' + MONTHS[new Date(d).getUTCMonth()];
    if (days <= 3) el.classList.add('soon');
  });
})();

// Deals page: category, medal rating and size-of-discount filters; sort by biggest saving or ending soonest.
(function () {
  var list = document.getElementById('deal-list');
  if (!list) return;
  var SHOW = 4;
  var catEl = document.getElementById('deal-cat'), sortEl = document.getElementById('deal-sort');
  var totalEl = document.getElementById('deal-total'), emptyEl = document.getElementById('deal-empty');
  var tierBtns = document.querySelectorAll('.deal-tools .filter[data-tier]');
  var minBtns = document.querySelectorAll('.deal-tools .filter[data-min]');
  var shops = Array.prototype.slice.call(list.querySelectorAll('.deal-shop'));
  var params = new URLSearchParams(location.search);
  var state = { cat: params.get('cat') || '', tiers: (params.get('tier') || '').split(',').filter(Boolean),
                min: +params.get('min') || 0, sort: params.get('sort') === 'ending' ? 'ending' : 'saving' };
  if (catEl) catEl.value = state.cat;
  if (catEl && catEl.value !== state.cat) state.cat = '';
  sortEl.value = state.sort;

  function render() {
    var nShops = 0, nDeals = 0;
    shops.forEach(function (shop) {
      var best = 0, shown = 0, anyCard = false;
      shop.querySelectorAll('.deal-grid > li').forEach(function (li) {
        var ok = (!state.cat || li.dataset.p === state.cat) && (!state.tiers.length || state.tiers.indexOf(li.dataset.m) !== -1) &&
          (+li.dataset.save || 0) >= state.min;
        if (ok) { anyCard = true; nDeals++; best = Math.max(best, +li.dataset.save || 0); }
        li.hidden = !ok || shown >= SHOW;
        if (ok) shown++;
      });
      var anyPromo = false, soonest = '';
      shop.querySelectorAll('.promo').forEach(function (pr) {
        // A promotion has no category of its own: with a category chosen it shows only if the shop
        // has reduced products there. With a minimum discount it needs a stated percentage that big.
        var ok = !pr.dataset.expired && (!state.tiers.length || state.tiers.indexOf(pr.dataset.m) !== -1) &&
          (!state.min || (+pr.dataset.pct || 0) >= state.min) && (!state.cat || anyCard);
        pr.hidden = !ok;
        if (ok) { anyPromo = true; nDeals++; best = Math.max(best, +pr.dataset.pct || 0);
          if (pr.dataset.ends && (!soonest || pr.dataset.ends < soonest)) soonest = pr.dataset.ends; }
      });
      shop.hidden = !(anyCard || anyPromo);
      shop.dataset.liveBest = best;
      shop.dataset.liveEnds = soonest || '9999-12-31';
      if (!shop.hidden) nShops++;
    });
    var order = shops.slice().sort(state.sort === 'ending'
      ? function (a, b) { return a.dataset.liveEnds < b.dataset.liveEnds ? -1 : a.dataset.liveEnds > b.dataset.liveEnds ? 1 : b.dataset.liveBest - a.dataset.liveBest; }
      : function (a, b) { return b.dataset.liveBest - a.dataset.liveBest; });
    order.forEach(function (shop) { list.appendChild(shop); });
    tierBtns.forEach(function (b) { b.setAttribute('aria-pressed', state.tiers.indexOf(b.dataset.tier) !== -1); });
    minBtns.forEach(function (b) { b.setAttribute('aria-pressed', +b.dataset.min === state.min); });
    if (catEl) catEl.classList.toggle('on', !!state.cat);
    totalEl.textContent = nShops + (nShops === 1 ? ' shop · ' : ' shops · ') + nDeals + (nDeals === 1 ? ' deal' : ' deals');
    emptyEl.hidden = nShops > 0;
    var u = new URLSearchParams();
    if (state.cat) u.set('cat', state.cat);
    if (state.tiers.length) u.set('tier', state.tiers.join(','));
    if (state.min) u.set('min', state.min);
    if (state.sort !== 'saving') u.set('sort', state.sort);
    var qs = u.toString();
    history.replaceState(null, '', (qs ? '?' + qs : location.pathname) + location.hash);
  }
  if (catEl) catEl.addEventListener('change', function () { state.cat = catEl.value; render(); });
  sortEl.addEventListener('change', function () { state.sort = sortEl.value; render(); });
  tierBtns.forEach(function (b) { b.addEventListener('click', function () {
    var i = state.tiers.indexOf(b.dataset.tier);
    if (i === -1) state.tiers.push(b.dataset.tier); else state.tiers.splice(i, 1);
    render();
  }); });
  minBtns.forEach(function (b) { b.addEventListener('click', function () {
    state.min = state.min === +b.dataset.min ? 0 : +b.dataset.min; render();
  }); });
  render();
})();

// ---------------------------------------------------------------- shared tile builder
(function () {
  var NAMES = { gold: 'Gold', silver: 'Silver', bronze: 'Bronze' };
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function money(p) { return '£' + (+p).toLocaleString('en-GB', { minimumFractionDigits: 2, maximumFractionDigits: 2 }); }
  function slug(s) { return String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, ''); }
  window.bbEsc = esc; window.bbMoney = money; window.bbSlug = slug; window.bbTierName = NAMES;
  window.bbMedal = function (m, size) {
    size = size || 20;
    return '<svg class="medal" width="' + size + '" height="' + Math.round(size * 1.15) + '" role="img" aria-label="' + NAMES[m] +
      ' medal rating"><use href="#medal-' + m + '"/></svg>';
  };
  // p uses the products.json fields: s slug, t title, b brand, r shop, o origin, m medal, d direct, p price,
  // v varies, w was-price, i image, id product key, pg page, sc section.
  window.bbCard = function (p, root, extra) {
    root = root || '';
    return '<li class="card' + (extra || '') + '" data-id="' + esc(p.id) + '" data-pr="' + p.p + '"' + (p.w ? ' data-w="' + p.w + '"' : '') +
      ' data-g="' + esc(p.g || '') + '" data-m="' + p.m + '" data-p="' + esc(p.pg || '') + '" data-sc="' + esc(p.sc || '') + '">' +
      '<a href="' + root + esc(p.u || ('p/' + p.s + '.html')) + '">' +
      '<div class="thumb"><img src="' + esc(p.i) + '" alt="' + esc(p.t) + '" loading="lazy" width="480" height="600">' +
      '<span class="chips"><span class="chip chip-' + p.m + '">' + window.bbMedal(p.m) + NAMES[p.m] + '</span>' +
      (p.d ? '<span class="chip chip-direct">Direct</span>' : '') + '</span></div>' +
      '<div class="card-body"><span class="brand">' + esc(p.b) + '</span><span class="name">' + esc(p.t) + '</span>' +
      '<span class="price">' + (p.v ? 'From ' : '') + money(p.p) + (p.w ? ' <s class="was">' + money(p.w) + '</s> <span class="sale-tag">Sale</span>' : '') +
      '</span>' + (p.o ? '<span class="origin">' + esc(p.o) + '</span>' : '') +
      '<span class="strip"><span>' + esc(p.r || p.b) + '</span><b>View ›</b></span></div></a>' +
      '<button type="button" class="fav" aria-pressed="false" aria-label="Save ' + esc(p.t) + '"><svg width="20" height="20" aria-hidden="true"><use href="#heart"/></svg></button></li>';
  };
})();

// ---------------------------------------------------------------- saved products and followed brands
// Stored on this device only, in localStorage under one versioned key. Shape (ready to sync to an
// account later: every change carries a time, and removals are kept as tombstones):
//   { v: 1,
//     items:   { "product:<key>": { at: ISO time saved, snap: {t,b,r,m,p,w,v,i,u,pg,sc} },
//                "brand:<slug>" | "shop:<slug>": { at, snap: {n, m, u} } },
//     removed: { "<same keys>": ISO time removed },
//     lastVisit, prevVisit: ISO times of My Shop visits (for "New from your brands") }
// Product keys come from build_site.product_key (merchant + feed brand + product name, hashed), so
// they survive the daily rebuild. If storage is blocked, everything still works for the page.
(function () {
  var KEY = 'buybritish.saved.v1', data = null, blocked = false;
  function fresh() { return { v: 1, items: {}, removed: {} }; }
  function load() {
    if (data) return data;
    try { data = JSON.parse(window.localStorage.getItem(KEY) || 'null'); } catch (e) { blocked = true; data = null; }
    if (!data || data.v !== 1 || typeof data.items !== 'object') data = fresh();
    if (!data.removed) data.removed = {};
    return data;
  }
  function save() {
    var cutoff = Date.now() - 180 * 864e5;  // tombstones are only needed until a sync; keep six months
    Object.keys(data.removed).forEach(function (k) { if (Date.parse(data.removed[k]) < cutoff) delete data.removed[k]; });
    try { window.localStorage.setItem(KEY, JSON.stringify(data)); } catch (e) { blocked = true; }
  }
  function has(k) { return !!load().items[k]; }
  function set(k, on, snap) {
    var d = load(), now = new Date().toISOString();
    if (on) { d.items[k] = { at: now, snap: snap || {} }; delete d.removed[k]; }
    else if (d.items[k]) { delete d.items[k]; d.removed[k] = now; }
    save(); refresh();
  }
  function tileSnap(li) {
    var q = function (sel) { var el = li.querySelector(sel); return el ? el.textContent.trim() : ''; };
    var img = li.querySelector('img'), a = li.querySelector('a');
    var href = a ? a.getAttribute('href').replace(/^(\.\.\/)+/, '') : '';
    return { t: q('.name'), b: q('.brand'), r: q('.strip span'), m: li.dataset.m, p: +li.dataset.pr || 0, w: +li.dataset.w || 0,
             v: /^From /.test(q('.price')) ? 1 : 0, i: img ? img.getAttribute('src') : '', u: href, pg: li.dataset.p || '', sc: li.dataset.sc || '' };
  }
  function mark(root) {
    (root || document).querySelectorAll('.card[data-id] > .fav').forEach(function (b) {
      b.setAttribute('aria-pressed', has('product:' + b.parentNode.dataset.id));
    });
    (root || document).querySelectorAll('.save-row[data-id] .fav').forEach(function (b) {
      var on = has('product:' + b.closest('.save-row').dataset.id);
      b.setAttribute('aria-pressed', on);
      var t = b.querySelector('.fav-text'); if (t) t.textContent = on ? 'Saved' : 'Save';
    });
    (root || document).querySelectorAll('.follow[data-follow]').forEach(function (b) {
      var on = has(b.dataset.follow);
      b.setAttribute('aria-pressed', on);
      b.textContent = (on ? 'Following' : 'Follow') + (b.dataset.label ? ' ' + b.dataset.label : '');
    });
  }
  function count() { return Object.keys(load().items).length; }
  function refresh() {
    mark();
    var n = count();
    document.querySelectorAll('.nav-count').forEach(function (el) { el.textContent = n; el.hidden = !n; });
    document.querySelectorAll('.nav-myshop').forEach(function (a) {
      a.setAttribute('aria-label', 'My Shop' + (n ? ', ' + n + ' saved' : ''));
    });
    if (window.bbMyShop) window.bbMyShop();
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.fav, .follow');
    if (!b) return;
    e.preventDefault();
    if (b.classList.contains('follow')) {
      set(b.dataset.follow, !has(b.dataset.follow), { n: b.dataset.name, m: b.dataset.m, u: b.dataset.u });
      return;
    }
    var row = b.closest('.save-row'), li = b.closest('.card[data-id]');
    if (row) {
      var snap = {}; try { snap = JSON.parse(row.dataset.snap); } catch (err) {}
      set('product:' + row.dataset.id, !has('product:' + row.dataset.id), snap);
    } else if (li) {
      set('product:' + li.dataset.id, !has('product:' + li.dataset.id), tileSnap(li));
    }
  });
  window.addEventListener('storage', function (e) { if (e.key === KEY) { data = null; refresh(); } });
  window.bbSaved = { load: load, save: save, has: has, set: set, mark: mark, count: count, blocked: function () { load(); return blocked; } };
  refresh();
})();

// ---------------------------------------------------------------- My Shop
(function () {
  var full = document.getElementById('ms-full');
  if (!full) return;
  var S = window.bbSaved, esc = window.bbEsc, slug = window.bbSlug;
  var products = null, byId = {}, brands = {}, promos = [], ready = false;
  var SHOW = 8, shownSale = SHOW, shownNew = SHOW;
  var d = S.load(), now = Date.now();
  // A visit starts when My Shop is opened more than an hour after the last time.
  if (!d.lastVisit || now - Date.parse(d.lastVisit) > 36e5) { d.prevVisit = d.lastVisit || null; }
  d.lastVisit = new Date(now).toISOString();
  S.save();
  if (S.blocked()) document.getElementById('ms-blocked').hidden = false;
  var sortEl = document.getElementById('ms-sort'), shopEl = document.getElementById('ms-shop');

  function getJSON(u) { return fetch(u).then(function (r) { if (!r.ok) throw new Error(u); return r.json(); }); }
  Promise.all([getJSON('products.json'), getJSON('brands.json'), getJSON('promotions.json').catch(function () { return []; })])
    .then(function (res) {
      products = res[0];
      products.forEach(function (p) { if (!byId[p.id]) byId[p.id] = p; });
      products = Object.keys(byId).map(function (k) { return byId[k]; });
      res[1].forEach(function (b) { brands[b.k] = b; });
      promos = res[2];
      ready = true; render();
    })
    .catch(function () { document.getElementById('ms-loading').textContent = 'My Shop could not load. Please refresh the page.'; });

  function followKeysOf(p) { return ['brand:' + slug(p.b), 'shop:' + slug(p.r)]; }
  function ukDay(iso) {
    try { return new Intl.DateTimeFormat('en-CA', { timeZone: 'Europe/London' }).format(new Date(iso)); }
    catch (e) { return iso.slice(0, 10); }
  }
  function endsText(e) {
    if (!e) return 'No end date given';
    var t0 = Date.parse(ukDay(new Date().toISOString()) + 'T00:00:00Z'), days = Math.round((Date.parse(e + 'T00:00:00Z') - t0) / 864e5);
    if (days < 0) return '';
    return days === 0 ? 'Ends today' : days === 1 ? 'Ends tomorrow' : days <= 14 ? 'Ends in ' + days + ' days'
      : 'Ends ' + new Date(e + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  }
  function promoCard(p) {
    var ends = endsText(p.e);
    if (p.e && !ends) return '';
    return '<li class="promo"><p class="promo-shop">' + esc(p.r) + '</p><p class="promo-title">' + esc(p.t) + '</p>' +
      (p.d && p.d.toLowerCase().indexOf(p.t.toLowerCase()) !== 0 ? '<p class="promo-desc">' + esc(p.d) + '</p>' : '') +
      '<p class="promo-meta"><span class="ends' + (/today|tomorrow|in [1-3] days/.test(ends) ? ' soon' : '') + '">' + esc(ends) + '</span></p>' +
      (p.x ? '<p class="promo-note">Offer from ' + esc(p.r) + ', which also sells brands without a medal rating. Look for the medal rating on each product.</p>' : '') +
      (p.u ? '<a class="btn btn-navy promo-btn" href="' + esc(p.u) + '" rel="sponsored noopener" target="_blank">See the offer at ' + esc(p.r) + '</a>' : '') + '</li>';
  }
  function merchantTile(k, b, snap, follow) {
    b = b || { n: snap.n, m: snap.m || 'silver', c: 0, s: 0, u: snap.u || '' };
    var gone = !brands[k];
    return '<li class="ms-merchant' + (gone ? ' is-gone' : '') + '"><a href="' + esc(b.u) + '">' +
      (b.l ? '<img src="logos/' + esc(k.split(':')[1]) + '.webp" alt="" width="56" height="56" loading="lazy">' : '<span class="ms-mono">' + esc((b.n || '?').charAt(0)) + '</span>') +
      '<span class="ms-mname">' + esc(b.n) + '</span>' +
      '<span class="chip chip-' + b.m + '">' + window.bbMedal(b.m, 18) + window.bbTierName[b.m] + '</span>' +
      '<span class="ms-mcount">' + (gone ? 'No products listed right now' : b.c + ' product' + (b.c === 1 ? '' : 's') + (b.shop ? ' · shop' : '')) + '</span>' +
      (b.s ? '<span class="sale-tag">On sale</span>' : '') + '</a>' +
      '<button type="button" class="follow follow-sm" data-follow="' + esc(k) + '" data-name="' + esc(b.n) + '" data-m="' + esc(b.m) + '" data-u="' + esc(b.u) + '" aria-pressed="' + (follow ? 'true' : 'false') + '">' + (follow ? 'Following' : 'Follow') + '</button></li>';
  }
  function similar(snap) {
    var pool = products.filter(function (p) { return p.pg === snap.pg && p.sc === snap.sc; });
    if (pool.length < 4) pool = pool.concat(products.filter(function (p) { return p.pg === snap.pg && p.sc !== snap.sc; }));
    var rank = { gold: 0, silver: 1, bronze: 2 };
    return pool.sort(function (a, b) { return rank[a.m] - rank[b.m] || Math.abs(a.p - snap.p) - Math.abs(b.p - snap.p); }).slice(0, 4);
  }

  window.bbMyShop = function () { if (ready) render(); };
  function render() {
    document.getElementById('ms-loading').hidden = true;
    var items = S.load().items, keys = Object.keys(items);
    var savedKeys = keys.filter(function (k) { return k.indexOf('product:') === 0; });
    var followKeys = keys.filter(function (k) { return k.indexOf('brand:') === 0 || k.indexOf('shop:') === 0; });
    var empty = !keys.length;
    document.getElementById('ms-empty').hidden = !empty;
    full.hidden = empty;
    if (empty) {
      var list = Object.keys(brands).map(function (k) { return brands[k]; }).filter(function (b) { return !b.shop; });
      var pick = [];
      ['gold', 'silver'].forEach(function (t) {
        pick = pick.concat(list.filter(function (b) { return b.m === t; }).sort(function (a, b) { return b.c - a.c; }).slice(0, t === 'gold' ? 4 : 2));
      });
      document.getElementById('ms-suggest').innerHTML = pick.map(function (b) { return merchantTile(b.k, b, null, false); }).join('');
      return;
    }
    var follows = {}; followKeys.forEach(function (k) { follows[k] = 1; });
    var isFollowed = function (p) { return followKeysOf(p).some(function (k) { return follows[k]; }); };

    // On sale now: saved products with a was-price today, then followed brands' reduced products.
    var saleSeen = {}, sale = [];
    savedKeys.forEach(function (k) { var p = byId[k.slice(8)]; if (p && p.w) { sale.push(p); saleSeen[p.id] = 1; } });
    products.filter(function (p) { return p.w && !saleSeen[p.id] && isFollowed(p); })
      .sort(function (a, b) { return (b.sv || 0) - (a.sv || 0); }).forEach(function (p) { sale.push(p); });
    var myPromos = promos.filter(function (p) { return p.k.some(function (k) { return follows[k]; }); }).map(promoCard).join('');
    document.getElementById('ms-promos').innerHTML = myPromos;
    document.getElementById('ms-promos').hidden = !myPromos;
    document.getElementById('ms-promo-note').hidden = !myPromos;
    document.getElementById('ms-sale-grid').innerHTML = sale.slice(0, shownSale).map(function (p) { return window.bbCard(p, ''); }).join('');
    document.getElementById('ms-sale-more').hidden = sale.length <= shownSale;
    document.getElementById('ms-sale').hidden = !sale.length && !myPromos;

    // New from your brands: first listed after the previous visit.
    var prev = S.load().prevVisit, fresh = [];
    if (prev && followKeys.length) {
      var since = ukDay(prev);
      fresh = products.filter(function (p) { return p.f && p.f > since && isFollowed(p); })
        .sort(function (a, b) { return a.f < b.f ? 1 : a.f > b.f ? -1 : 0; });
      document.getElementById('ms-new-since').textContent = 'Since your last visit on ' +
        new Date(prev).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' });
    }
    document.getElementById('ms-new-grid').innerHTML = fresh.slice(0, shownNew).map(function (p) { return window.bbCard(p, ''); }).join('');
    document.getElementById('ms-new-more').hidden = fresh.length <= shownNew;
    document.getElementById('ms-new').hidden = !fresh.length;

    // Your saved products: today's details where the product is still listed, the snapshot where not.
    var live = [], gone = [];
    savedKeys.forEach(function (k) {
      var id = k.slice(8), it = items[k], p = byId[id];
      if (p) live.push({ p: p, at: it.at }); else gone.push({ id: id, s: it.snap || {}, at: it.at });
    });
    var shops = {}; live.forEach(function (x) { shops[x.p.r] = 1; }); gone.forEach(function (x) { if (x.s.r) shops[x.s.r] = 1; });
    var cur = shopEl.value;
    shopEl.innerHTML = '<option value="">All merchants</option>' + Object.keys(shops).sort().map(function (r) {
      return '<option value="' + esc(r) + '"' + (r === cur ? ' selected' : '') + '>' + esc(r) + '</option>'; }).join('');
    if (cur && !shops[cur]) shopEl.value = '';
    var f = shopEl.value;
    var by = {
      recent: function (a, b) { return a.at < b.at ? 1 : -1; },
      price_asc: function (a, b) { return a.p.p - b.p.p; },
      price_desc: function (a, b) { return b.p.p - a.p.p; },
      saving: function (a, b) { return (b.p.sv || 0) - (a.p.sv || 0) || (a.at < b.at ? 1 : -1); }
    };
    var shown = live.filter(function (x) { return !f || x.p.r === f; }).sort(by[sortEl.value] || by.recent);
    document.getElementById('ms-saved-grid').innerHTML = shown.map(function (x) { return window.bbCard(x.p, ''); }).join('');
    document.getElementById('ms-gone').innerHTML = gone.filter(function (x) { return !f || x.s.r === f; }).map(function (x) {
      var sim = similar(x.s);
      return '<div class="ms-gone-item"><div class="ms-gone-card">' +
        (x.s.i ? '<img src="' + esc(x.s.i) + '" alt="" width="96" height="120" loading="lazy">' : '') +
        '<div><p class="brand">' + esc(x.s.b || '') + '</p><p class="ms-gone-name">' + esc(x.s.t || 'Saved product') + '</p>' +
        '<p class="ms-gone-status">No longer available' + (x.s.r ? ' at ' + esc(x.s.r) : '') + '</p>' +
        '<button type="button" class="text-link ms-remove" data-remove="product:' + esc(x.id) + '">Remove</button></div></div>' +
        (sim.length ? '<p class="kicker">Similar British products</p><ul class="grid ms-similar">' + sim.map(function (p) { return window.bbCard(p, ''); }).join('') + '</ul>' : '') +
        '</div>';
    }).join('');
    document.getElementById('ms-saved-count').textContent = savedKeys.length + ' saved';
    document.getElementById('ms-saved').hidden = !savedKeys.length;

    // Your merchants
    document.getElementById('ms-merchants').innerHTML = followKeys.sort(function (a, b) { return items[a].at < items[b].at ? 1 : -1; })
      .map(function (k) { return merchantTile(k, brands[k], items[k].snap || {}, true); }).join('');
    document.getElementById('ms-follows').hidden = !followKeys.length;
    S.mark(full);
  }
  sortEl.addEventListener('change', render);
  shopEl.addEventListener('change', render);
  document.getElementById('ms-sale-more').addEventListener('click', function () { shownSale += 24; render(); });
  document.getElementById('ms-new-more').addEventListener('click', function () { shownNew += 24; render(); });
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('[data-remove]');
    if (b) { S.set(b.dataset.remove, false); }
  });
})();

"""


# Version tag added to the site.css and site.js links. It changes whenever either
# file changes, so browsers load the new styles and script straight away instead
# of an old cached copy alongside new pages.
ASSET_V = hashlib.sha1((CSS + JS).encode("utf-8")).hexdigest()[:10]
# The header logo files get a version tag from their contents, so a browser or the hosting's
# cache can never keep serving an old or broken copy (as happened on 11-14 Dec 2026).
LOGO_V = hashlib.sha1(b"".join((Path(__file__).resolve().parent.parent / f).read_bytes()
                               for f in ("buybritish-logo-dark-360.webp", "buybritish-logo-dark-540.webp",
                                         "buybritish-logo-dark-360.png")
                               if (Path(__file__).resolve().parent.parent / f).exists())).hexdigest()[:8]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="buybritish.db")
    ap.add_argument("--out", required=True)
    ap.add_argument("--first-seen", default=str(FIRST_SEEN), help="file of product first-listed dates (kept between runs)")
    ap.add_argument("--feeds", default="feeds", help="folder holding awin_promotions.json (see fetch_promotions.py)")
    ap.add_argument("--checked", help="date the prices were downloaded, YYYY-MM-DD. Use this when a feed "
                                      "file is older than the import run; defaults to the import date")
    args = ap.parse_args()
    out = Path(args.out)
    rows, checked = load(args.db)
    if args.checked:
        checked = datetime.fromisoformat(args.checked)
    pages = group(rows)
    files, counts = {}, {}
    for key, cfg in PAGES.items():
        files[cfg["file"]], counts[key] = category_page(key, cfg, pages[key], checked)
    import deals
    today = deals.uk_today()
    apply_first_seen(pages, args.first_seen, today)
    promos, skipped, deals_per_source, notes = deals.collect_promotions(args.feeds, today,
                                                                         unrated=deals.unrated_brands(args.db))
    shops = deal_shops(pages, promos)
    files["deals.html"] = deals_page(shops, checked, today)
    files["index.html"] = home_page(pages, counts, checked, offers_strip(shops, today))
    files["shop.html"] = shop_page(pages, counts)
    files["for-brands.html"] = brands_page(counts)
    files["about.html"] = about_page()
    files["contact.html"] = contact_page()
    files["search.html"] = search_page()
    LOGOS.update(p.stem for p in (out / "logos").glob("*.webp"))
    makers = collect_brands(pages)
    files["brands.html"] = brand_directory(makers)
    files["brands.json"] = myshop_brands(makers, pages)
    files["promotions.json"] = myshop_promotions(promos)
    files["myshop.html"] = myshop_page()
    bdir = out / "brands"
    bdir.mkdir(exist_ok=True)
    for old in bdir.glob("*.html"):
        old.unlink()
    for name, m in makers.items():
        files[f"brands/{slug(name)}.html"] = brand_detail(name, m, checked)
    files["site.css"] = CSS
    files["site.js"] = JS
    files["products.json"] = search_index(pages)
    pdir = out / "p"
    pdir.mkdir(exist_ok=True)
    for old in pdir.glob("*.html"):
        old.unlink()
    for sections in pages.values():
        for cards in sections.values():
            for i, c in enumerate(cards):
                ring = cards[i + 1:] + cards[:i]
                related = ([r for r in ring if r.get("type") == c.get("type")] + [r for r in ring if r.get("type") != c.get("type")])[:4]
                files[f'p/{c["slug"]}.html'] = product_page(c, related, checked)
    for name, text in files.items():
        (out / name).write_text(text, encoding="utf-8")
    for key, n in counts.items():
        print(f"{PAGES[key]['file']}: {n} products")
    print(f"brands.html: {len(makers)} brands")
    status = [f"# Deals status ({today:%-d %B %Y})", "",
              f"{len(shops)} shops, {sum(len(s['cards']) for s in shops)} reduced products, {len(promos)} promotions.", "",
              "| Promotions shown by source | Count |", "|---|---:|"]
    raw = Path(args.feeds) / deals.AWIN_FILE
    if raw.exists():
        items = json.loads(raw.read_text(encoding="utf-8"))
        v = sum(1 for o in items if o.get("type") == "voucher")
        status[2:2] = [f"Awin returned {len(items)} active offers for joined programmes ({v} voucher codes).", ""]
    status += [f"| {src} | {n} |" for src, n in sorted(deals_per_source.items())] or ["| (none) | 0 |"]
    status += ["", "| Promotions skipped | Count |", "|---|---:|"]
    status += [f"| {r} | {n} |" for r, n in skipped.most_common()] or ["| (none) | 0 |"]
    status += ["", "| Shop | Promotion shown | Ends |", "|---|---|---|"]
    status += [f"| {p['shop']} | {p['title'].replace('|', '/')} | {p['ends'] or ''} |" for p in promos]
    status += [""] + [f"- {n}" for n in notes]
    (Path(__file__).resolve().parent / "deals_status.md").write_text("\n".join(status) + "\n", encoding="utf-8")
    print(f"deals.html: {len(shops)} shops, {sum(len(s['cards']) for s in shops)} reduced products, "
          f"{len(promos)} promotions ({sum(skipped.values())} skipped: "
          + (", ".join(f"{n} {r}" for r, n in skipped.most_common()) or "none") + ")")


if __name__ == "__main__":
    main()
