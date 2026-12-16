import requests
from bs4 import BeautifulSoup
from collections import Counter
import csv
import re
import json
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font

# WEISS SCHWARZ YUYUTEI DECK PRICER
# To run, copy paste a list from the simulator to decklist_to_price
# The Yuyutei pages are found with set_mapping.json (made by Set_Parser/generate_mapping.py)
# Then run the script, and open deck_prices.xlsx in Excel or Google Sheets (card names are links to Yuyutei)
# deck_prices.csv has the same content, without the links
# Dependencies: pip install requests beautifulsoup4 openpyxl

# ============================================
# CONFIG
# ============================================

BASE_URL = "https://yuyu-tei.jp/sell/ws/s/"

# The files are next to this script, wherever it is launched from
FOLDER = Path(__file__).resolve().parent
SET_MAPPING_FILE = FOLDER / "set_mapping.json"
DECKLIST_FILE = FOLDER / "decklist_to_price.txt"
OUTPUT_CSV = FOLDER / "deck_prices.csv"
OUTPUT_XLSX = FOLDER / "deck_prices.xlsx"

# ============================================
# HELPERS
# ============================================

def clean_price(price_text):
    """
    Convert price text like '80 円' into integer 80
    """
    numbers = re.sub(r"[^\d]", "", price_text)

    if numbers == "":
        return 0

    return int(numbers)


def parse_decklist(text):
    """
    Count the quantity of each card, from a text with one card code per line
    """
    lines = [line.strip() for line in text.splitlines()]

    # Remove empty lines
    lines = [line for line in lines if line]

    return Counter(lines)


def load_decklist(filepath):
    """
    Load decklist and count quantities
    """
    with open(filepath, "r", encoding="utf-8") as f:
        return parse_decklist(f.read())


# ============================================
# SCRAPER
# ============================================

def fetch_price_map(slug):
    """
    Scrape Yuyutei set page and build:
    
    {
        "ZLS/W93-014": {
            "name": "Card Name",
            "rarity": "RR",
            "url": "https://yuyu-tei.jp/sell/ws/card/zls/10014",
            "price": 80
        }
    }
    """

    url = BASE_URL + slug

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0 Safari/537.36"
        )
    }

    response = requests.get(url, headers=headers, timeout=60)

    response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    price_map = {}

    # Each card is inside a card-product block
    card_blocks = soup.find_all("div", class_="card-product")

    for block in card_blocks:

        # ----------------------------------------
        # CARD CODE
        # ----------------------------------------

        code_tag = block.find(
            "span",
            string=re.compile(r"[A-Za-z0-9]+\/[A-Z0-9\-]+")
        )

        if not code_tag:
            continue

        card_code = code_tag.get_text(strip=True)

        # ----------------------------------------
        # CARD NAME
        # ----------------------------------------

        name_tag = block.find("h4")

        card_name = (
            name_tag.get_text(strip=True)
            if name_tag
            else "UNKNOWN"
        )

        # ----------------------------------------
        # RARITY AND LINK
        # ----------------------------------------

        # The image description is "<card code> <rarity> <card name>"
        image_tag = block.find("img", class_="card")
        description = image_tag.get("alt", "").split() if image_tag else []
        rarity = description[1] if len(description) > 1 else ""

        link_tag = block.find("a", href=re.compile(r"/sell/ws/card/"))
        card_url = link_tag["href"] if link_tag else ""

        # ----------------------------------------
        # PRICE
        # ----------------------------------------

        price_tag = block.find("strong")

        if not price_tag:
            continue

        price = clean_price(price_tag.get_text())

        # ----------------------------------------
        # STORE
        # ----------------------------------------

        # Extra boosters list each card twice, normal and foil (ホロ), under
        # the same code: keep the cheapest
        if card_code in price_map and price_map[card_code]["price"] <= price:
            continue

        price_map[card_code] = {
            "name": card_name,
            "rarity": rarity,
            "url": card_url,
            "price": price
        }

    return price_map


# ============================================
# MAPPING AND EXTRACT
# ============================================

def load_set_mapping(filepath):
    """
    Load the set -> Yuyutei pages mapping.
    """

    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def extract_set_codes(deck_counter):
    """
    Extract all unique set codes from the deck.

    Example:
    OMS/S41-026 -> S41
    SBY/W77-003 -> W77
    PI/SE36-01  -> SE36
    """

    set_codes = set()

    for card_code in deck_counter.keys():

        match = re.search(r"/([A-Z]+\d+)-", card_code)

        if match:
            set_codes.add(match.group(1))

    return sorted(set_codes)


# ============================================
# PRICING
# ============================================

def build_price_map(deck_counter, set_mapping, fetch=fetch_price_map):
    """
    Fetch the Yuyutei pages needed for a deck.

    fetch can be replaced, to keep the pages in a cache for example.

    Returns the price map, and the set codes with a page that failed: their
    missing cards may exist on Yuyutei.
    """

    price_map = {}
    fetched = set()
    failed_sets = []

    for set_code in extract_set_codes(deck_counter):

        if set_code not in set_mapping:

            print(f"[ERROR] Unknown set: {set_code}")
            continue

        set_cards = [c for c in deck_counter if f"/{set_code}-" in c]

        # A set can be split over several pages (booster, trial deck...)
        for slug in set_mapping[set_code]["slugs"]:

            if slug in fetched or all(c in price_map for c in set_cards):
                continue

            fetched.add(slug)

            print(f"Fetching {set_code} ({slug})...")

            try:

                current_prices = fetch(slug)

                # Merge into global price map
                for card_code, card_data in current_prices.items():
                    price_map.setdefault(card_code, card_data)

                print(f"  -> {len(current_prices)} cards")

            except Exception as e:

                print(f"  -> ERROR: {e}")

                if set_code not in failed_sets:
                    failed_sets.append(set_code)

    return price_map, failed_sets


def compute_total(deck_counter, price_map):
    """
    Total price of the deck, without the cards that were not found
    """

    return sum(
        price_map[card_code]["price"] * quantity
        for card_code, quantity in deck_counter.items()
        if card_code in price_map
    )

# ============================================
# EXPORT
# ============================================

def export_csv(deck_counter, price_map, output_file):
    """
    Export deck valuation to CSV
    """

    total_deck_price = 0

    with open(output_file, "w", newline="", encoding="utf-8-sig") as csvfile:

        writer = csv.writer(csvfile)

        writer.writerow([
            "Card Code",
            "Card Name",
            "Rarity",
            "Quantity",
            "Unit Price (JPY)",
            "Subtotal (JPY)"
        ])

        for card_code, quantity in sorted(deck_counter.items()):

            if card_code not in price_map:

                print(f"[WARNING] Card not found: {card_code}")

                writer.writerow([
                    card_code,
                    "NOT FOUND",
                    "",
                    quantity,
                    "",
                    ""
                ])

                continue

            card_data = price_map[card_code]

            unit_price = card_data["price"]
            subtotal = unit_price * quantity

            total_deck_price += subtotal

            writer.writerow([
                card_code,
                card_data["name"],
                card_data["rarity"],
                quantity,
                unit_price,
                subtotal
            ])

        # Empty row
        writer.writerow([])

        # Grand total
        writer.writerow([
            "",
            "",
            "",
            "",
            "TOTAL",
            total_deck_price
        ])

    return total_deck_price


def export_xlsx(deck_counter, price_map, total, output_file):
    """
    Export deck valuation to Excel, with links on the card names.
    output_file is a path, or a file object opened in binary mode.

    These are real links, not HYPERLINK formulas: formulas depend on the
    language of Excel / Google Sheets.
    """

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Deck prices"

    sheet.append([
        "Card Code",
        "Card Name",
        "Rarity",
        "Quantity",
        "Unit Price (JPY)",
        "Subtotal (JPY)"
    ])

    for card_code, quantity in sorted(deck_counter.items()):

        if card_code not in price_map:
            sheet.append([card_code, "NOT FOUND", None, quantity])
            continue

        card_data = price_map[card_code]

        sheet.append([
            card_code,
            card_data["name"],
            card_data["rarity"],
            quantity,
            card_data["price"],
            card_data["price"] * quantity
        ])

        if card_data["url"]:
            name_cell = sheet.cell(sheet.max_row, 2)
            name_cell.hyperlink = card_data["url"]
            name_cell.font = Font(color="0563C1", underline="single")

    sheet.append([])
    sheet.append([None, None, None, None, "TOTAL", total])

    for cell in sheet[1] + sheet[sheet.max_row]:
        cell.font = Font(bold=True)

    for column, width in zip("ABCDEF", (16, 50, 8, 10, 16, 16)):
        sheet.column_dimensions[column].width = width

    sheet.freeze_panes = "A2"

    workbook.save(output_file)


# ============================================
# MAIN
# ============================================

def main():

    print("====================================")
    print("Weiss Schwarz Deck Price Calculator")
    print("====================================")
    print()

    # ----------------------------------------
    # Load deck
    # ----------------------------------------

    if not Path(DECKLIST_FILE).exists():
        print(f"[ERROR] Missing file: {DECKLIST_FILE}")
        return

    print("Loading decklist...")
    deck_counter = load_decklist(DECKLIST_FILE)

    print(f"Loaded {sum(deck_counter.values())} cards")
    print(f"Unique cards: {len(deck_counter)}")
    print()

    # ----------------------------------------
    # Fetch prices
    # ----------------------------------------

    print("Fetching prices from Yuyutei...")
    print("Loading set mapping...")
    set_mapping = load_set_mapping(SET_MAPPING_FILE)

    set_codes = extract_set_codes(deck_counter)

    print(f"Detected expansions: {', '.join(set_codes)}")
    print()

    price_map, _ = build_price_map(deck_counter, set_mapping)

    print()
    print(f"Fetched {len(price_map)} unique card prices.")

    # ----------------------------------------
    # Export
    # ----------------------------------------

    print("Generating CSV and Excel files...")

    try:

        total = export_csv(
            deck_counter,
            price_map,
            OUTPUT_CSV
        )

        export_xlsx(
            deck_counter,
            price_map,
            total,
            OUTPUT_XLSX
        )

    except PermissionError as e:

        print(f"[ERROR] Close this file, then run again: {e.filename}")
        return

    print()
    print("====================================")
    print(f"Deck Total: ¥{total:,}")
    print(f"CSV exported: {OUTPUT_CSV}")
    print(f"Excel exported: {OUTPUT_XLSX}")
    print("====================================")


if __name__ == "__main__":
    main()