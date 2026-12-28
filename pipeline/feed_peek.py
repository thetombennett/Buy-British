"""Temporary (branch only): what one feed's brand and stock columns hold, to see why a shop lists nothing.
    python feed_peek.py 129207 > feed_peek.md"""
import csv, glob, sys
from collections import Counter
csv.field_size_limit(10**9)
for mid in sys.argv[1:]:
    for path in glob.glob(f"feeds/{mid}*.csv"):
        with open(path, newline="", encoding="utf-8", errors="replace") as f:
            rows = list(csv.DictReader(f))
        print(f"## {path}: {len(rows)} rows\n")
        for col in ("brand", "brand_name", "availability", "in_stock", "condition"):
            if rows and col in rows[0]:
                print(f"{col}: " + ", ".join(f"{v!r} ×{n}" for v, n in Counter(r[col] for r in rows).most_common(8)) + "\n")
