from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import sys

# WEISS SCHWARZ CONVERTOR FROM DECKLOG TO SIMULATOR LIST
# To run, use "python Weiss-Schwarz-Handy-Scripts\Decklog_to_Sim_export\decklog_to_simu.py 43W6P" and replace with deck code
# Replace BASE_URL with https://decklog.bushiroad... for japanese and https://decklog-en.bushiroad... for english
# Run the script and copy paste from decklist_sim.txt to your sim

BASE_URL = "https://decklog-en.bushiroad.com/view/"


def download_rendered_html(deck_code):
    url = BASE_URL + deck_code

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=False
        )

        page = browser.new_page()

        print(f"Ouverture de {url}")

        # Attend que le réseau soit idle
        page.goto(url, wait_until="networkidle")

        print("Page chargée.")

        # Screenshot debug
        page.screenshot(path="Weiss-Schwarz-Handy-Scripts/Decklog_to_Sim_export/debug.png")
        print("Screenshot sauvegardé : debug.png")

        # Récupération du HTML
        html = page.content()

        # Sauvegarde HTML debug
        with open("Weiss-Schwarz-Handy-Scripts/Decklog_to_Sim_export/debug.html", "w", encoding="utf-8") as f:
            f.write(html)

        print("HTML sauvegardé : debug.html")

        browser.close()

    return html


def extract_decklist(html_content, output_path="Weiss-Schwarz-Handy-Scripts/Decklog_to_Sim_export/decklist_sim.txt"):
    soup = BeautifulSoup(html_content, "html.parser")

    output = []

    # DEBUG
    cards = soup.select("div.card-container.card-view")

    print(f"Nombre de cartes trouvées : {len(cards)}")

    # Si rien trouvé, on affiche un message plus utile
    if len(cards) == 0:
        print("\nDEBUG:")
        print("- Ouvre debug.html")
        print("- Cherche 'card-container'")
        print("- Cherche 'OVL/'")
        print("- Vérifie aussi debug.png")
        raise Exception(
            "Aucune carte trouvée dans le DOM."
        )

    for card in cards:
        img = card.select_one("img[title]")
        num_span = card.select_one("span.num")

        if not img or not num_span:
            continue

        title = img.get("title", "")

        # Exemple :
        # OVL/S99-027 : 気弱な階層守護者 マーレ
        if " : " not in title:
            continue

        card_id = title.split(" : ")[0].strip()

        try:
            quantity = int(num_span.text.strip())
        except ValueError:
            continue

        for _ in range(quantity):
            output.append(card_id)

    # Export decklist
    with open(output_path, "w") as file:
        file.write("\n".join(output))

    print(f"\nDecklist exportée : {output_path}")
    print(f"{len(output)} cartes exportées.")


def main():
    if len(sys.argv) < 2:
        print("Usage :")
        print("python decklog_to_simu.py <deck_code>")
        print("\nExemple :")
        print("python decklog_to_simu.py 4LZW3")
        sys.exit(1)

    deck_code = sys.argv[1]

    print(f"Récupération du deck {deck_code}...")

    html_content = download_rendered_html(deck_code)

    extract_decklist(html_content)


if __name__ == "__main__":
    main()