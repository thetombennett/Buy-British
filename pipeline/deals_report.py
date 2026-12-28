"""Temporary (deals branch): how many current deals each source supplies.
    python deals_report.py buybritish.db feeds > deals_report.md"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import build_site as site
import deals


def main(db, feeds):
    rows, _ = site.load(db)
    pages = site.group(rows)
    cards = {}
    for sections in pages.values():
        for cs in sections.values():
            for c in cs:
                cards.setdefault(c["slug"], c)
    feed, direct = Counter(), Counter()
    for c in cards.values():
        if c.get("was"):
            shop = c["b"].get("retailer") or c["b"]["name"]
            (direct if str(c["mid"]).startswith("direct:") else feed)[shop] += 1
    promos, skipped, per_source, notes = deals.collect_promotions(feeds)
    raw = Path(feeds) / deals.AWIN_FILE
    raw_items = json.loads(raw.read_text()) if raw.exists() else None

    print(f"# Current deals by source ({deals.uk_today():%-d %B %Y})\n")
    print(f"| Source | Current deals |\n|---|---:|")
    print(f"| 1. Product feeds: reduced products (retailer-supplied was-price) | {sum(feed.values())} |")
    print(f"| 2. Brand-direct shops: reduced products | {sum(direct.values())} |")
    print(f"| 3. Awin promotions (listed merchants, no codes, current) | {per_source.get('awin', 0) if raw_items is not None else 'needs AWIN_API_TOKEN'} |")
    manual = sum(v for k, v in per_source.items() if k != "awin")
    print(f"| 4. Manual entries (deals.json) | {manual} |\n")
    print("## 1. Product feeds, by shop\n\n| Shop | Reduced products |\n|---|---:|")
    for s, n in feed.most_common():
        print(f"| {s} | {n} |")
    print("\n## 2. Brand-direct shops\n\n| Shop | Reduced products |\n|---|---:|")
    for s in sorted({(b.get("retailer") or b["name"]) for k, b in deals.BRANDS.items()
                     if k.startswith("direct:") and b.get("listed") is not False}):
        print(f"| {s} | {direct.get(s, 0)} |")
    print("\n## 3. Awin promotions\n")
    if raw_items is None:
        print("Not downloaded yet: add the `AWIN_API_TOKEN` repository secret.\n")
    else:
        v = sum(1 for o in raw_items if o.get("type") == "voucher")
        print(f"Awin returned {len(raw_items)} active offers for joined programmes ({v} voucher codes, "
              f"{len(raw_items) - v} promotions).\n")
        by_shop = Counter(p["shop"] for p in promos if p["source"] == "awin")
        if by_shop:
            print("| Shop | Promotions shown |\n|---|---:|")
            for s, n in by_shop.most_common():
                print(f"| {s} | {n} |")
            print()
    if skipped:
        print("### Skipped\n\n| Reason | Count |\n|---|---:|")
        for r, n in skipped.most_common():
            print(f"| {r} | {n} |")
        print()
    if promos:
        print("### Promotions that would show\n\n| Shop | Offer | Ends | Source |\n|---|---|---|---|")
        for p in promos:
            print(f"| {p['shop']} | {p['title'].replace('|', '/')} | {p['ends'] or ''} | {p['source']} |")
        print()
    for n in notes:
        print(f"- {n}")


if __name__ == "__main__":
    main(*sys.argv[1:])
