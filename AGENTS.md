# Agent Instructions

## Project

This repository contains standalone Python tools for Weiss Schwarz deck conversion, set mapping, Yuyutei pricing, and the Discord bot.

Use [CLAUDE.md](CLAUDE.md) for the full project conventions and domain decisions. Keep agent-specific guidance concise and link to that file instead of duplicating it.

## Working conventions

- Keep implementation comments, identifiers, and commits in English. Replies to the user should be in French.
- Prefer the existing module and script boundaries: `Deck_Pricer_YYT/deck_pricer.py` owns Yuyutei pricing logic, and `Discord_Bot/bot.py` reuses it.
- Preserve the simulator decklist format: one card code per line, with repeated lines representing quantity.
- Run scripts from the repository root unless a script explicitly documents another working directory.
- Preserve request delays and caches for Yuyutei and official Weiss Schwarz sites. Do not replace cache files or mappings as a cheap substitute for fixing a parsing change.
- The set workbook is reference data. Never silently replace an existing set code; uncertain replacements belong in `Set_Parser/Weiß Schwarz Sets.xlsx` under `À vérifier` or in the appropriate unmatched output.
- Keep Discord credentials only in `Discord_Bot/.env`. Never read, print, or commit the token.
- Do not delete or regenerate `Set_Parser/cache/`, `set_mapping.json`, or `deck_prices.*` unless the task explicitly requires it.

## Dependencies

The general scripts require `requests`, `beautifulsoup4`, `openpyxl`, and `rapidfuzz`.

Install the bot dependencies with:

```powershell
pip install -r Discord_Bot/requirements.txt
```

## Validation

There is no general automated test suite.

- For converters, run against the existing `decklist_sim.txt` fixtures or a small local copy of the input file.
- For set tools, use `python Set_Parser/update_set_list.py --output <other-file.xlsx>` before any in-place workbook update.
- For pricing or mapping changes, run the relevant script and verify the mixed-set decklists or existing mapping/cache outputs. Keep network requests limited.
