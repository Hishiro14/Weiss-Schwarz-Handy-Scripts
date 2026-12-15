import os
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

# WEISS SCHWARZ CONVERTOR FROM DECKLOG TO SIMULATOR LIST
#
# Utilisation :
# - Clique sur le bouton "Run" de VS Code (ou lance "python decklog_to_simu.py")
# - Le script te demande dans le terminal :
#     1) le site à cibler (jp ou en)
#     2) le code decklog (ex : 1003CC)
# - Copie ensuite le contenu de decklist_sim.txt dans ton simulateur

# Dossier dans lequel se trouve CE script, peu importe depuis où on le lance.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

BASE_URLS = {
    "jp": "https://decklog.bushiroad.com/view/",
    "en": "https://decklog-en.bushiroad.com/view/",
}


def ask_site():
    while True:
        choice = input("Site cible (jp / en) : ").strip().lower()
        if choice in BASE_URLS:
            return choice
        print("Réponse invalide, tape 'jp' ou 'en'.")


def ask_deck_code():
    while True:
        code = input("Code decklog (ex: 1003CC) : ").strip()
        if code:
            return code
        print("Le code ne peut pas être vide.")


def download_rendered_html(base_url, deck_code):
    url = base_url + deck_code

    debug_png_path = os.path.join(SCRIPT_DIR, "debug.png")
    debug_html_path = os.path.join(SCRIPT_DIR, "debug.html")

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
        page.screenshot(path=debug_png_path)
        print(f"Screenshot sauvegardé : {debug_png_path}")

        # Récupération du HTML
        html = page.content()

        # Sauvegarde HTML debug
        with open(debug_html_path, "w", encoding="utf-8") as f:
            f.write(html)

        print(f"HTML sauvegardé : {debug_html_path}")

        browser.close()

    return html


def extract_decklist(html_content, output_path=None):
    if output_path is None:
        output_path = os.path.join(SCRIPT_DIR, "decklist_sim.txt")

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
    site = ask_site()
    deck_code = ask_deck_code()
    base_url = BASE_URLS[site]

    print(f"Récupération du deck {deck_code} sur le site {site.upper()}...")

    html_content = download_rendered_html(base_url, deck_code)

    extract_decklist(html_content)


if __name__ == "__main__":
    main()
