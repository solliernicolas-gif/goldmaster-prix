# goldmaster-prix : consignes pour Claude

Ce dépôt collecte toutes les heures, sans PC allumé (GitHub Actions), les prix de l'hôtel des ventes de WoW Forever (serveur JcJ) depuis l'API Blizzard, et les publie sur la branche `data` pour l'addon **GoldMaster** (dépôt privé `wow-addons` de nsollier). Réponds en français.

## Ce qui ne change pas sans décision de l'utilisateur
Protégé par `tests/test_fetch.py` et `tests/test_ventes.py` (à lancer à la main avant de pousser).
- Serveur JcJ (`RULESETS`), 2 HV : Horde (113) et commune (116).
- HV Alliance (110, `OTHERS`) : lue sans être suivie, publiée à part dans `others` (pas dans `houses`), seulement pour les objets vus à la commune : prix bas et quantité du moment, prix habituel, et depuis le 2026-12-12 (décision de l'utilisateur) ses prix bas par jour (`lows`), ses ventes (`sales`, même méthode que les HV suivies, `prev-110.json.gz`) et sa couverture (`cov`).
- 14 jours glissants (`KEEP_DAYS`) : GoldMaster est calibré dessus.
- Le workflow se relance lui-même (job `relais`) ; on ne supprime ni `relais`, ni `workflow_dispatch`, ni le `push` sur `fetch.py` / `prix.yml`.
- On ne publie que s'il y a une photo nouvelle ; `push --force` vers `data` (prix) et `recettes` (recettes) SEULEMENT, jamais vers `main`.
- Format de `Data-PvP.lua` lu par GoldMaster : en-tête `GoldMasterData = { v = 1, ...`, par HV `id`, `at`, `cov`, `items`, `lows`, `depth`, `prof`, `act`, `sales`. On peut ajouter des champs, jamais en retirer ni changer le sens d'un existant.

## Sécurité
- Le dépôt est **public** : rien d'autre que les scripts, leurs tests, les prix et les recettes **lues dans l'API officielle de Blizzard** (complétées par les tables du client du jeu, voir `client.py`) (`recettes.py`, `Recettes.lua` sur la branche `recettes`, décidé par l'utilisateur le 2026-12-02). Jamais de recettes venues d'une autre source (Ackis Recipe List, addons, sites : sans licence), jamais de nom de personnage.
- Les secrets `BLIZZARD_CLIENT_ID` et `BLIZZARD_CLIENT_SECRET` sont dans l'environnement GitHub `prix` ; ils ne sont jamais écrits, affichés ni envoyés, et c'est l'utilisateur qui les saisit.

## Méthode
- Ne jamais commiter ni pousser sans l'accord de l'utilisateur. Jamais de `push --force` sur `main`, ni `reset --hard`, `checkout -f`, `clean`.
- Après un push : regarder le passage dans l'onglet Actions (vert, branche `data` mise à jour).

## Recettes des métiers
- `recettes.py` (workflow `recettes.yml`, une fois par jour) lit dans l'espace `static-forever-<région>` les métiers, leurs recettes (composants, objet fabriqué, quantité) et les objets-recettes (recette apprise, niveau, qualité, prix d'achat), et publie `Recettes.lua` sur sa propre branche `recettes` (jamais sur `data`, que les prix réécrivent à chaque passage) seulement s'il a changé ; requêtes en parallèle (16). Les numéros de recette de l'API ne sont pas ceux du jeu : on relie par l'objet fabriqué et les composants. Tests : `tests/test_recettes.py`.
- `client.py` (appelé par `recettes.py`) ajoute à `Recettes.lua` les données du **client du jeu** de Forever, publiées par wago.tools (produit `wowf`, dernière version) : `client` (la version), `tiers` (paliers de chaque recette : niveau demandé, jaune, gris, points ; le vert est au milieu) et `spells` (recette de l'API -> numéro du jeu, par la même signature, seulement quand elle est unique des deux côtés). Ce sont des données Blizzard (tables `SkillLineAbility`, `SpellEffect`, `SpellReagents`), décidé par l'utilisateur le 2026-12-07. Si wago.tools ne répond pas, on garde celles du fichier précédent. Tests : `tests/test_client.py`.
