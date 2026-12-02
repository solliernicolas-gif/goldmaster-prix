"""Essai ponctuel : comment relier les recettes de l'API Blizzard a celles du jeu (WoW Forever).

Lance a la main depuis l'onglet Actions (workflow "Essai recettes", bouton Run workflow).
Ne publie rien et n'ecrit aucun fichier. Le journal du passage est public (depot public) : il
n'affiche que des codes HTTP et des NUMEROS (recette, objet), jamais un nom ni un contenu.

1. Le numero d'une recette de l'API est-il celui du sort du jeu ? Pour quelques sorts connus,
   l'objet fabrique rendu par /data/wow/recipe/<numero du sort> (attendu a cote).
2. Un plan dit-il le numero de la recette qu'il apprend ? (preview_item.recipe)
3. La recherche d'objets marche-t-elle (tous les plans, sans les connaitre a l'avance) ?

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
NS = 'static-forever-' + REGION
# numero du sort dans le jeu -> objet fabrique attendu
SPELLS = {2963: 2996, 2387: 2570, 4097: 4456, 18451: 14106, 8238: 6657}
# plan -> numero du sort qu'il apprend, d'apres le jeu
PLANS = {13288: 4097, 14506: 18451, 6661: 8238}


def token():
    auth = base64.b64encode(('%s:%s' % (os.environ['BLIZZARD_CLIENT_ID'], os.environ['BLIZZARD_CLIENT_SECRET'])).encode()).decode()
    req = urllib.request.Request('https://oauth.battle.net/token', data=b'grant_type=client_credentials',
                                 headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['access_token']


def get(path, tok, extra=None):
    q = {'namespace': NS, 'locale': 'fr_FR'}
    q.update(extra or {})
    url = 'https://%s.api.blizzard.com%s?%s' % (REGION, path, urllib.parse.urlencode(q))
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + tok, 'Accept-Encoding': 'gzip'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read()
            if r.headers.get('Content-Encoding') == 'gzip':
                raw = gzip.decompress(raw)
            return r.status, json.loads(raw)
    except urllib.error.HTTPError as e:
        return e.code, None


def main():
    tok = token()
    print('=== 1. numero de recette = numero du sort ?')
    for sid, want in SPELLS.items():
        code, r = get('/data/wow/recipe/%d' % sid, tok)
        got = ((r or {}).get('crafted_item') or {}).get('id')
        print('sort %d : HTTP %s, objet fabrique %s (attendu %d) %s' % (sid, code, got, want, 'OK' if got == want else '--'))
    print('=== 2. un plan dit-il quelle recette il apprend ?')
    for item, sid in PLANS.items():
        code, it = get('/data/wow/item/%d' % item, tok)
        rec = ((it or {}).get('preview_item') or {}).get('recipe') or {}
        rid = (rec.get('reagents') and None) or ((rec.get('id')) if isinstance(rec, dict) else None)
        req = ((it or {}).get('preview_item') or {}).get('requirements') or {}
        print('plan %d : HTTP %s, champs de recipe %s, numero %s (sort du jeu %d), exigences %s' % (
            item, code, sorted(rec.keys()) if isinstance(rec, dict) else rec, rid, sid, sorted(req.keys()) if isinstance(req, dict) else req))
    print('=== 3. recherche des plans (classe 9 : recettes)')
    code, s = get('/data/wow/search/item', tok, {'item_class.id': '9', '_pageSize': '100', 'orderby': 'id'})
    print('recherche : HTTP %s, total %s, pages %s, sur cette page %s' % (
        code, (s or {}).get('maxPageSize') and (s or {}).get('pageCount'), (s or {}).get('pageCount'), len((s or {}).get('results') or [])))
    if s:
        print('  champs %s' % sorted(s.keys()))


if __name__ == '__main__':
    main()
