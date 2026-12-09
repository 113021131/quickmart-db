"""Download the photos of the customer app (/app) from Pixabay, all at once.

The app shows a photo for every product, category and home banner that has one, and its
drawing for the rest. The photos are saved in static/img/photos/, so the app needs no
internet while you present it.

  1. Make a free account at pixabay.com, log in, open https://pixabay.com/api/docs/ and
     copy your key into .env (same folder as this file):   PIXABAY_API_KEY=...
  2. python fetch_photos.py                  downloads every photo that is still missing
     python fetch_photos.py product-30 banner-store
                                             downloads those again, after you change their
                                             "search" or "pick" in photo_search.json
     python fetch_photos.py --all            downloads every photo again

/app/photos shows all the photos with their search words, to spot the bad matches.
Pixabay photos are free to use (Pixabay Content License). Who took each one is kept in
static/img/photos/credits.json and listed on /app/photos.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
SEARCH_FILE = HERE / "photo_search.json"
PHOTO_DIR = HERE / "static" / "img" / "photos"
CREDITS_FILE = PHOTO_DIR / "credits.json"
API = "https://pixabay.com/api/"
AGENT = {"User-Agent": "QuickMart-class-demo/1.0"}
PAUSE = 0.7   # seconds between searches: Pixabay allows 100 a minute


def wanted():
    """Every photo the app can show, from photo_search.json: (key, kind, entry)."""
    search = json.loads(SEARCH_FILE.read_text(encoding="utf-8"))
    for b in search["banners"]:
        yield f"banner-{b['key']}", "banner", b
    for c in search["categories"]:
        yield f"category-{c['id']}", "category", c
    for p in search["products"]:
        yield f"product-{p['id']}", "product", p


def fetch(url):
    request = urllib.request.Request(url, headers=AGENT)
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def search(key, words, banner):
    """Pixabay's results for some words: photos only, safe search, most popular first."""
    query = {"key": key, "q": words[:100], "image_type": "photo", "safesearch": "true",
             "order": "popular", "per_page": 20, "lang": "en"}
    if banner:
        query["orientation"] = "horizontal"
    return json.loads(fetch(API + "?" + urllib.parse.urlencode(query)))["hits"]


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("keys", nargs="*", help="photos to download again, like product-30 or banner-store")
    parser.add_argument("--all", action="store_true", help="download every photo again")
    args = parser.parse_args()

    load_dotenv(HERE / ".env")
    api_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not api_key:
        sys.exit("No PIXABAY_API_KEY in webapp/.env. Copy your key from https://pixabay.com/api/docs/ "
                 "(log in first) and add the line PIXABAY_API_KEY=your-key to .env.")

    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    credits = json.loads(CREDITS_FILE.read_text(encoding="utf-8")) if CREDITS_FILE.exists() else {}
    known = {key for key, _, _ in wanted()}
    unknown = [k for k in args.keys if k not in known]
    if unknown:
        sys.exit(f"Not in photo_search.json: {', '.join(unknown)}")

    saved, missed = 0, []
    for key, kind, entry in wanted():
        again = args.all or key in args.keys
        if not again and (args.keys or key in credits and (PHOTO_DIR / credits[key]["file"]).exists()):
            continue
        pick = int(entry.get("pick", 0))
        try:
            hits = search(api_key, entry["search"], kind == "banner")
            time.sleep(PAUSE)
        except urllib.error.HTTPError as error:   # the message names the problem, never the key
            sys.exit(f"Pixabay said: {error.code} {error.read().decode(errors='replace')[:200]}")
        if len(hits) <= pick:
            missed.append(f"{key} ({entry['name']}): {len(hits)} results for \"{entry['search']}\"")
            continue
        hit = hits[pick]
        url = hit["largeImageURL"] if kind == "banner" else hit["webformatURL"]
        suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower() or ".jpg"
        for old in PHOTO_DIR.glob(f"{key}.*"):
            old.unlink()
        (PHOTO_DIR / f"{key}{suffix}").write_bytes(fetch(url))
        credits[key] = {
            "kind": kind, "name": entry["name"], "search": entry["search"], "pick": pick,
            "file": f"{key}{suffix}", "photographer": hit["user"], "page": hit["pageURL"],
            "tags": hit["tags"], "saved": int(time.time()),
        }
        CREDITS_FILE.write_text(json.dumps(credits, indent=1, ensure_ascii=False), encoding="utf-8")
        saved += 1
        print(f"saved {key:<14} {entry['name']:<28} \"{entry['search']}\" by {hit['user']}")

    print(f"\n{saved} photo(s) saved in static/img/photos/. Check them on /app/photos.")
    for line in missed:
        print("No photo for", line, "- change its search in photo_search.json")


if __name__ == "__main__":
    main()
