from bs4 import BeautifulSoup
import json
from urllib.parse import urlparse

# ============================================
# CONFIG
# ============================================

HTML_FILE = "Yuyutei_set_list_extract.txt"
OUTPUT_JSON = "yuyutei_sets.json"

# ============================================
# PARSER
# ============================================

with open(HTML_FILE, "r", encoding="utf-8") as f:
    soup = BeautifulSoup(f, "html.parser")

sets = []

# Find every link to a Weiss Schwarz sell page
for a in soup.find_all("a", href=True):

    href = a["href"]

    # Ignore non-set links
    if "/sell/ws/s/" not in href:
        continue

    # ----------------------------------------
    # Extract slug
    # Example:
    # https://yuyu-tei.jp/sell/ws/s/sby4.0#release
    # -> sby4.0
    # ----------------------------------------

    slug = href.split("/sell/ws/s/")[1]
    slug = slug.split("#")[0]
    slug = slug.strip()

    # ----------------------------------------
    # Extract title
    # ----------------------------------------

    title = a.get_text(" ", strip=True)

    if title == "":
        continue

    sets.append({
        "slug": slug,
        "title": title
    })

# --------------------------------------------
# Remove duplicates
# --------------------------------------------

unique = {}

for s in sets:
    unique[s["slug"]] = s

sets = sorted(unique.values(), key=lambda x: x["title"])

# --------------------------------------------
# Save
# --------------------------------------------

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(
        sets,
        f,
        ensure_ascii=False,
        indent=4
    )

print(f"Found {len(sets)} Weiss Schwarz sets.")
print(f"Saved to {OUTPUT_JSON}")