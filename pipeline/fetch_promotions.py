"""Download current promotions from Awin's Offers API into feeds/awin_promotions.json.

    AWIN_API_TOKEN=... python fetch_promotions.py [feeds]

The token comes only from the AWIN_API_TOKEN environment variable (a GitHub secret in the daily
run). It is sent in the Authorization header, never in a URL, and never printed. Without it the
script does nothing and the Deals page simply has no Awin promotions. Filtering (listed merchants,
no voucher codes, dates) happens in deals.py; this saves what Awin returns for joined programmes.
"""
import json
import os
import sys
from pathlib import Path

import requests

PUBLISHER_ID = 3101875
URL = f"https://api.awin.com/publisher/{PUBLISHER_ID}/promotions"


def main(out_dir="feeds"):
    token = os.environ.get("AWIN_API_TOKEN", "").strip()
    out = Path(out_dir) / "awin_promotions.json"
    if not token:
        print("AWIN_API_TOKEN not set: skipping Awin promotions")
        return 0
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    items, page = [], 1
    while True:
        body = {"filters": {"membership": "joined", "status": "active", "type": "all", "regionCodes": ["GB"]},
                "pagination": {"page": page, "pageSize": 200}}
        try:
            r = requests.post(URL, headers=headers, json=body, timeout=60)
        except requests.RequestException as e:
            print(f"Awin promotions: request failed ({type(e).__name__}); skipping")
            return 0
        if r.status_code != 200:
            print(f"Awin promotions: HTTP {r.status_code}; skipping (check the AWIN_API_TOKEN secret)")
            return 0
        data = r.json()
        batch = data.get("data", data) if isinstance(data, dict) else data
        if not isinstance(batch, list):
            print(f"Awin promotions: unexpected response shape (keys: {sorted(data)[:8]}); skipping")
            return 0
        items += batch
        pg = data.get("pagination") or {} if isinstance(data, dict) else {}
        total = pg.get("total")
        if not batch or len(batch) < 200 or (total is not None and len(items) >= int(total)):
            break
        page += 1
        if page > 50:
            break
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    vouchers = sum(1 for o in items if o.get("type") == "voucher")
    print(f"Awin promotions: {len(items)} active for joined programmes ({vouchers} voucher codes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
