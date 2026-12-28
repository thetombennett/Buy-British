"""Temporary: for each shop the deals rules treat as mixed, does its feed sell only brands we list?
    python shop_check.py feeds > shop_check.md"""
import csv, glob, sys
from collections import Counter
from brands import BRANDS
import deals
csv.field_size_limit(10**9)

def listed_names(b):
    if "makers" in b:
        return {fb for fb, m in b["makers"].items() if m.get("listed") is not False}
    return set(b.get("only_brands") or ())

print("| Shop | Key | Rows | Brands in feed | Rows from brands we list | Other brands (rows) |\n|---|---|---:|---:|---:|---|")
for key, b in BRANDS.items():
    if b.get("listed") is False or key.startswith("direct:") or not deals.mixed_shop(b):
        continue
    files = glob.glob(f"{sys.argv[1]}/{key}.csv")
    if not files:
        print(f"| {deals.shop_name(b)} | {key} | no feed | | | |")
        continue
    with open(files[0], newline="", encoding="utf-8", errors="replace") as f:
        rows = list(csv.DictReader(f))
    col = "brand_name" if rows and "brand_name" in rows[0] else "brand"
    c = Counter((r.get(col) or "").strip() for r in rows)
    names = listed_names(b)
    ok = sum(n for v, n in c.items() if (v in names) if names else True)
    if not names:  # no brand filter: everything in the feed is listed under this shop's medal
        ok = sum(c.values())
    others = [(v, n) for v, n in c.most_common() if names and v not in names]
    print(f"| {deals.shop_name(b)} | {key} | {len(rows)} | {len(c)} | {ok} | "
          + ", ".join(f"{v or '(blank)'} ({n})" for v, n in others[:8]) + (" …" if len(others) > 8 else "") + " |")
