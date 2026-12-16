import asyncio
import io
import os
import re
import sys
import time
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

# WEISS SCHWARZ DISCORD BOT
# /prix opens a window to paste a simulator decklist, then answers with the Yuyutei prices
# Setup: pip install -r Discord_Bot/requirements.txt
#        copy .env.example to .env and paste the bot token in it
# Then run: python Discord_Bot/bot.py (Ctrl+C to stop)

FOLDER = Path(__file__).resolve().parent
sys.path.insert(0, str(FOLDER.parent / "Deck_Pricer_YYT"))

import deck_pricer

# ============================================
# CONFIG
# ============================================

CACHE_SECONDS = 6 * 60 * 60     # Yuyutei pages are kept 6 hours
REQUEST_DELAY = 1               # seconds between two Yuyutei pages
MAX_CARDS = 100                 # a deck has 50 cards
MAX_SETS = 10                   # each set opens at least one page
TOP_CARDS = 5                   # most expensive cards shown in the message

CARD_CODE = re.compile(r"[A-Za-z0-9]+/[A-Za-z0-9+-]+")

# ============================================
# PRICING
# ============================================

class PageCache:
    """
    Keep the Yuyutei pages in memory, to avoid opening them for every deck.
    """

    def __init__(self):
        self.pages = {}

    def fetch(self, slug):

        if slug in self.pages:
            fetched_at, prices = self.pages[slug]

            if time.monotonic() - fetched_at < CACHE_SECONDS:
                return prices

        time.sleep(REQUEST_DELAY)
        prices = deck_pricer.fetch_price_map(slug)

        # Every mapped page has cards: an empty one is a blocked or changed page
        if not prices:
            raise RuntimeError("no card on the page")

        self.pages[slug] = (time.monotonic(), prices)

        return prices


def check_decklist(deck_counter):
    """
    Return an error message for the user, or None if the decklist is valid
    """

    if not deck_counter:
        return "La decklist est vide."

    invalid = [line for line in deck_counter if not CARD_CODE.fullmatch(line)]

    if invalid:
        example = discord.utils.escape_markdown(invalid[0][:80])
        return (
            f"{len(invalid)} ligne(s) ne sont pas des codes de carte, par exemple : {example}\n"
            "Il faut une decklist du simulateur : un code par ligne (comme `ALL/S127-001`), "
            "répété autant de fois que la carte est jouée."
        )

    if deck_counter.total() > MAX_CARDS:
        return f"La decklist a {deck_counter.total()} cartes, le maximum est {MAX_CARDS}."

    set_codes = deck_pricer.extract_set_codes(deck_counter)

    if len(set_codes) > MAX_SETS:
        return f"La decklist mélange {len(set_codes)} sets, le maximum est {MAX_SETS}."

    return None


def price_deck(deck_counter, cache):
    """
    Price a deck. Slow (it opens Yuyutei pages): run it in a thread.

    Returns the price map, the total, the set codes with missing cards because
    of a failed page, and the Excel file.
    """

    # Read every time, so a new mapping is used without restarting the bot
    set_mapping = deck_pricer.load_set_mapping(deck_pricer.SET_MAPPING_FILE)

    price_map, failed_sets = deck_pricer.build_price_map(deck_counter, set_mapping, cache.fetch)

    failed_sets = [
        set_code for set_code in failed_sets
        if any(f"/{set_code}-" in c and c not in price_map for c in deck_counter)
    ]

    total = deck_pricer.compute_total(deck_counter, price_map)

    excel = io.BytesIO()
    deck_pricer.export_xlsx(deck_counter, price_map, total, excel)
    excel.seek(0)

    return price_map, total, failed_sets, excel


# ============================================
# ANSWER
# ============================================

def format_yen(price):
    return f"{price:,} ¥".replace(",", " ")


def shorten(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


def build_embed(deck_counter, price_map, total, failed_sets):

    found = [c for c in deck_counter if c in price_map]
    missing = sorted(c for c in deck_counter if c not in price_map)

    found.sort(key=lambda c: price_map[c]["price"] * deck_counter[c], reverse=True)

    lines = []

    for card_code in found[:TOP_CARDS]:

        card = price_map[card_code]
        quantity = deck_counter[card_code]

        # Brackets would break the link
        name = shorten(card["name"], 60).replace("[", "(").replace("]", ")")
        name = discord.utils.escape_markdown(name)

        if card["url"]:
            name = f"[{name}]({card['url']})"

        lines.append(
            f"{quantity} × {name} `{card_code}` : "
            f"**{format_yen(card['price'] * quantity)}**"
        )

    embed = discord.Embed(
        title=f"Total : {format_yen(total)}",
        color=discord.Color.orange() if missing else discord.Color.green()
    )

    if lines:
        embed.description = "**Les plus chères**\n" + "\n".join(lines)

    if missing:
        embed.add_field(
            name=f"Introuvables, hors du total ({sum(deck_counter[c] for c in missing)} cartes)",
            value=shorten(", ".join(f"{deck_counter[c]} × {c}" for c in missing), 1024),
            inline=False
        )

    if failed_sets:
        embed.add_field(
            name="Total incomplet",
            value=f"Yuyutei n'a pas répondu pour : {', '.join(failed_sets)}. Réessaie plus tard.",
            inline=False
        )

    embed.set_footer(text=f"{deck_counter.total()} cartes • Prix Yuyutei, détail dans le fichier Excel")

    return embed


# ============================================
# DISCORD
# ============================================

class WeissBot(discord.Client):

    def __init__(self):
        # Slash commands do not need to read the messages
        super().__init__(
            intents=discord.Intents.default(),
            allowed_mentions=discord.AllowedMentions.none()
        )

        self.tree = app_commands.CommandTree(self)
        self.cache = PageCache()

        # One deck at a time, to keep the pauses between Yuyutei pages
        self.yuyutei_lock = asyncio.Lock()

    async def setup_hook(self):
        await self.tree.sync()

    async def on_ready(self):
        print(f"Connected as {self.user}. Press Ctrl+C to stop.")


class DecklistModal(discord.ui.Modal, title="Prix d'un deck"):

    decklist = discord.ui.Label(
        text="Decklist du simulateur",
        description="Un code de carte par ligne",
        component=discord.ui.TextInput(
            style=discord.TextStyle.paragraph,
            placeholder="ALL/S127-001\nALL/S127-001\nALL/S127-002",
            max_length=4000
        )
    )

    async def on_submit(self, interaction):

        deck_counter = deck_pricer.parse_decklist(self.decklist.component.value)
        error = check_decklist(deck_counter)

        if error:
            await interaction.response.send_message(error, ephemeral=True)
            return

        # Discord wants an answer within 3 seconds
        await interaction.response.defer(thinking=True)

        bot = interaction.client

        async with bot.yuyutei_lock:
            price_map, total, failed_sets, excel = await asyncio.to_thread(
                price_deck, deck_counter, bot.cache
            )

        await interaction.followup.send(
            embed=build_embed(deck_counter, price_map, total, failed_sets),
            file=discord.File(excel, "deck_prices.xlsx")
        )

    async def on_error(self, interaction, error):

        # Print the details in the terminal
        await super().on_error(interaction, error)

        message = "Une erreur est survenue pendant le calcul des prix."

        if interaction.response.is_done():
            await interaction.followup.send(message)
        else:
            await interaction.response.send_message(message, ephemeral=True)


@app_commands.command(name="prix", description="Calcule le prix d'un deck Weiss Schwarz sur Yuyutei")
async def prix(interaction: discord.Interaction):
    await interaction.response.send_modal(DecklistModal())


def main():

    load_dotenv(FOLDER / ".env")
    token = os.getenv("DISCORD_TOKEN", "").strip()

    if not token:
        print(f"[ERROR] No DISCORD_TOKEN in {FOLDER / '.env'} (see .env.example)")
        return

    bot = WeissBot()
    bot.tree.add_command(prix)

    try:
        bot.run(token, root_logger=True)
    except discord.LoginFailure:
        print("[ERROR] Discord refused the token: copy it again from the developer portal")


if __name__ == "__main__":
    main()
