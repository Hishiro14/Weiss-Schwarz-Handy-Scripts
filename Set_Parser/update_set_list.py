"""
WEISS SCHWARZ SET LIST UPDATER

Completes the "Weiß Schwarz Sets" workbook (sheets "Sets JP" and "Sets EN")
from the official sites:
  - adds the products that are missing
  - fills in empty set codes (W01, SE36...) and empty titles
  - fixes release dates stored as text or with day and month swapped
  - replaces links that are no longer those of the site (product pages get renamed)

The workbook of this folder ("Weiß Schwarz Sets.xlsx") is updated in place. Two
extra sheets are rewritten at each run: "Changements" (what was done) and
"À vérifier" (what was not certain enough to be filled in). A set code already in
the file is never replaced. Commit the workbook first if you want to compare.

How to run:
    pip install requests beautifulsoup4 openpyxl rapidfuzz
    python update_set_list.py

Close the workbook in Excel before running. To leave it untouched and write the
result to another file:
    python update_set_list.py --output "path/to/output.xlsx"
"""

import argparse
import json
import re
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from copy import copy
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import openpyxl
import requests
from bs4 import BeautifulSoup
from openpyxl.styles import Font
from rapidfuzz import fuzz

# ============================================
# CONFIG
# ============================================

JP_PRODUCTS = "https://ws-tcg.com/products/"
JP_API = "https://ws-tcg.com/manage/CardListUser"
EN_PRODUCTS = "https://en.ws-tcg.com/products/products-archive/"
EN_CARDLIST = "https://en.ws-tcg.com/cardlist/"

WORKBOOK = Path(__file__).resolve().parent / "Weiß Schwarz Sets.xlsx"
SHEETS = {"JP": "Sets JP", "EN": "Sets EN"}
CHANGES_SHEET = "Changements"
REVIEW_SHEET = "À vérifier"

CACHE_FILE = Path(__file__).resolve().parent / "cache" / "set_codes.json"

REQUEST_DELAY = 0.5       # seconds between two requests
FUZZY_THRESHOLD = 90      # minimum name similarity, out of 100
SAME_SET_DAYS = 200       # products sharing a code are released close together
CODE_ORDER_DAYS = 300     # codes are only roughly numbered in release order
DATE_FORMAT = "m/d/yyyy"

# Type written for new rows, using the labels already in the workbook
TYPE_LABELS = {
    "ブースターパック": "Booster",
    "Booster Pack": "Booster",
    "トライアルデッキ": "Trial deck",
    "Trial Deck": "Trial deck",
    "トライアルデッキ+(プラス)": "TD+",
    "エクストラブースター": "Extra booster",
    "プレミアムブースター": "Premium Booster",
}

# Category ids are the same on the JP API and in the EN card list
CATEGORY = {"booster": "1", "extra": "2", "trial": "3", "premium": "6"}


# ============================================
# HELPERS
# ============================================

def nfkc(text):
    return unicodedata.normalize("NFKC", text or "").strip()


# Product-type words that appear in some names but not in others
TYPE_WORDS = re.compile(
    r"^\[[A-Z+]+\]|^【(?:TD|EX|PB|BP)\+?】"
    r"|ブースターパック|トライアルデッキ\+?(\(プラス\))?"
    r"|エクストラブースター|プレミアムブースター"
    r"|\b(?:booster pack|trial deck\b\+?|premium booster|extra booster"
    r"|supply set|meister set|starter deck|power up sets? 2023)",
    re.IGNORECASE,
)


def name_key(text):
    """Name reduced to what identifies the set, for comparisons."""
    text = nfkc(text)
    while True:
        shorter = TYPE_WORDS.sub("", text).strip()
        if shorter == text:
            break
        text = shorter
    return re.sub(r"[\W_]+", "", text).lower()


def url_key(url):
    url = unquote(url or "").split("?")[0].split("#")[0]
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/").lower()


def parse_date(text):
    """Read a date as written on either site, or as text in the workbook."""
    text = nfkc(text)
    if "受注期間" in text:          # an order period, not a release date
        return None
    for pattern in (r"(\d{4})年(\d{1,2})月(\d{1,2})日", r"^\D*(\d{4})/(\d{1,2})/(\d{1,2})"):
        match = re.search(pattern, text)
        if match:
            return datetime(*map(int, match.groups()))
    for fmt in ("%B %d, %Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            pass
    return None


def type_group(label):
    """Reduce the many product type labels to a few families."""
    label = nfkc(label).lower()
    if "premium booster" in label or "プレミアムブースター" in label:
        return "premium"
    if "extra booster" in label or "エクストラブースター" in label:
        return "extra"
    if label.startswith(("trial", "td", "トライアル")):
        return "trial"
    if "booster" in label or "ブースター" in label:
        return "booster"
    return "other"


def is_swapped(a, b):
    """True if a and b are the same date with day and month inverted."""
    return a != b and (a.year, a.month, a.day) == (b.year, b.day, b.month)


def set_code(card_number):
    """'DD/WE17-01' -> 'WE17', 'FT/EN-S02-001' -> 'EN-S02', None for promo cards"""
    match = re.search(r"((?:EN-)?[SWX][A-Z]{0,2}\d{2,3})-[^-]+$", card_number)
    return match.group(1) if match else None


# ============================================
# WEB
# ============================================

class Web:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "Mozilla/5.0"
        self.cache = {"jp": {}, "en": {}}
        if CACHE_FILE.exists():
            self.cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))

    def save_cache(self):
        CACHE_FILE.parent.mkdir(exist_ok=True)
        CACHE_FILE.write_text(json.dumps(self.cache, indent=1), encoding="utf-8")

    def get(self, url, params=None, allow_404=False):
        for attempt in range(3):
            try:
                response = self.session.get(url, params=params, timeout=30)
                time.sleep(REQUEST_DELAY)
                if response.status_code == 404 and allow_404:
                    return None
                response.raise_for_status()
                return response
            except requests.RequestException:
                if attempt == 2:
                    raise
                time.sleep(3)

    def products(self, lang):
        """Every product of a site, from its paginated list."""
        if lang == "JP":
            base, item, fields = JP_PRODUCTS, "li.products__item", (
                ".products__name", ".products__catItem", ".products__salesdate")
        else:
            base, item, fields = EN_PRODUCTS, "li.c-product__item", (
                ".c-product__ttl", ".c-product__category", ".c-product_release-date")

        found, seen, page = [], set(), 1
        while True:
            url = base if page == 1 else f"{base}page/{page}/"
            response = self.get(url, allow_404=page > 1)
            items = []
            if response is not None:
                items = BeautifulSoup(response.content, "html.parser").select(item)
            if not items:
                break
            for block in items:
                name, kind, date = (
                    tag.get_text(" ", strip=True) if tag else ""
                    for tag in (block.select_one(css) for css in fields))
                link = block.find("a", href=True)
                product = {
                    "name": name, "type": kind, "raw_date": date,
                    "date": parse_date(date), "url": link["href"] if link else "",
                }
                key = (url_key(product["url"]), kind, name)
                if key not in seen:
                    seen.add(key)
                    found.append(product)
            print(f"  {lang} page {page}: {len(found)} products", end="\r")
            page += 1
        print()
        if not found:
            sys.exit(f"[ERROR] No product found on {base}: the page layout has "
                     "probably changed. Nothing was written.")
        return found

    def expansions(self, lang):
        """Every set of the official card list: id, name, category, titles."""
        if lang == "JP":
            data = self.get(f"{JP_API}/filter-options").json()
            titles = {str(t["id"]): t["name"] for t in data["sides"]}
            return [{
                "id": str(e["id"]), "name": e["name"], "category": str(e["category"]),
                "titles": [titles[i] for i in str(e["title_name"]).split(",") if i in titles],
            } for e in data["expansions"] if "PRカード" not in e["name"]]

        soup = BeautifulSoup(self.get(EN_CARDLIST).content, "html.parser")
        result = []
        for option in soup.select("#expansion option"):
            if option.get("value"):
                category = [c[9:] for c in option.get("class", []) if c.startswith("category-")]
                result.append({
                    "id": option["value"], "name": option.get_text(strip=True),
                    "category": category[0] if category else "", "titles": [],
                })
        return result

    def expansion_codes(self, lang, expansion_id):
        """Set codes of the first cards of an expansion: {'W141': 25}"""
        cache = self.cache[lang.lower()]
        if expansion_id not in cache:
            if lang == "JP":
                data = self.get(f"{JP_API}/searchJson", {"expansion": expansion_id}).json()
                numbers = [card["card_number"] for card in data["items"]]
            else:
                page = self.get(f"{EN_CARDLIST}searchresults/",
                                {"expansion_name": expansion_id}).text
                numbers = set(re.findall(r"\b[A-Za-z0-9]+/[A-Z0-9-]+-[A-Z]*\d+[A-Za-z]*\b", page))
            codes = Counter(filter(None, map(set_code, numbers)))
            if not codes:
                return {}       # not online yet: look again next time
            cache[expansion_id] = dict(codes)
        return cache[expansion_id]

    def image_code(self, url):
        """Set code read from card image names: .../gup_w141_t04tdsp.png -> W141"""
        if "ws-tcg.com/" not in url_key(url):
            return None
        try:
            page = self.get(url, allow_404=True)
        except requests.RequestException:
            return None
        if page is None:
            return None
        names = set(re.findall(
            r"/[a-z0-9]{1,6}[_-]([swx][a-z]?\d{2,3})[_-]([a-z]*\d+[a-z0-9_-]*)"
            r"\.(?:png|jpe?g|webp|gif)", page.text, re.IGNORECASE))
        counts = Counter(code.upper() for code, _ in names)
        if not counts:
            return None
        code, count = counts.most_common(1)[0]
        return code if count >= 3 and count >= 0.8 * sum(counts.values()) else None


# ============================================
# WORKBOOK
# ============================================

class Sheet:
    """One 'Sets' sheet, whatever the order of its columns."""

    def __init__(self, sheet, lang):
        self.sheet, self.lang = sheet, lang
        self.columns = {c.value: c.column for c in sheet[1] if c.value}
        missing = {"Set #", "Set", "Title", "Lang", "Release", "Type"} - set(self.columns)
        if missing:
            sys.exit(f"[ERROR] Sheet '{sheet.title}': missing columns {sorted(missing)}")
        self.rows = [self.read(r) for r in range(2, sheet.max_row + 1)
                     if self.cell(r, "Set").value]

    def cell(self, row, column):
        return self.sheet.cell(row, self.columns[column])

    def read(self, row):
        cell = self.cell(row, "Set")
        formula = re.match(r'=HYPERLINK\("([^"]*)"[,;]\s*"(.*)"\)$', str(cell.value))
        if formula:
            url, name = formula.group(1), formula.group(2).replace('""', '"')
        else:
            url, name = cell.hyperlink.target if cell.hyperlink else "", str(cell.value)
        release = self.cell(row, "Release").value
        return {
            "row": row, "name": name, "url": url or "",
            "code": str(self.cell(row, "Set #").value or "").strip(),
            "title": self.cell(row, "Title").value,
            "type": str(self.cell(row, "Type").value or ""),
            "date": release if isinstance(release, datetime) else parse_date(str(release or "")),
            "date_is_text": isinstance(release, str),
        }

    def append(self, product):
        source = self.rows[-1]["row"]
        row = source + 1
        for column in range(1, max(self.columns.values()) + 1):
            self.sheet.cell(row, column)._style = copy(self.sheet.cell(source, column)._style)
        name = product["name"]
        if self.lang == "EN":       # the sheet has the type in its own column
            name = re.sub(r"^(Booster Pack|Trial Deck\+?|Premium Booster|Extra Booster"
                          r"|Supply Set|Meister Set)\s+", "", name, flags=re.IGNORECASE)
        self.cell(row, "Set").value = name
        self.cell(row, "Set").hyperlink = product["url"]
        self.cell(row, "Set")._style = copy(self.sheet.cell(source, self.columns["Set"])._style)
        self.cell(row, "Lang").value = self.lang
        self.cell(row, "Release").value = product["date"]
        self.cell(row, "Release").number_format = DATE_FORMAT
        self.cell(row, "Type").value = new_type(product)
        self.rows.append(self.read(row))
        return self.rows[-1]


def new_type(product):
    kind = nfkc(product["type"])
    if kind == "Others":            # the EN site puts the real type in the name
        for label in ("Extra booster", "Premium Booster", "Meister set", "Premium Set",
                      "Chronicle Set", "Power-up"):
            if nfkc(product["name"]).lower().startswith(label.lower().replace("-", " ")):
                return label
    if re.match(r"trial deck\+", nfkc(product["name"]), re.IGNORECASE):
        return "TD+"
    return TYPE_LABELS.get(kind, product["type"])


# ============================================
# MATCHING
# ============================================

def pair_products(rows, products):
    """Link workbook rows to site products. Returns {row number: product}."""
    pairs, used = {}, set()

    # 1. Same link (a few pages hold both the booster and the trial deck)
    by_url = defaultdict(list)
    for index, product in enumerate(products):
        by_url[url_key(product["url"])].append(index)
    for row in rows:
        options = by_url.get(url_key(row["url"]), []) if row["url"] else []
        if len(options) > 1:
            options = [i for i in options
                       if type_group(products[i]["type"]) == type_group(row["type"])]
        if options:
            pairs[row["row"]] = products[options[0]]
            used.add(options[0])

    # 2. Similar name and same date, or same name and close date
    scores = []
    for row in rows:
        if row["row"] in pairs or not row["date"]:
            continue
        for index, product in enumerate(products):
            if index in used or not product["date"]:
                continue
            a, b = name_key(row["name"]), name_key(product["name"])
            same_type = type_group(row["type"]) == type_group(new_type(product))
            if product["date"] == row["date"] or is_swapped(product["date"], row["date"]):
                score = max(fuzz.ratio(a, b), fuzz.partial_ratio(a, b) - 5)
                accepted = score >= 75
            else:
                score = 60
                gap = abs((product["date"] - row["date"]).days)
                accepted = a == b and same_type and gap <= 120
            if accepted:
                scores.append((score + 10 * same_type, row["row"], index))
    for _, row_number, index in sorted(scores, key=lambda s: (-s[0], s[1], s[2])):
        if row_number not in pairs and index not in used:
            pairs[row_number] = products[index]
            used.add(index)

    unused = [p for i, p in enumerate(products) if i not in used]
    return pairs, unused


def fix_links(sheet, pairs, changed):
    """Replace the links that differ from the current product pages."""

    def replace(row, url):
        before, row["url"] = row["url"], url
        sheet.cell(row["row"], "Set").hyperlink = url
        changed(row, "Lien", before, url, "site officiel")

    # Products sharing one page on the site (Meister sets, one row per side...)
    siblings = defaultdict(list)
    for row in sheet.rows:
        if row["row"] in pairs:
            siblings[name_key(row["name"]), row["date"]].append(row)

    for row in sheet.rows:
        if row["row"] in pairs:
            url = pairs[row["row"]]["url"]
            if url and url_key(url) != url_key(row["url"]):
                replace(row, url)

    for row in sheet.rows:
        others = siblings.get((name_key(row["name"]), row["date"]), [])
        if row["row"] in pairs or not row["url"] or not others:
            continue
        kinds = (type_group(row["type"]), "booster")
        best = min(others, key=lambda o: next(
            (i for i, kind in enumerate(kinds) if type_group(o["type"]) == kind), 2))
        if url_key(best["url"]) != url_key(row["url"]):
            replace(row, best["url"])


class CodeFinder:
    def __init__(self, web, lang, expansions, rows):
        self.web, self.lang, self.rows = web, lang, rows
        self.by_name = defaultdict(list)
        for expansion in expansions:
            self.by_name[name_key(expansion["name"])].append(expansion)

    def candidates(self, row):
        key = name_key(row["name"])
        if not key:
            return [], ""
        found, source = self.by_name.get(key, []), "nom exact"
        if not found:
            digits = re.findall(r"\d+", key)
            near = [(fuzz.ratio(key, k), k) for k in self.by_name
                    if re.findall(r"\d+", k) == digits]
            score, best = max(near, default=(0, ""))
            if score >= FUZZY_THRESHOLD:
                found, source = self.by_name[best], "nom proche"
        category = CATEGORY.get(type_group(row["type"]))
        same_type = [e for e in found if e["category"] == category]
        return same_type or found, source

    def plausible(self, code, row):
        """
        Reject a code that does not fit the release date. Several products have
        the same name years apart; codes of one series are numbered in order.
        """
        match = re.fullmatch(r"([A-Z]+)(\d+)", code)
        if not match or not row["date"]:
            return True
        prefix, number = match.group(1), int(match.group(2))
        lower = upper = None
        for other in self.rows:
            if other["row"] == row["row"] or not other["date"]:
                continue
            known = re.fullmatch(r"([A-Z]+)(\d+)", other["code"])
            if not known or known.group(1) != prefix:
                continue
            value, gap = int(known.group(2)), (row["date"] - other["date"]).days
            if value == number:
                if abs(gap) <= SAME_SET_DAYS:
                    return True
                lower = upper = (number, None)
                break
            if value < number and (lower is None or value > lower[0]):
                lower = (value, gap)
            if value > number and (upper is None or value < upper[0]):
                upper = (value, gap)
        if lower and lower[1] is None:
            return False
        if self.lang == "EN":       # EN sets are not released in code order
            return True
        return not (lower and lower[1] < -CODE_ORDER_DAYS) \
            and not (upper and upper[1] > CODE_ORDER_DAYS)

    def find(self, row, use_images=True):
        """Returns (code or None, source, candidate codes)."""
        expansions, source = self.candidates(row)
        codes = set()
        for expansion in expansions:
            counts = self.web.expansion_codes(self.lang, expansion["id"])
            total = sum(counts.values())
            main = [c for c, n in counts.items() if n >= 0.6 * total]
            codes.update(main or counts)
        fitting = {c for c in codes if self.plausible(c, row)}
        if len(fitting) == 1:
            return fitting.pop(), f"liste de cartes ({source})", codes

        image = self.web.image_code(row["url"]) if use_images and row["url"] else None
        if image and self.plausible(image, row) and (not fitting or image in fitting):
            return image, "images de la fiche produit", codes | {image}
        return None, "", codes | ({image} if image else set())

    def title(self, row):
        titles = {tuple(e["titles"]) for e in self.candidates(row)[0]}
        if len(titles) == 1:
            only = titles.pop()
            if len(only) == 1:
                return only[0]
        return None


# ============================================
# UPDATE
# ============================================

def update_sheet(sheet, products, expansions, web, changes, review):
    lang = sheet.lang

    def changed(row, field, before, after, source):
        changes.append([sheet.sheet.title, row["row"], row["name"], field, before, after, source])

    def to_review(row, reason, details="", url=""):
        review.append([sheet.sheet.title, row.get("row", ""), row["name"], row["type"],
                       row["date"], reason, details, url or row.get("url", "")])

    pairs, unused = pair_products(sheet.rows, products)

    # Dates
    for row in sheet.rows:
        cell = sheet.cell(row["row"], "Release")
        before, product = cell.value, pairs.get(row["row"])
        official = product["date"] if product else None
        if row["date"] and official and is_swapped(row["date"], official):
            row["date"], reason = official, "jour et mois inversés"
        elif row["date_is_text"] and row["date"]:
            reason = "texte converti en date"
        else:
            reason = None
        if reason:
            cell.value, cell.number_format = row["date"], DATE_FORMAT
            shown = before.strftime("%Y-%m-%d") if isinstance(before, datetime) else before
            changed(row, "Release", shown, row["date"].strftime("%Y-%m-%d"), reason)
        if official and row["date"] != official:
            to_review(row, "Date différente sur le site",
                      f"site : {official:%Y-%m-%d}", product["url"])

    fix_links(sheet, pairs, changed)

    # New products
    ignored = 0
    for product in sorted(unused, key=lambda p: p["date"] or datetime.max):
        # The JP site also lists a few English products, which belong to the EN sheet
        if lang == "JP" and (re.match(r"(Booster Pack|Trial Deck|StarterDeck)", product["name"])
                             or "english version" in product["name"].lower()):
            ignored += 1
        elif not product["date"]:
            to_review(product, "Produit non ajouté : date illisible", product["raw_date"])
        else:
            changed(sheet.append(product), "Ligne", "", "ajoutée", product["url"])

    # Codes and titles. A code found helps to check the next ones, hence the order.
    finder = CodeFinder(web, lang, expansions, sheet.rows)
    blank = [r for r in sheet.rows if not r["code"]]
    for count, row in enumerate(sorted(blank, key=lambda r: r["date"] or datetime.max), 1):
        print(f"  {lang} code {count}/{len(blank)}", end="\r")
        code, source, options = finder.find(row)
        if code:
            row["code"] = sheet.cell(row["row"], "Set #").value = code
            changed(row, "Set #", "", code, source)
        else:
            to_review(row, "Plusieurs codes possibles ou date incohérente" if options
                      else "Code introuvable", ", ".join(sorted(options)))
    if blank:
        print()

    # Codes already in the file are kept, but a disagreement is worth a look
    for row in sheet.rows:
        if row in blank:
            continue
        code = finder.find(row, use_images=False)[0]
        if code and code != row["code"]:
            to_review(row, "Code existant à contrôler", f"{row['code']} ou {code} ?")

    for row in sheet.rows:
        if not row["title"]:
            row["title"] = finder.title(row)
            if row["title"]:
                sheet.cell(row["row"], "Title").value = row["title"]
                changed(row, "Title", "", row["title"], "liste de cartes")

    if ignored:
        print(f"  {ignored} English products of the JP site ignored")


def titles_from_jp(jp, en, changes):
    """The Title column is in Japanese on both sheets: reuse it for the same code."""
    titles = defaultdict(set)
    for row in jp.rows + en.rows:
        if row["code"] and row["title"]:
            titles[row["code"]].add(row["title"])
    for row in en.rows:
        options = titles.get(row["code"], set())
        if not row["title"] and len(options) == 1:
            row["title"] = next(iter(options))
            en.cell(row["row"], "Title").value = row["title"]
            changes.append([en.sheet.title, row["row"], row["name"], "Title", "",
                            row["title"], "même code dans le classeur"])


def write_report(workbook, name, headers, rows, widths):
    if name in workbook.sheetnames:
        del workbook[name]
    sheet = workbook.create_sheet(name)
    sheet.append(headers)
    for row in rows:
        sheet.append(row)
    for cells in sheet.iter_rows():
        for cell in cells:
            cell.font = Font(name="Arial", size=10, bold=cell.row == 1)
            if isinstance(cell.value, datetime):
                cell.number_format = DATE_FORMAT
    for column, width in zip("ABCDEFGH", widths):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Update the Weiss Schwarz set list workbook.")
    parser.add_argument("workbook", type=Path, nargs="?", default=WORKBOOK,
                        help="workbook to complete (default: the one in this folder)")
    parser.add_argument("--output", type=Path, help="write the result here instead of updating the workbook")
    args = parser.parse_args()

    if not args.workbook.exists():
        sys.exit(f"[ERROR] Missing file: {args.workbook}")
    output = args.output or args.workbook
    if args.output and output.exists():
        sys.exit(f"[ERROR] This file already exists, choose another name: {output}")
    if output.exists():
        try:
            output.open("r+b").close()
        except PermissionError:
            sys.exit(f"[ERROR] Close this file in Excel, then run again: {output}")

    workbook = openpyxl.load_workbook(args.workbook)
    for name in SHEETS.values():
        if name not in workbook.sheetnames:
            sys.exit(f"[ERROR] Sheet '{name}' not found in {args.workbook}")

    web, changes, review, sheets = Web(), [], [], {}
    try:
        for lang, name in SHEETS.items():
            print(f"{name}...")
            sheets[lang] = Sheet(workbook[name], lang)
            update_sheet(sheets[lang], web.products(lang), web.expansions(lang),
                         web, changes, review)
    except requests.RequestException as error:
        sys.exit(f"\n[ERROR] Site unreachable, nothing was written: {error}")
    finally:
        web.save_cache()        # a rerun continues from here
    titles_from_jp(sheets["JP"], sheets["EN"], changes)

    write_report(workbook, CHANGES_SHEET,
                 ["Feuille", "Ligne", "Set", "Champ", "Avant", "Après", "Source"],
                 changes, [10, 7, 50, 10, 14, 34, 45])
    write_report(workbook, REVIEW_SHEET,
                 ["Feuille", "Ligne", "Set", "Type", "Release", "Raison", "Détails", "Lien"],
                 review, [10, 7, 50, 18, 11, 45, 25, 55])
    workbook.calculation.fullCalcOnLoad = True
    temporary = output.with_name(output.stem + ".tmp.xlsx")
    workbook.save(temporary)    # the workbook stays intact if saving fails
    try:
        temporary.replace(output)
    except PermissionError:
        sys.exit(f"[ERROR] {output.name} is open in Excel. The result is in: {temporary}")

    print("\n" + "=" * 50)
    for (sheet, field), count in sorted(Counter((c[0], c[3]) for c in changes).items()):
        print(f"{sheet:10} {field:10} {count} changes")
    print(f"To review  : {len(review)} (sheet '{REVIEW_SHEET}')")
    print(f"Written to : {output}")
    print("=" * 50)


if __name__ == "__main__":
    main()
