"""Essai ponctuel : l'API Blizzard donne-t-elle les metiers et les recettes de WoW Forever ?

Lance a la main depuis l'onglet Actions (workflow "Essai recettes", bouton Run workflow).
Ne publie rien et n'ecrit aucun fichier. Le journal du passage est public (depot public) : il
n'affiche que des codes HTTP, des nombres et des NOMS DE CHAMPS, jamais le contenu d'une recette
(donnees sans licence : jamais dans ce depot ni dans ses journaux).

Identifiants : les secrets BLIZZARD_CLIENT_ID et BLIZZARD_CLIENT_SECRET de l'environnement "prix".
"""
import base64
import gzip
import json
import os
import urllib.error
import urllib.parse
import urllib.request

REGION = os.environ.get('REGION', 'eu').lower()
NAMESPACES = ['static-forever-' + REGION, 'static-classic1x-' + REGION, 'static-classic-' + REGION]
ITEM_CLOTH = 2589      # un objet ordinaire (etoffe)
ITEM_PLAN = 2598       # un objet-recette (patron)


def token():
    auth = base64.b64encode(('%s:%s' % (os.environ['BLIZZARD_CLIENT_ID'], os.environ['BLIZZARD_CLIENT_SECRET'])).encode()).decode()
    req = urllib.request.Request('https://oauth.battle.net/token', data=b'grant_type=client_credentials',
                                 headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['access_token']


def get(path, ns, tok):
    """(code HTTP, objet JSON ou None)"""
    url = 'https://%s.api.blizzard.com%s?%s' % (REGION, path, urllib.parse.urlencode({'namespace': ns, 'locale': 'fr_FR'}))
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + tok, 'Accept-Encoding': 'gzip'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                raw = gzip.decompress(raw)
            return r.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None


def keys(o):
    return sorted(o.keys()) if isinstance(o, dict) else type(o).__name__


def main():
    tok = token()
    for ns in NAMESPACES:
        print('=== espace', ns)
        code, idx = get('/data/wow/profession/index', ns, tok)
        profs = (idx or {}).get('professions') or []
        print('metiers : HTTP %s, %d metier(s)' % (code, len(profs)))
        if profs:
            pid = profs[0].get('id')
            code, p = get('/data/wow/profession/%s' % pid, ns, tok)
            tiers = (p or {}).get('skill_tiers') or []
            print('un metier : HTTP %s, champs %s, %d palier(s)' % (code, keys(p), len(tiers)))
            if tiers:
                code, t = get('/data/wow/profession/%s/skill-tier/%s' % (pid, tiers[0].get('id')), ns, tok)
                cats = (t or {}).get('categories') or []
                recipes = [r for c in cats for r in (c.get('recipes') or [])]
                print('un palier : HTTP %s, %d categorie(s), %d recette(s)' % (code, len(cats), len(recipes)))
                if recipes:
                    code, r = get('/data/wow/recipe/%s' % recipes[0].get('id'), ns, tok)
                    print('une recette : HTTP %s, champs %s' % (code, keys(r)))
                    if isinstance(r, dict):
                        print('  composants : %d, objet fabrique : %s, quantite : %s' % (
                            len(r.get('reagents') or []), 'oui' if r.get('crafted_item') else 'non',
                            'oui' if r.get('crafted_quantity') else 'non'))
        for label, iid in (('objet ordinaire', ITEM_CLOTH), ('objet-recette', ITEM_PLAN)):
            code, it = get('/data/wow/item/%d' % iid, ns, tok)
            print('%s : HTTP %s, champs %s' % (label, code, keys(it)))
            if isinstance(it, dict):
                pv = it.get('preview_item') or {}
                print('  qualite : %s, classe : %s, apercu : %s' % (
                    'oui' if it.get('quality') else 'non', 'oui' if it.get('item_class') else 'non', keys(pv)))
                if pv.get('recipe') or pv.get('spells'):
                    print('  l\'objet-recette dit quelle recette il apprend : oui')


if __name__ == '__main__':
    main()
