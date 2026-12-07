"""Recettes des metiers de WoW Forever pour GoldMaster, depuis l'API officielle de Blizzard.

Lance une fois par jour par GitHub Actions (.github/workflows/recettes.yml), sans PC allume.
Lit dans l'espace statique de Forever (static-forever-<region>) :
  - chaque metier, ses paliers, et chaque recette : composants, objet fabrique, quantite ;
  - chaque objet-recette (plan, patron, formule...) : la recette qu'il apprend (son objet
    fabrique et ses composants), le niveau de metier demande, sa qualite et son prix d'achat.
Ecrit Recettes.lua, publie sur sa propre branche "recettes" (jamais en meme temps que les prix, qui
reecrivent la branche data), que le compagnon GoldMaster recopie dans l'addon GoldMaster_Data. On ne
republie que si les recettes ont change.

Les numeros des recettes de l'API ne sont PAS ceux du jeu (sorts) : GoldMaster relie les deux par
l'objet fabrique et les composants (la "signature" d'une recette), les memes des deux cotes.

Format de Recettes.lua (une ligne par recette, une par plan, champs separes par des virgules) :
  GoldMasterRecipes = { v = 1, at = <heure>, gen = "<empreinte>", region = "eu",
    profs = "<metier>=<nom>;...",
    recipes = "<recette>=<metier>,<objet fabrique>,<quantite min>,<quantite max>,<objet>:<n>/<objet>:<n>...;...",
    plans = "<objet-recette>=<recette>,<qualite 0-5>,<niveau de metier>,<prix d'achat>;...",
    client = "<version de Forever>",
    tiers = "<sort>=<niveau demande>,<jaune>,<gris>,<points>;...",
    spells = "<recette>=<sort>;..." }
  Un plan dont la recette n'a pas ete reliee garde <recette> = 0.
  client, tiers et spells viennent des tables du client du jeu (client.py, wago.tools) : les paliers de
  chaque recette (le vert est au milieu du jaune et du gris) et le numero de la recette dans le jeu.
  Si wago.tools ne repond pas, on garde ceux du fichier precedent.

Identifiants : secrets BLIZZARD_CLIENT_ID et BLIZZARD_CLIENT_SECRET. Python 3, bibliotheque standard.
"""
import base64
import concurrent.futures
import gzip
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import client

REGION = os.environ.get('REGION', 'eu').lower()
OUT = os.environ.get('OUT', 'out')
NS = 'static-forever-' + REGION
QUALITY = {'POOR': 0, 'COMMON': 1, 'UNCOMMON': 2, 'RARE': 3, 'EPIC': 4, 'LEGENDARY': 5}
RECIPE_CLASS = 9          # classe d'objet : recettes
SUBCLASSES = range(0, 13) # sous-classes (livre, travail du cuir, couture...) : une recherche chacune
WORKERS = 16              # requetes en parallele (l'API en accepte 100 par seconde) : quelques minutes au lieu d'une heure


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def token():
    auth = base64.b64encode(('%s:%s' % (os.environ['BLIZZARD_CLIENT_ID'], os.environ['BLIZZARD_CLIENT_SECRET'])).encode()).decode()
    req = urllib.request.Request('https://oauth.battle.net/token', data=b'grant_type=client_credentials',
                                 headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['access_token']


def get(path, tok, extra=None):
    """L'objet JSON, None pour un 404 ; reessaie sur 429 et 5xx."""
    q = {'namespace': NS, 'locale': 'fr_FR'}
    q.update(extra or {})
    url = 'https://%s.api.blizzard.com%s?%s' % (REGION, path, urllib.parse.urlencode(q))
    for attempt in range(5):
        req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + tok, 'Accept-Encoding': 'gzip'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except urllib.error.URLError:
            if attempt < 4:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    return None


def signature(item, reagents):
    """Ce qui relie une recette de l'API a celle du jeu : l'objet fabrique et ses composants."""
    parts = sorted('%d:%d' % (r[0], r[1]) for r in reagents)
    return '%d|%s' % (item or 0, '/'.join(parts))


def find_id(x):
    """Le numero d'objet, ou qu'il soit range : {id}, {item: {id}}, {reagent: {id}}, {item: {item: {id}}}..."""
    if isinstance(x, dict):
        if isinstance(x.get('id'), int):
            return x['id']
        for k in ('item', 'reagent'):
            if k in x:
                v = find_id(x[k])
                if v:
                    return v
    return None


def reagents_of(lst):
    out = []
    for r in lst or ():
        if not isinstance(r, dict):
            continue
        rid = find_id(r.get('reagent')) or find_id(r.get('item')) or find_id(r)
        n = r.get('quantity') or 0
        if rid and n:
            out.append((int(rid), int(n)))
    return out


def shape(x, depth=0):
    """La forme d'un objet JSON, sans son contenu (noms de champs et types) : pour le journal public."""
    if isinstance(x, dict):
        if depth > 2:
            return '{...}'
        return '{' + ', '.join('%s: %s' % (k, shape(v, depth + 1)) for k, v in sorted(x.items()) if k != '_links') + '}'
    if isinstance(x, list):
        return '[%s]' % (shape(x[0], depth + 1) if x else '')
    return type(x).__name__


def quantity(q):
    q = q or {}
    if 'value' in q:
        return int(q['value']), int(q['value'])
    lo = int(q.get('minimum') or 1)
    return lo, int(q.get('maximum') or lo)


def many(getter, tok, paths):
    """{chemin: objet JSON} des chemins donnes, lus en parallele."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        return dict(zip(paths, ex.map(lambda path: getter(path, tok), paths)))


def collect(tok, getter=get):
    profs, recipes, plans = {}, {}, {}
    idx = getter('/data/wow/profession/index', tok) or {}
    todo = []   # (metier, numero de recette)
    for p in idx.get('professions') or ():
        pid = p.get('id')
        detail = getter('/data/wow/profession/%d' % pid, tok) or {}
        profs[pid] = detail.get('name') or p.get('name') or ''
        for tier in detail.get('skill_tiers') or ():
            t = getter('/data/wow/profession/%d/skill-tier/%d' % (pid, tier['id']), tok) or {}
            for cat in t.get('categories') or ():
                for rec in cat.get('recipes') or ():
                    todo.append((pid, rec['id']))
    log('%d metier(s), %d recette(s) a lire' % (len(profs), len(todo)))
    got = many(getter, tok, ['/data/wow/recipe/%d' % rid for _, rid in todo])
    for pid, rid in todo:
        r = got.get('/data/wow/recipe/%d' % rid)
        if not r:
            continue
        item = (r.get('crafted_item') or {}).get('id') or 0
        lo, hi = quantity(r.get('crafted_quantity'))
        recipes[rid] = (pid, int(item), lo, hi, reagents_of(r.get('reagents')))
    log('%d recette(s) lue(s)' % len(recipes))
    bysig, byitem = {}, {}
    for rid, r in recipes.items():
        bysig.setdefault(signature(r[1], r[4]), rid)
        byitem.setdefault(r[1], []).append(rid)
    # les objets-recettes : une recherche par sous-classe (une recherche s'arrete a 1000 resultats)
    seen = set()
    for sub in SUBCLASSES:
        page = 1
        while True:
            s = getter('/data/wow/search/item', tok, {'item_class.id': str(RECIPE_CLASS), 'item_subclass.id': str(sub),
                                                     '_pageSize': '100', '_page': str(page), 'orderby': 'id'}) or {}
            for res in s.get('results') or ():
                iid = ((res.get('data') or {}).get('id'))
                if iid:
                    seen.add(int(iid))
            if page >= (s.get('pageCount') or 1):
                break
            page += 1
    items = many(getter, tok, ['/data/wow/item/%d' % iid for iid in sorted(seen)])
    shown = False
    for iid in sorted(seen):
        it = items.get('/data/wow/item/%d' % iid)
        if not it:
            continue
        pv = it.get('preview_item') or {}
        rec = pv.get('recipe') or {}
        if not rec:
            continue          # un objet de la classe recette qui n'apprend rien (livre, etc.)
        if not shown:
            log('forme de la recette d\'un plan : %s' % shape(rec))
            shown = True
        item = find_id(rec.get('item')) or 0
        rid = bysig.get(signature(item, reagents_of(rec.get('reagents'))))
        if not rid and len(byitem.get(item, ())) == 1:
            rid = byitem[item][0]   # l'objet fabrique suffit quand une seule recette le fabrique
        rid = rid or 0
        skill = (((pv.get('requirements') or {}).get('skill') or {}).get('level')) or 0
        q = QUALITY.get(((it.get('quality') or {}).get('type')) or '', 1)
        plans[iid] = (rid, q, int(skill), int(it.get('purchase_price') or 0))
    log('%d objet(s)-recette, %d relie(s) a leur recette' % (len(plans), sum(1 for p in plans.values() if p[0])))
    return profs, recipes, plans


def lua_text(profs, recipes, plans, at, cl=None):
    def esc(s):
        return s.replace('\\', '\\\\').replace('"', '\\"').replace(';', ',').replace('=', '-')
    p = ';'.join('%d=%s' % (k, esc(v)) for k, v in sorted(profs.items()))
    r = ';'.join('%d=%d,%d,%d,%d,%s' % (k, v[0], v[1], v[2], v[3], '/'.join('%d:%d' % x for x in v[4]))
                 for k, v in sorted(recipes.items()))
    pl = ';'.join('%d=%d,%d,%d,%d' % (k, v[0], v[1], v[2], v[3]) for k, v in sorted(plans.items()))
    extra = ''
    if cl:
        build, tiers, spells = cl
        t = ';'.join('%d=%d,%d,%d,%d' % ((k,) + tuple(v)) for k, v in sorted(tiers.items()))
        sp = ';'.join('%d=%d' % kv for kv in sorted(spells.items()))
        extra = ',\nclient = "%s",\ntiers = "%s",\nspells = "%s"' % (build, t, sp)
    gen = hashlib.sha256((p + '#' + r + '#' + pl + extra).encode()).hexdigest()[:16]
    body = ('-- Recettes des metiers de WoW Forever, depuis l\'API Blizzard (goldmaster-prix). Ne pas modifier.\n'
            'GoldMasterRecipes = { v = 1, at = %d, gen = "%s", region = "%s",\nprofs = "%s",\nrecipes = "%s",\nplans = "%s"%s }\n'
            % (at, gen, REGION, p, r, pl, extra))
    return body, gen


def old_client(text):
    """client, tiers et spells du fichier precedent (wago.tools injoignable) ; None s'il n'en a pas."""
    m = {k: re.search(r'\n%s = "([^"]*)"' % k, text) for k in ('client', 'tiers', 'spells')}
    if not all(m.values()):
        return None
    tiers = {int(a): tuple(map(int, b.split(','))) for a, b in re.findall(r'(\d+)=([\d,]+)', m['tiers'].group(1))}
    spells = {int(a): int(b) for a, b in re.findall(r'(\d+)=(\d+)', m['spells'].group(1))}
    return m['client'].group(1), tiers, spells


def main():
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, 'Recettes.lua')
    tok = token()
    profs, recipes, plans = collect(tok)
    if not recipes:
        log('aucune recette lue : rien n\'est ecrit')
        sys.exit(1)
    old = ''
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            old = f.read()
    try:
        cl = client.collect(recipes, set(profs))
        log('client %s : %d paliers, %d recette(s) reliee(s) a leur sort' % (cl[0], len(cl[1]), len(cl[2])))
    except Exception as e:   # wago.tools injoignable : les donnees du fichier precedent
        cl = old_client(old)
        log('tables du client injoignables (%s) : %s' % (e, 'on garde les precedentes' if cl else 'publie sans'))
    body, gen = lua_text(profs, recipes, plans, int(time.time()), cl)
    changed = ('gen = "%s"' % gen) not in old
    if changed:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(body)
    log('%d metier(s), %d recette(s), %d plan(s) ; %s' % (len(profs), len(recipes), len(plans),
                                                           'nouvelles recettes' if changed else 'rien de nouveau'))
    gh = os.environ.get('GITHUB_OUTPUT')
    if gh:
        with open(gh, 'a') as f:
            f.write('changed=%d\n' % (1 if changed else 0))


if __name__ == '__main__':
    main()
