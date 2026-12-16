# Weiss Schwarz Handy Scripts

Petits scripts Python pour préparer et chiffrer des decks Weiss Schwarz.
Réponds en français. Le code, les commentaires et les commits sont en anglais.

## Outils

| Dossier | Rôle |
|---|---|
| `Decklog_to_Sim_export/` | Deck Decklog (JP ou EN) -> decklist du simulateur. Utilise Playwright, pose ses questions dans le terminal |
| `EncoreDecks_to_Sim/` | Export Encore Decks -> decklist du simulateur. À lancer depuis la racine du repo |
| `Deck_Pricer_YYT/` | Decklist du simulateur -> prix Yuyutei |
| `Discord_Bot/` | Bot Discord : `/prix` ouvre une fenêtre où coller une decklist, puis répond avec les prix Yuyutei |
| `Set_Parser/` | Liste des sets et lien entre codes de sets et pages Yuyutei |

Une decklist du simulateur contient un code de carte par ligne. Les doublons donnent la quantité.

## Commandes

Dépendances : `pip install requests beautifulsoup4 openpyxl rapidfuzz`

```powershell
# Chiffrer un deck : coller la liste dans Deck_Pricer_YYT/decklist_to_price.txt
python Deck_Pricer_YYT/deck_pricer.py

# Lancer le bot Discord (token dans Discord_Bot/.env, voir .env.example)
pip install -r Discord_Bot/requirements.txt
python Discord_Bot/bot.py

# Quand de nouveaux sets sortent, dans cet ordre
python Set_Parser/update_set_list.py
python Set_Parser/generate_mapping.py
```

- `update_set_list.py` modifie `Weiß Schwarz Sets.xlsx` directement. Pour tester, utiliser `--output <autre fichier>`.
- `generate_mapping.py` écrit `Deck_Pricer_YYT/set_mapping.json`. `--refresh` rouvre toutes les pages (environ 15 min).

## Décisions

**Codes de sets**
- Un set est identifié par la partie entre `/` et `-` : `PI/SE36-08` -> `SE36`. Le préfixe ne suffit pas, une licence a plusieurs sets.
- Le préfixe peut contenir des minuscules (`Kcl/W102`), et le code plusieurs lettres (`SE36`, `WE07`).

**Mapping Yuyutei**
- Les codes sont lus sur les cartes de chaque page Yuyutei. Ne pas revenir à une comparaison de titres : plus de la moitié des liens étaient faux.
- Un set peut avoir plusieurs pages (booster, trial decks...), d'où la liste `slugs`.
- Seul l'onglet « Sets JP » sert au mapping. « Sets EN » est un inventaire.

**Excel des sets**
- `Set_Parser/Weiß Schwarz Sets.xlsx` est la référence, relue et corrigée à la main. Ne jamais remplacer un code existant : le signaler dans « À vérifier ».
- Les réimpressions qui mélangent plusieurs sets sont volontairement ignorées (Chronicle Set EN, Cheering★Collection...). Leur code peut rester vide, ou en contenir plusieurs (`W91 W104`).
- Les codes des produits à venir restent vides jusqu'à la mise en ligne de leurs cartes.

**Prix**
- Dans les Extra Boosters, Yuyutei liste la version normale et la holo sous le même code : on garde la moins chère.
- Une carte introuvable reste dans l'export en `NOT FOUND`, hors du total, sans arrêter le script.
- Le fichier à ouvrir est `deck_prices.xlsx`. Pas de formule `HYPERLINK` dans le CSV : elle dépend de la langue d'Excel et de Google Sheets.

**Bot Discord**
- Le bot réutilise les fonctions de `deck_pricer.py` : la logique de prix reste dans ce fichier.
- Les pages Yuyutei sont gardées 6 h en mémoire, et un seul deck est calculé à la fois, pour limiter les requêtes.
- Une page en échec ou vide n'est pas gardée en cache, et le message signale que le total est incomplet.

## À savoir

- Le token Discord ne va que dans `Discord_Bot/.env`, ignoré par Git. Ne jamais l'afficher ni le committer.
- Garder `Set_Parser/cache/` versionné : il évite de rouvrir plus de 400 pages Yuyutei.
- Garder les pauses entre les requêtes vers Yuyutei et les sites officiels.
- Fermer les fichiers Excel avant de lancer un script qui les écrit.
- Il n'y a pas de tests automatiques. Pour vérifier le calculateur, utiliser les `decklist_sim.txt` des deux convertisseurs, qui mélangent plusieurs sets.
