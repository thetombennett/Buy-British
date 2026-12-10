# BuyBritish data pipeline

Runs every morning as the "Daily feed refresh" GitHub Action (`.github/workflows/refresh.yml`):

1. `fetch_feeds.py --force` downloads every joined shop's product feed.
2. `import.py` builds `buybritish.db` from them.
3. `build_site.py` rebuilds the website pages in the repo root.
4. `report.py` writes `status.md`: every merchant, what's listed, and any new merchant or brand that still needs a medal rating.
5. `cloud_load.py` copies the listed catalogue, with medals, into the Supabase database the app reads.

Secrets (Settings > Secrets and variables > Actions):
- `AWIN_FEEDLIST_URL`: the contents of `awin_feedlist_url.txt` (contains the feed key).
- `SUPABASE_DB_PASSWORD`: the Supabase database password, exactly as typed (no encoding needed).

Medal ratings live in `brands.py`. Change them there and the next run updates both the site and the app.

To start a run without the GitHub website: `gh api repos/thetombennett/Buy-British/dispatches -f event_type=refresh`.

Sub-categories and types for the shop pages (Food, Clothing, Health & beauty, Home & garden, Outdoors, Cycling) are in `taxonomy.py`: each type is a list of keywords matched against the product name, tried in order. The same placement goes to the app database (`product.page`, `subcategory`, `type`, `tags`, `kids`, and the `shelf` table).
