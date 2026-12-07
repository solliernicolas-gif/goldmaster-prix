"""Les tables du client Blizzard de WoW Forever, pour completer les recettes de l'API (recettes.py).

Le client du jeu (pas l'API) connait, pour chaque recette des metiers, son numero dans le jeu (son sort)
et ses paliers : niveau demande, passage au jaune et au gris (le vert est au milieu). wago.tools publie
ces tables pour chaque version de Forever (produit "wowf") :
  - SkillLineAbility : metier, sort, niveau demande, jaune, gris, points par fabrication ;
  - SpellEffect : l'objet fabrique par le sort (effet 24) ;
  - SpellReagents : ses composants.
Le lien recette de l'API -> sort du jeu se fait par la meme signature que GoldMaster (metier, objet
fabrique, composants), et seulement quand elle est unique des deux cotes : jamais de lien devine.

Donnees de Blizzard (le client du jeu), lues en lecture seule. Python 3, bibliotheque standard.
"""
import csv
import io
import json
import urllib.request

WAGO = 'https://wago.tools'
UA = {'User-Agent': 'Mozilla/5.0 (goldmaster-prix)'}
PRODUCT = 'wowf'   # WoW Forever


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=300) as r:
        return r.read()


def latest_build(getter=get):
    """La derniere version de Forever connue de wago.tools (1.60.1.xxxxx)."""
    return json.loads(getter(WAGO + '/api/builds'))[PRODUCT][0]['version']


def table(name, build, getter=get):
    text = getter('%s/db2/%s/csv?build=%s' % (WAGO, name, build)).decode('utf-8')
    return list(csv.DictReader(io.StringIO(text)))


def signature(item, reagents):
    return '%d|%s' % (item or 0, '/'.join('%d:%d' % r for r in sorted(reagents)))


def collect(recipes, profs, getter=get):
    """recipes : {recette de l'API: (metier, objet fabrique, min, max, [(composant, n)])} (recettes.py).
    Rend (version, tiers, spells) : tiers = {sort: (niveau demande, jaune, gris, points)} des metiers,
    spells = {recette de l'API: sort}."""
    build = latest_build(getter)
    line_of, tiers = {}, {}
    for r in table('SkillLineAbility', build, getter):
        line, spell = int(r['SkillLine']), int(r['Spell'])
        if line not in profs:
            continue
        line_of[spell] = line
        lo, hi = int(r['TrivialSkillLineRankLow']), int(r['TrivialSkillLineRankHigh'])
        if 0 < lo < hi:
            tiers[spell] = (int(r['MinSkillLineRank']), lo, hi, int(r['NumSkillUps']) or 1)
    made = {}
    for r in table('SpellEffect', build, getter):
        s = int(r['SpellID'])
        if s in line_of and r['Effect'] == '24' and int(r['EffectItemType']) > 0:
            made[s] = int(r['EffectItemType'])
    reag = {}
    for r in table('SpellReagents', build, getter):
        s = int(r['SpellID'])
        if s in line_of:
            reag[s] = [(int(r['Reagent_%d' % i]), int(r['ReagentCount_%d' % i]))
                       for i in range(8) if int(r['Reagent_%d' % i] or 0) > 0]
    by_sig = {}
    for s, line in line_of.items():
        by_sig.setdefault((line, signature(made.get(s, 0), reag.get(s, []))), []).append(s)
    api_sig = {}
    for rid, v in recipes.items():
        api_sig.setdefault((v[0], signature(v[1], v[4])), []).append(rid)
    spells = {}
    for key, rids in api_sig.items():
        cand = by_sig.get(key, [])
        if len(rids) == 1 and len(cand) == 1:
            spells[rids[0]] = cand[0]
    return build, tiers, spells
