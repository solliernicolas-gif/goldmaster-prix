# goldmaster-prix

Prix des hôtels des ventes de **WoW Forever** (Europe), collectés toutes les heures depuis l'API officielle de Blizzard pour l'addon **GoldMaster**.

**Ce dépôt est public** (les minutes de GitHub Actions sont illimitées pour un dépôt public) : il ne contient que le script de collecte et les prix. Jamais de données de recettes, jamais d'identifiant Blizzard.

## Les fichiers (branche `data`, réécrite à chaque passage)

| Fichier | Contenu |
|---|---|
| `Data-PvP.lua` | JcJ : HV Horde (113) et commune (116). Lu par GoldMaster sous le nom `GoldMasterData` |
| `state.json` | L'historique glissant (prix bas par jour, ventes, couverture, profil horaire), repris à chaque passage |
| `prev-113/116.json.gz` | Dernière photo complète des annonces, pour détecter les ventes |

Contenu de `Data-PvP.lua`, par HV : `items` (prix le plus bas et quantité par objet), `lows` (prix bas des **14 derniers jours**), `cov` (photos reçues par jour), `sales` (ventes détectées en croisant les photos), `depth` (les 6 prix les plus bas en vente des objets qui se vendent) `prof` (indice de prix par jour de la semaine et heure) et `act` (rythme des ventes par jour de la semaine et heure, en ventes par heure × 10).

Adresse lue par le compagnon : `https://raw.githubusercontent.com/<compte>/goldmaster-prix/data/Data-PvP.lua`

## Les versions de GoldMaster (branche `release`)

La branche `release` contient les versions de l'addon et de son compagnon, que les compagnons installés téléchargent tout seuls : `latest.json` et sa signature (`latest.json.sig`), le zip de l'addon, celui du compagnon, et le paquet d'installation (`GoldMaster-Installation-X.Y.Z.zip`). Un compagnon n'installe rien dont la signature ne correspond pas à sa clé publique. Publiée par `build/publish_release.py` du dépôt de l'addon.

## Mise en place (une seule fois)

1. Créer sur GitHub un dépôt **public** `goldmaster-prix` et y pousser `main`.
2. Settings > Environments > **New environment** `prix`, limité à la branche `main` (Deployment branches > Selected branches > `main`).
3. Dans cet environnement, ajouter les secrets `BLIZZARD_CLIENT_ID` et `BLIZZARD_CLIENT_SECRET` (ceux du client créé sur develop.battle.net). Ils ne vont dans aucun fichier.
4. Settings > Actions > General > Workflow permissions : **Read and write permissions**.
5. Onglet Actions > « Prix de l'HV » > **Run workflow**. La branche `data` apparaît après le premier passage réussi.

## Fonctionnement

- `.github/workflows/prix.yml` lance `fetch.py` toutes les heures à h32. Le `cron` de GitHub est « au mieux » : le workflow **se relance lui-même** (job `relais`), le `cron` ne sert que de filet.
- Un passage sans photo nouvelle ne publie rien. La branche `data` est remplacée à chaque fois (sans historique git) ; `state.json` garde les 14 jours.
- Un « keep-alive » empêche GitHub de couper la planification après 60 jours d'inactivité.
- Si la chaîne s'arrête : onglet Actions > Run workflow.

## Tests (hors ligne, avant chaque push)

```
python tests/test_fetch.py
python tests/test_ventes.py
```
