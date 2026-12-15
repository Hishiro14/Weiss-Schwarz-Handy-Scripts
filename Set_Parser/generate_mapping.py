import csv
import json
import re
from rapidfuzz import process, fuzz

# ============================================
# CONFIG
# ============================================

CSV_FILE = "Weiß Schwarz Sets - Sheet1.csv"
YUYUTEI_JSON = "yuyutei_sets.json"

OUTPUT_JSON = "set_mapping.json"
UNMATCHED_LOG = "unmatched_sets.txt"

# Minimum similarity for fuzzy matching
FUZZY_THRESHOLD = 95

# ============================================
# HELPERS
# ============================================

def normalize(text: str) -> str:
    """
    Normalize titles before comparison.
    """

    text = text.strip()

    # Full-width -> half-width spaces
    text = text.replace("　", " ")

    # Collapse whitespace
    text = re.sub(r"\s+", " ", text)

    return text


# ============================================
# LOAD YUYUTEI JSON
# ============================================

print("Loading Yuyutei JSON...")

with open(YUYUTEI_JSON, "r", encoding="utf-8") as f:
    yuyutei_sets = json.load(f)

yuyutei_lookup = {}

duplicates = []

for entry in yuyutei_sets:

    title = normalize(entry["title"])

    if title in yuyutei_lookup:
        duplicates.append(title)

    yuyutei_lookup[title] = entry

if duplicates:
    print("WARNING: Duplicate titles detected in Yuyutei JSON:")
    for d in duplicates:
        print("   ", d)

print(f"Loaded {len(yuyutei_lookup)} Yuyutei sets.\n")

# ============================================
# PROCESS CSV
# ============================================

mapping = {}

matched_exact = 0
matched_fuzzy = 0
ignored = 0
total_rows = 0

unmatched = []

print("Processing CSV...\n")

with open(CSV_FILE, "r", encoding="utf-8-sig") as csvfile:

    reader = csv.DictReader(csvfile)

    for row in reader:

        total_rows += 1

        language = row["Lang"].strip()
        product = row["Type"].strip()

        # Ignore English
        if language == "EN":
            ignored += 1
            continue

        # Ignore Trial Decks
        if product in ("Trial Deck", "TD+"):
            ignored += 1
            continue

        code = row["Set #"].strip()
        title = normalize(row["Title"])

        # ----------------------------------------
        # Exact match
        # ----------------------------------------

        if title in yuyutei_lookup:

            mapping[code] = {
                "slug": yuyutei_lookup[title]["slug"],
                "title": title
            }

            matched_exact += 1

            print(f"[EXACT] {code:8} -> {yuyutei_lookup[title]['slug']}")

            continue

        # ----------------------------------------
        # Fuzzy match
        # ----------------------------------------

        result = process.extractOne(
            title,
            yuyutei_lookup.keys(),
            scorer=fuzz.ratio
        )

        if result:

            best_title, score, _ = result

            if score >= FUZZY_THRESHOLD:

                mapping[code] = {
                    "slug": yuyutei_lookup[best_title]["slug"],
                    "title": best_title
                }

                matched_fuzzy += 1

                print(
                    f"[FUZZY {score:3.0f}%] "
                    f"{code:8} "
                    f"{title}"
                    f" -> "
                    f"{best_title}"
                )

                continue

        # ----------------------------------------
        # No match
        # ----------------------------------------

        unmatched.append({
            "code": code,
            "title": title
        })

        print(f"[MISS ] {code:8} {title}")

# ============================================
# SAVE JSON
# ============================================

print("\nSaving mapping...")

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:

    json.dump(
        mapping,
        f,
        ensure_ascii=False,
        indent=4
    )

# ============================================
# SAVE UNMATCHED LOG
# ============================================

with open(UNMATCHED_LOG, "w", encoding="utf-8") as f:

    f.write("UNMATCHED SETS\n")
    f.write("=" * 80 + "\n\n")

    for item in unmatched:

        f.write(
            f"{item['code']} : {item['title']}\n"
        )

# ============================================
# SUMMARY
# ============================================

print("\n")
print("=" * 60)
print("SUMMARY")
print("=" * 60)

print(f"Total CSV rows      : {total_rows}")
print(f"Ignored             : {ignored}")
print(f"Exact matches       : {matched_exact}")
print(f"Fuzzy matches       : {matched_fuzzy}")
print(f"Unmatched           : {len(unmatched)}")

print()

print(f"Output JSON         : {OUTPUT_JSON}")
print(f"Missing set log     : {UNMATCHED_LOG}")

print("=" * 60)