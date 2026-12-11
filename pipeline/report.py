"""Write pipeline/status.md: what the daily refresh found, and what still needs a medal rating.

    python report.py buybritish.db

It reads only the built database and brands.py, never the feed list or its key, so the
report is safe to commit to the public repo.
"""
import json
import sqlite3
import sys
from datetime import datetime, timezone

import brands
from brands import BRANDS, brand_for

# Every "<NAME>_NOT_LISTED" dict in brands.py holds feed brands that were checked and left out.
CHECKED_OUT = {}
for name in dir(brands):
    if name.endswith("_NOT_LISTED") and isinstance(getattr(brands, name), dict):
        CHECKED_OUT.update(getattr(brands, name))
SOURCE = open(brands.__file__, encoding="utf-8").read()


def main(db_path, out_path):
    db = sqlite3.connect(db_path)
    rows = db.execute("""
        SELECT m.awin_advertiser_id, m.legal_name, p.brand, p.normalized_title, o.availability
        FROM offer o JOIN product p ON p.id = o.product_id JOIN merchant m ON m.id = o.merchant_id
    """).fetchall()
    shops = {}
    for awin_id, name, feed_brand, title, availability in rows:
        s = shops.setdefault(awin_id, {"name": name, "offers": 0, "in_stock": 0, "listed": 0, "unrated": {}})
        s["offers"] += 1
        s["in_stock"] += (availability or "") == "in_stock"
        if brand_for(awin_id, feed_brand, title):
            s["listed"] += 1
        elif "makers" in BRANDS.get(awin_id, {}):
            fb = feed_brand or "(no brand)"
            if fb not in BRANDS[awin_id]["makers"] and fb not in CHECKED_OUT:
                s["unrated"][fb] = s["unrated"].get(fb, 0) + 1
    checked = db.execute("SELECT MAX(last_seen_at) FROM offer").fetchone()[0] or ""

    new, retail, lines = [], [], []
    for awin_id, s in sorted(shops.items(), key=lambda kv: kv[1]["name"].lower()):
        if awin_id in BRANDS:
            status = "rated"
        elif f'"{awin_id}"' in SOURCE or f"'{awin_id}'" in SOURCE or f" {awin_id} " in SOURCE:
            status = "checked, not listed"
        else:
            status = "**NEW: needs a medal rating**"
            new.append(f"{s['name']} ({awin_id})")
        if s["unrated"]:
            retail.append((s["name"], awin_id, s["unrated"]))
        lines.append(f"| {s['name']} | {awin_id} | {s['offers']:,} | {s['in_stock']:,} | {s['listed']:,} | {status} |")

    out = [
        "# Daily feed refresh: status",
        "",
        f"Run at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC. Prices checked {checked[:16].replace('T', ' ')} UTC.",
        "",
        f"**New merchants needing a medal rating:** {', '.join(new) if new else 'none'}",
        "",
        "| Merchant | Awin ID | Offers | In stock | Listed | Status |",
        "|---|---|---:|---:|---:|---|",
        *lines,
    ]
    for awin_id in [a for a, s in shops.items() if f"{s['name']} ({a})" in new]:
        s = shops[awin_id]
        fb = db.execute("""SELECT coalesce(p.brand, '(no brand)'), count(*) FROM offer o JOIN product p ON p.id = o.product_id
                           JOIN merchant m ON m.id = o.merchant_id WHERE m.awin_advertiser_id = ? GROUP BY 1 ORDER BY 2 DESC LIMIT 25""",
                        (awin_id,)).fetchall()
        cats = db.execute("""SELECT coalesce(p.category_path, p.category_top, '(none)'), count(*) FROM offer o JOIN product p ON p.id = o.product_id
                             JOIN merchant m ON m.id = o.merchant_id WHERE m.awin_advertiser_id = ? GROUP BY 1 ORDER BY 2 DESC LIMIT 25""",
                          (awin_id,)).fetchall()
        sample = db.execute("""SELECT p.normalized_title, p.brand, o.item_price_gbp, o.availability FROM offer o JOIN product p ON p.id = o.product_id
                               JOIN merchant m ON m.id = o.merchant_id WHERE m.awin_advertiser_id = ? ORDER BY random() LIMIT 25""",
                            (awin_id,)).fetchall()
        out += ["", f"## New: {s['name']} ({awin_id})", "",
                "Feed brands: " + ", ".join(f"{b} ({n})" for b, n in fb), "",
                "Categories: " + ", ".join(f"{c} ({n})" for c, n in cats), "",
                "Sample products:", *[f"- {t} | {b} | £{p} | {a}" for t, b, p, a in sample]]
    for name, awin_id, unrated in retail:
        top = sorted(unrated.items(), key=lambda kv: -kv[1])
        out += ["", f"## {name} ({awin_id}): {len(top)} brands not yet rated, {sum(unrated.values()):,} offers", "",
                ", ".join(f"{b} ({n})" for b, n in top)]
    # Logos fetch_logos.py collected today: worth a look, as a guessed website can belong to another company.
    try:
        logos = json.load(open("logos.json", encoding="utf-8"))
        today = datetime.now(timezone.utc).date().isoformat()
        fresh = sorted(n for n, r in logos.items() if r.get("status") == "ok" and r.get("checked") == today)
        missing = sorted(n for n, r in logos.items() if r.get("status") != "ok")
        out += ["", f"## Brand logos: {sum(r.get('status') == 'ok' for r in logos.values())} collected", "",
                "**New today, check they are the right brand:** " + (", ".join(fresh) if fresh else "none"), "",
                "No logo found yet: " + (", ".join(missing) if missing else "none")]
    except FileNotFoundError:
        pass
    open(out_path, "w", encoding="utf-8").write("\n".join(out) + "\n")
    print(f"Status: {len(shops)} merchants, new needing a rating: {', '.join(new) if new else 'none'}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "status.md")
