import re
import os

# WEISS SCHWARZ ENCORE DECKS TO SIMULATOR DECKLIST
# Export a decklist from Encore decks, copy paste it in encore_decks.txt file and save
# Then just run the script and copy paste the result in decklist_sim.file to your sim

def convert_encore_to_simulator(input_file, output_file):

    total_cards = 0

    output = []

    with open(input_file, "r") as infile:
        #  open(output_file, "w") as outfile:

        if os.path.getsize(input_file) == 0:
            print(f"Erreur : le fichier '{input_file}' est vide.")
            return

        print(f"Opened the file...")

        for line in infile:
            line = line.strip()

            if not line:
                continue

            # Cherche :
            # CODE   QUANTITE   NOM
            match = re.match(r"^(\S+)\s+(\d+)\s+.*$", line)

            if not match:
                # Ignore les titres (Characters, Events, etc.)
                continue

            card_code = match.group(1)
            quantity = int(match.group(2))

            for _ in range(quantity):
                output.append(card_code)
                total_cards += 1

    # Export decklist
    with open(output_file, "w") as file:
        file.write("\n".join(output))

    print(f"Conversion terminée !")
    print(f"{total_cards} cartes exportées.")
    print(f"Fichier créé : {output_file}")

    if total_cards != 50:
        print("⚠ Attention : un deck Weiss Schwarz devrait contenir 50 cartes.")


if __name__ == "__main__":
    input_file = "EncoreDecks_to_Sim/encore_decks.txt"
    output_file = "EncoreDecks_to_Sim/decklist_sim.txt"

    convert_encore_to_simulator(input_file, output_file)