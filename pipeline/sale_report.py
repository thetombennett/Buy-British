"""How many products carry a usable retailer-supplied was-price, feed by feed.

    python sale_report.py buybritish.db feeds/*.csv > sale_report.md

Reads the raw feeds (to see which reference-price fields each retailer fills in, and how many
values are dropped by the rules) and the built database (to count what would actually show:
listed products, in stock, with a was-price). It never reads the feed list or its key.
"""
import csv
import glob
import importlib.util
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from brands import brand_for

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("feed_import", HERE / "import.py")
imp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(imp)
csv.field_size_limit(10_000_000)


def feed_stats(path):
    st = Counter()
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fmt, read_row = imp.reader_for(reader.fieldnames or [], path)
        cols = set(reader.fieldnames or [])
        st["fields"] = ", ".join(c for c in ("sale_price", "product_price_old", "rrp_price", "saving", "savings_percent")
                                 if c in cols) or "none"
        name = ""
        for raw in reader:
            if any(v is None for v in raw.values()):
                continue
            st["rows"] += 1
            if fmt == "Google":
                regular = imp.parse_price(raw.get("price", ""))
                sale = imp.parse_price(raw["sale_price"]) if (raw.get("sale_price") or "").strip() else None
                if sale is not None:
                    st["ref_supplied"] += 1
                    if regular is None or sale >= regular:
                        st["not_lower"] += 1
                    elif not imp.sale_running(raw.get("sale_price_effective_date")):
                        st["sale_ended"] += 1
                    elif imp.reference_price(regular, sale) is None:
                        st["implausible"] += 1
                    else:
                        st["was_ok"] += 1
                name = raw.get("advertiser_name", name)
            else:
                price = imp.plain_price(raw.get("search_price")) if (raw.get("currency") or "GBP") == "GBP" else None
                old, rrp = imp.plain_price(raw.get("product_price_old")), imp.plain_price(raw.get("rrp_price"))
                if old is not None:
                    st["ref_supplied"] += 1
                    if price is None or old <= price:
                        st["not_lower"] += 1
                    elif imp.reference_price(old, price) is None:
                        st["implausible"] += 1
                    else:
                        st["was_ok"] += 1
                if rrp is not None:
                    st["rrp_supplied"] += 1
                    st["rrp_ok"] += imp.reference_price(rrp, price) is not None
                if imp.plain_price(raw.get("saving")) or imp.plain_price(raw.get("savings_percent")):
                    st["saving_filled"] += 1
                name = raw.get("merchant_name", name)
        st["format"], st["name"] = fmt, name
    return st


def listed_stats(db_path):
    """Per shop: listed in-stock products, and how many of them have a usable was-price / RRP."""
    db = sqlite3.connect(db_path)
    rows = db.execute("""
        SELECT m.awin_advertiser_id, m.legal_name, p.brand, p.normalized_title, o.availability, o.was_price_gbp, o.rrp_gbp
        FROM offer o JOIN product p ON p.id = o.product_id JOIN merchant m ON m.id = o.merchant_id
    """).fetchall()
    out = defaultdict(lambda: {"name": "", "products": set(), "was": set(), "rrp": set()})
    for mid, name, fb, title, avail, was, rrp in rows:
        if (avail or "") != "in_stock" or not brand_for(mid, fb, title):
            continue
        s = out[mid]
        s["name"] = name
        key = (fb, title)
        s["products"].add(key)
        if was:
            s["was"].add(key)
        if rrp:
            s["rrp"].add(key)
    return out


def main(db_path, feed_paths):
    feeds = {Path(p).stem: feed_stats(p) for p in feed_paths}
    listed = listed_stats(db_path)
    print("# Sale prices: what the feeds supply\n")
    print("A was-price counts only when the retailer supplies it, it is higher than the current price, and the "
          "saving is 90% or less. \"Listed\" means products on the site and in stock (one per product, not per size).\n")
    print("| Shop | Feed | Was-price fields in feed | Rows | Was-price supplied | Usable | Dropped: not higher | "
          "Dropped: >90% | Google sale ended | RRP usable | Listed in stock | Listed with was-price |")
    print("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    tot = Counter()
    for mid, st in sorted(feeds.items(), key=lambda kv: kv[1]["name"].lower()):
        ls = listed.get(mid, {"products": set(), "was": set(), "rrp": set()})
        print(f"| {st['name']} | {st['format']} | {st['fields']} | {st['rows']:,} | {st['ref_supplied']:,} | {st['was_ok']:,} | "
              f"{st['not_lower']:,} | {st['implausible']:,} | {st['sale_ended']:,} | {st['rrp_ok']:,} | "
              f"{len(ls['products']):,} | {len(ls['was']):,} |")
        for k in ("rows", "ref_supplied", "was_ok", "rrp_ok"):
            tot[k] += st[k]
        tot["listed"] += len(ls["products"])
        tot["listed_was"] += len(ls["was"])
    direct = {mid: s for mid, s in listed.items() if mid not in feeds}
    for mid, s in sorted(direct.items()):
        print(f"| {s['name']} | brand-direct shop | compare-at price where the shop gives one | | | | | | | | "
              f"{len(s['products']):,} | {len(s['was']):,} |")
        tot["listed"] += len(s["products"])
        tot["listed_was"] += len(s["was"])
    print(f"\n**Totals:** {tot['rows']:,} feed rows; {tot['ref_supplied']:,} with a was-price supplied, {tot['was_ok']:,} usable; "
          f"{tot['rrp_ok']:,} with a usable RRP. On the site: {tot['listed_was']:,} of {tot['listed']:,} listed in-stock "
          f"products would show a Sale badge.")


if __name__ == "__main__":
    main(sys.argv[1], sorted(p for a in sys.argv[2:] for p in glob.glob(a)))
