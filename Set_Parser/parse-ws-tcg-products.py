import csv
import os
import re
from datetime import datetime
from pathlib import Path

from bs4 import BeautifulSoup

# ============================================================
# Configuration
# ============================================================

INPUT_FOLDER = r"ws-tcg-products"

OUTPUT_FILENAME = f"products_{datetime.today().strftime('%Y-%m-%d')}.csv"

# ============================================================
# Helpers
# ============================================================

DATE_PATTERN = re.compile(r"(\d{4})年(\d{1,2})月(\d{1,2})日")


def format_release_date(raw_date):
    """
    Converts:
        発売日：2023年12月22日（金）
    into:
        22/12/2023

    Returns:
        (formatted_date, datetime_object)
    """
    if not raw_date:
        return "NOT_FOUND", None

    match = DATE_PATTERN.search(raw_date)

    if not match:
        return "NOT_FOUND", None

    year, month, day = map(int, match.groups())

    dt = datetime(year, month, day)

    return dt.strftime("%d/%m/%Y"), dt


def build_hyperlink(title, url):
    if title == "NOT_FOUND" or url == "NOT_FOUND":
        return "NOT_FOUND"

    return f'=HYPERLINK("{url}","{title}")'


def get_text(element):
    if element:
        text = element.get_text(strip=True)
        return text if text else "NOT_FOUND"
    return "NOT_FOUND"


# ============================================================
# Parsing
# ============================================================

def parse_product(li):
    """
    Parses one <li class="products__item">
    """

    link_tag = li.find("a", class_="products__link")

    url = (
        link_tag.get("href", "NOT_FOUND")
        if link_tag
        else "NOT_FOUND"
    )

    title = get_text(li.find("p", class_="products__name"))

    category = get_text(li.find("li", class_="products__catItem"))

    release_text = get_text(li.find("p", class_="products__salesdate"))

    release, release_dt = format_release_date(release_text)

    if "NOT_FOUND" in (url, title, category, release):
        print(f"WARNING: Parsing issue for '{title}'")

    return {
        "sort_date": release_dt,
        "Set #": "",
        "Set": build_hyperlink(title, url),
        "Title": "",
        "Lang": "JP",
        "Release": release,
        "Type": category,
    }


def parse_html_file(filepath):
    """
    Returns all products found in one HTML file.
    """

    print(f"Reading: {filepath.name}")

    with open(filepath, "r", encoding="utf-8") as f:
        soup = BeautifulSoup(f, "html.parser")

    products = []

    for li in soup.find_all("li", class_="products__item"):
        products.append(parse_product(li))

    print(f"  -> {len(products)} products found")

    return products


# ============================================================
# CSV
# ============================================================

def write_csv(products, output_path):

    headers = [
        "Set #",
        "Set",
        "Title",
        "Lang",
        "Release",
        "Type",
    ]

    with open(
        output_path,
        "w",
        newline="",
        encoding="utf-8-sig",
    ) as csvfile:

        writer = csv.DictWriter(csvfile, fieldnames=headers)

        writer.writeheader()

        for product in products:

            row = {k: product[k] for k in headers}
            writer.writerow(row)


# ============================================================
# Main
# ============================================================

def main():

    folder = Path(INPUT_FOLDER)

    if not folder.exists():
        print(f"Folder does not exist:\n{folder}")
        return

    html_files = sorted(folder.glob("*.html"))

    if not html_files:
        print("No HTML files found.")
        return

    all_products = []

    for html_file in html_files:
        all_products.extend(parse_html_file(html_file))

    # Sort by release date.
    # Products with NOT_FOUND dates go at the end.
    all_products.sort(
        key=lambda p: (
            p["sort_date"] is None,
            p["sort_date"] or datetime.max,
        )
    )

    output_path = folder / OUTPUT_FILENAME

    write_csv(all_products, output_path)

    print()
    print("=" * 50)
    print(f"Finished!")
    print(f"Products exported : {len(all_products)}")
    print(f"CSV written to    : {output_path}")
    print("=" * 50)


if __name__ == "__main__":
    main()