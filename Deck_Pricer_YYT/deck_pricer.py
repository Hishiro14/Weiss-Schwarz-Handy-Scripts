import requests
from bs4 import BeautifulSoup
from collections import Counter
import csv
import re
import json
from pathlib import Path

# WEISS SCHWARZ YUYUTEI DECK PRICER
# To run, copy paste a list from the simulator to decklist_to_price
# Replace the YUYUTEI_URL with the one for yours series
# Then run the script, and import the deck_prices.csv to a software that can read it (ex google sheets) 

# ============================================
# CONFIG
# ============================================

BASE_URL = "https://yuyu-tei.jp/sell/ws/s/"

SET_MAPPING_FILE = "Weiss-Schwarz-Handy-Scripts\Deck_Pricer_YYT\set_mapping.json"
DECKLIST_FILE = "Weiss-Schwarz-Handy-Scripts\Deck_Pricer_YYT\decklist_to_price.txt"
OUTPUT_CSV = "Weiss-Schwarz-Handy-Scripts\Deck_Pricer_YYT\deck_prices.csv"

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


def load_decklist(filepath):
    """
    Load decklist and count quantities
    """
    with open(filepath, "r", encoding="utf-8") as f:
        lines = [line.strip() for line in f.readlines()]

    # Remove empty lines
    lines = [line for line in lines if line]

    return Counter(lines)


# ============================================
# SCRAPER
# ============================================

def fetch_price_map(slug):
    """
    Scrape Yuyutei set page and build:
    
    {
        "ZLS/W93-014": {
            "name": "Card Name",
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

    response = requests.get(url, headers=headers)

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
            string=re.compile(r"[A-Z0-9]+\/[A-Z0-9\-]+")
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
        # PRICE
        # ----------------------------------------

        price_tag = block.find("strong")

        if not price_tag:
            continue

        price = clean_price(price_tag.get_text())

        # ----------------------------------------
        # STORE
        # ----------------------------------------

        price_map[card_code] = {
            "name": card_name,
            "price": price
        }

    return price_map


# ============================================
# MAPPING AND EXTRACT
# ============================================

def load_set_mapping(filepath):
    """
    Load the set -> slug mapping.
    """

    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)


def extract_set_codes(deck_counter):
    """
    Extract all unique set codes from the deck.

    Example:
    OMS/S41-026 -> S41
    SBY/W77-003 -> W77
    """

    set_codes = set()

    for card_code in deck_counter.keys():

        match = re.search(r"/([WS]\d+)-", card_code)

        if match:
            set_codes.add(match.group(1))

    return sorted(set_codes)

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
            "TOTAL",
            total_deck_price
        ])

    return total_deck_price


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

    price_map = {}

    for set_code in set_codes:

        if set_code not in set_mapping:

            print(f"[ERROR] Unknown set: {set_code}")
            continue

        slug = set_mapping[set_code]["slug"]

        print(f"Fetching {set_code} ({slug})...")

        try:

            current_prices = fetch_price_map(slug)

            # Merge into global price map
            price_map.update(current_prices)

            print(f"  -> {len(current_prices)} cards")

        except Exception as e:

            print(f"  -> ERROR: {e}")

    print()
    print(f"Fetched {len(price_map)} unique card prices.")

    # ----------------------------------------
    # Export
    # ----------------------------------------

    print("Generating CSV...")

    total = export_csv(
        deck_counter,
        price_map,
        OUTPUT_CSV
    )

    print()
    print("====================================")
    print(f"Deck Total: ¥{total:,}")
    print(f"CSV exported: {OUTPUT_CSV}")
    print("====================================")


if __name__ == "__main__":
    main()