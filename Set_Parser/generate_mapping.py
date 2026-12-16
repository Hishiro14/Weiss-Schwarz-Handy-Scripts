"""
YUYUTEI MAPPING GENERATOR

Finds the Yuyutei page(s) of every set code of "Weiß Schwarz Sets.xlsx"
(sheet "Sets JP"). Titles are not compared: every Yuyutei set page is opened
once, and the set codes are read from the card numbers it lists (HOL/W91-001).

Output:
  - ../Deck_Pricer_YYT/set_mapping.json : set code -> Yuyutei pages (for the pricer)
  - unmatched_sets.txt                  : what could not be linked

How to run:
    pip install requests beautifulsoup4 openpyxl
    python generate_mapping.py              only opens the pages not seen yet
    python generate_mapping.py --refresh    opens every page again (about 15 min)
"""

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import openpyxl
import requests
from bs4 import BeautifulSoup

# ============================================
# CONFIG
# ============================================

FOLDER = Path(__file__).resolve().parent
WORKBOOK = FOLDER / "Weiß Schwarz Sets.xlsx"
SHEET = "Sets JP"
CACHE_FILE = FOLDER / "cache" / "yuyutei_pages.json"
OUTPUT_JSON = FOLDER.parent / "Deck_Pricer_YYT" / "set_mapping.json"
UNMATCHED_LOG = FOLDER / "unmatched_sets.txt"

SET_LIST_URL = "https://yuyu-tei.jp/top/ws"
PAGE_URL = "https://yuyu-tei.jp/sell/ws/s/"
HEADERS = {"User-Agent": "Mozilla/5.0"}
REQUEST_DELAY = 1.5     # seconds between two pages

# "HOL/W91-001SSP" -> "W91"
CARD_NUMBER = re.compile(r"^[A-Za-z0-9]+/([A-Z]+\d+)-")


# ============================================
# YUYUTEI
# ============================================

def get(session, url):
    for attempt in range(3):
        try:
            response = session.get(url, timeout=60)
            response.raise_for_status()
            return BeautifulSoup(response.content, "html.parser")
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(5)


def load_set_list(session):
    """Every set page offered in the search form: {slug: title}"""
    soup = get(session, SET_LIST_URL)
    pages = {}
    for box in soup.find_all("input", attrs={"name": "vers[]"}):
        label = soup.find("label", attrs={"for": box.get("id")})
        if box.get("value") and label:
            pages[box["value"]] = label.get_text(" ", strip=True)
    # Turn-marker cards have no set code
    return {slug: title for slug, title in pages.items() if not slug.startswith("marker")}


def read_set_codes(soup):
    """Set codes of the cards of a page, with the number of cards: {'W91': 356}"""
    codes = Counter()
    for block in soup.find_all("div", class_="card-product"):
        for span in block.find_all("span"):
            match = CARD_NUMBER.match(span.get_text(strip=True))
            if match:
                codes[match.group(1)] += 1
                break
    return dict(codes)


def scan_pages(refresh):
    """Open the set pages that are not in the cache. Returns {slug: {title, codes}}"""
    cache = {}
    if CACHE_FILE.exists() and not refresh:
        cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))

    session = requests.Session()
    session.headers.update(HEADERS)
    pages = load_set_list(session)
    if not pages:
        sys.exit("[ERROR] No set found on Yuyutei: the page layout has probably changed.")

    # An empty page may have been filled since the last run
    to_open = [slug for slug in pages if not cache.get(slug, {}).get("codes")]
    print(f"{len(pages)} Yuyutei pages, {len(to_open)} to open")

    CACHE_FILE.parent.mkdir(exist_ok=True)
    for count, slug in enumerate(to_open, 1):
        try:
            codes = read_set_codes(get(session, PAGE_URL + slug))
        except requests.RequestException as error:
            print(f"[WARNING] {slug}: {error}")
            continue
        cache[slug] = {"title": pages[slug], "codes": codes}
        CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[{count}/{len(to_open)}] {slug}: {codes}", flush=True)
        time.sleep(REQUEST_DELAY)

    return {slug: page for slug, page in cache.items() if slug in pages}


# ============================================
# WORKBOOK
# ============================================

def load_sets():
    """Set codes of the workbook, with their names: {'W91': ['...', ...]}"""
    rows = openpyxl.load_workbook(WORKBOOK, read_only=True)[SHEET].iter_rows(values_only=True)
    headers = next(rows)
    sets = {}
    for values in rows:
        row = dict(zip(headers, values))
        # A reprint can mix several sets: "W91 W104"
        for code in re.findall(r"[A-Z]+\d+", str(row["Set #"] or "")):
            names = sets.setdefault(code, [])
            if row["Set"] not in names:
                names.append(row["Set"])
    return sets


# ============================================
# MAIN
# ============================================

def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Link set codes to Yuyutei pages.")
    parser.add_argument("--refresh", action="store_true", help="open every page again")
    args = parser.parse_args()

    sets = load_sets()
    pages = scan_pages(args.refresh)

    by_code = {}
    for slug, page in pages.items():
        for code, count in page["codes"].items():
            by_code.setdefault(code, []).append((count, slug))

    mapping, missing = {}, []
    for code in sorted(sets, key=lambda c: (re.sub(r"\d", "", c), int(re.sub(r"\D", "", c)))):
        if code not in by_code:
            missing.append(code)
            continue
        # The page with the most cards of the set comes first
        slugs = [slug for _, slug in sorted(by_code[code], key=lambda p: (-p[0], p[1]))]
        mapping[code] = {"title": pages[slugs[0]]["title"], "slugs": slugs}

    OUTPUT_JSON.write_text(json.dumps(mapping, ensure_ascii=False, indent=4), encoding="utf-8")

    unknown = {code: found for code, found in by_code.items() if code not in sets}
    empty = [slug for slug, page in pages.items() if not page["codes"]]
    with open(UNMATCHED_LOG, "w", encoding="utf-8") as f:
        f.write(f"SETS OF THE WORKBOOK WITHOUT A YUYUTEI PAGE ({len(missing)})\n")
        for code in missing:
            f.write(f"{code} : {' / '.join(map(str, sets[code]))}\n")
        f.write(f"\nCODES SEEN ON YUYUTEI BUT NOT IN THE WORKBOOK ({len(unknown)})\n")
        for code, found in sorted(unknown.items()):
            f.write(f"{code} : {', '.join(f'{slug} ({count} cards)' for count, slug in found)}\n")
        f.write(f"\nYUYUTEI PAGES WITHOUT A SET CODE ({len(empty)})\n")
        for slug in empty:
            f.write(f"{slug} : {pages[slug]['title']}\n")

    print("\n" + "=" * 50)
    print(f"Sets in the workbook  : {len(sets)}")
    print(f"Linked to Yuyutei     : {len(mapping)}")
    print(f"Without a page        : {len(missing)}")
    print(f"Mapping               : {OUTPUT_JSON}")
    print(f"To check              : {UNMATCHED_LOG}")
    print("=" * 50)


if __name__ == "__main__":
    main()
