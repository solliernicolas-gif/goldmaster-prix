"""Prix des hotels des ventes de WoW Forever pour GoldMaster.

Lance plusieurs fois par heure par GitHub Actions (.github/workflows/prix.yml),
sans qu'aucun PC ne soit allume. Telecharge les hotels du serveur JcJ (PvP)
depuis l'API officielle de Blizzard, garde les prix les plus bas des KEEP_DAYS
derniers jours (state.json), compte les photos recues par jour (couverture :
pour voir les trous) et ecrit Data-PvP.lua, que le compagnon GoldMaster
telecharge, sans identifiant. Tout ce qui est plus vieux que KEEP_DAYS, ou qui
concerne un autre type de serveur, est purge.

Identifiants : secrets du depot BLIZZARD_CLIENT_ID et BLIZZARD_CLIENT_SECRET.
Python 3, bibliotheque standard seulement.
"""
import base64
import email.utils
import gzip
import math
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REGION = os.environ.get('REGION', 'eu').lower()
RULESETS = [r.strip() for r in os.environ.get('RULESETS', 'PvP').split(',') if r.strip()]
OUT = os.environ.get('OUT', 'out')
KEEP_DAYS = int(os.environ.get('KEEP_DAYS', '14'))
SOURCE = 'github:' + os.environ.get('GITHUB_REPOSITORY', 'goldmaster-prix') + '@data'
RUN_ID = os.environ.get('GITHUB_RUN_ID', 'local')

# Les deux hotels suivis de chaque type de serveur : Horde et commune. L'HV Alliance
# (110 en JcJ) n'est pas suivie comme eux (le groupe joue Horde) : seulement lue pour
# juger la commune (OTHERS, plus bas). L'API ne dit pas a quel type appartient
# un hotel : correspondance relevee par la communaute (110/113/116 = JcJ, 111/114/117 =
# JcE...). GoldMaster la verifie en jeu contre les scans du joueur.
HOUSES = {
    'PvP': (113, 116),
    'PvE': (114, 117),
    'RP': (120, 121),
    'RPvP': (124, 125),
}
RULESET_IDS = {'PvP': 1, 'PvE': 2, 'RP': 3, 'RPvP': 15}
SIDES = ('Horde', 'Neutral')

# L'HV Alliance, en lecture seule pour juger la commune (decide le 2026-12-04) : un Horde
# n'achete pas a la commune plus cher qu'a son HV ; une annonce plus chere ne se vend
# qu'a un Alliance, qui la compare a SON HV. Son prix le plus bas est donc le plafond
# de la commune. Le prix le plus bas et la quantite du moment, et le prix habituel (mediane
# des prix bas du jour, KEEP_DAYS jours), pour les seuls objets en vente ou vendus a la
# commune. Depuis le 2026-12-12 (decision de l'utilisateur) : aussi ses prix bas de chaque
# jour (lows), ses ventes (sales, meme methode que les HV suivies) et sa couverture (cov),
# au meme format que les HV suivies. Numero releve par la communaute (invisible en jeu
# pour un Horde).
OTHERS = {'PvP': (('Alliance', 110),)}


def log(msg):
    print(time.strftime('%H:%M:%S'), msg, flush=True)


def token(client_id, secret):
    auth = base64.b64encode(('%s:%s' % (client_id, secret)).encode()).decode()
    req = urllib.request.Request('https://oauth.battle.net/token', data=b'grant_type=client_credentials',
                                 headers={'Authorization': 'Basic ' + auth,
                                          'Content-Type': 'application/x-www-form-urlencoded'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)['access_token']


def get(path, tok):
    """(objet JSON, heure des donnees) ; leve une exception en cas d'erreur."""
    url = 'https://%s.api.blizzard.com%s?%s' % (REGION, path, urllib.parse.urlencode(
        {'namespace': 'dynamic-forever-' + REGION, 'locale': 'en_GB'}))
    req = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + tok, 'Accept-Encoding': 'gzip'})
    with urllib.request.urlopen(req, timeout=180) as r:
        raw = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            raw = gzip.decompress(raw)
        at = int(time.time())
        lm = r.headers.get('Last-Modified')
        if lm:
            try:
                at = int(email.utils.parsedate_to_datetime(lm).timestamp())
            except (TypeError, ValueError):
                pass
        return json.loads(raw), at


TIME_LEFT = {'SHORT': 0, 'MEDIUM': 1, 'LONG': 2, 'VERY_LONG': 3}
# Ce que veut dire chaque tranche (secondes restantes, bornes Classic) : WoW Forever
# propose des ventes de 2, 8 et 24 h comme Classic (vu en jeu le 2026-11-26), et non
# 12 / 24 / 48 h comme Retail ; une annonce dure donc au plus 24 h.
TL_BOUNDS = ((0, 1800), (1800, 7200), (7200, 28800), (28800, 86400))
MAX_DURATION = 86400


def add_auctions(auctions, items, commodity, listings=None):
    """Prix unitaire le plus bas et quantite totale par objet ;
    listings[id annonce] = (objet, qte, prix unitaire, duree restante, commodite 0/1)."""
    for a in auctions or ():
        item = a.get('item') or {}
        iid, qty = item.get('id'), a.get('quantity') or 0
        if not iid or qty <= 0:
            continue
        if commodity:
            unit = a.get('unit_price') or 0
        else:
            unit = (a['buyout'] / qty) if a.get('buyout') else 0
        cur = items.setdefault(iid, [0, 0])
        if unit > 0 and (cur[0] == 0 or unit < cur[0]):
            cur[0] = int(unit)
        cur[1] += qty
        if listings is not None and unit > 0 and a.get('id'):
            listings[str(a['id'])] = (iid, qty, int(unit), TIME_LEFT.get(a.get('time_left'), 3), 1 if commodity else 0)


def fetch_house(rs, hid, tok):
    """(prix par objet, heure des donnees, annonces)"""
    rsid = RULESET_IDS[rs]
    items, at, listings = {}, 0, {}
    for suffix, commodity in (('', False), ('/commodities', True)):
        data, t = get('/data/wow/ruleset/%d/auctions/%d%s' % (rsid, hid, suffix), tok)
        add_auctions(data.get('auctions'), items, commodity, listings)
        at = max(at, t)
    return {k: v for k, v in items.items() if v[0] > 0}, at, listings


# ---------------------------------------------------------------------------
# Ventes : d'une photo a l'autre, chaque annonce garde son numero.
#
# Fin de vie : chaque photo dit dans quelle tranche de duree restante est
# l'annonce (moins de 30 min, 30 min a 2 h, 2 h a 8 h, 8 h a 24 h). En
# croisant les photos successives, on resserre la fenetre ou elle expire
# [lo, hi] (ventes de 2, 8 ou 24 h : une annonce dure au plus 24 h depuis sa premiere apparition).
# Une annonce disparue :
#   - dont la fenetre est passee : expiree ;
#   - qui ne pouvait pas encore expirer : vendue ou retiree, selon :
#       * commodite (minerai, herbes, tissu...) : l'achat prend toujours les
#         moins cheres d'abord ; s'il reste des annonces plus anciennes et
#         moins cheres, elle n'a pas ete achetee : retiree ;
#       * objet : l'acheteur choisit ; des annonces moins cheres qui restent
#         rendent la vente moins probable (poids 0,4 puis 0,15) ;
#       * une nouvelle annonce du meme objet, de la meme quantite et moins
#         chere apparait en meme temps : sans doute retiree puis remise en
#         vente (poids divise par deux) ;
#   - dont la fenetre chevauche la photo : vendue avec un poids reduit d'autant.
# Meme numero, quantite en baisse : achat partiel (vente sure).
# Par objet et par jour : poids des ventes, unites, unites expirees, derniere
# vente, et les prix (pour les quartiles).
# ---------------------------------------------------------------------------
MAX_GAP = 3 * 3600
MAX_PRICES = 40
MIN_WEIGHT = 0.05


def norm_listing(v, at):
    """Une annonce gardee : (objet, qte, prix, tranche, commodite, lo, hi, premiere vue).
    Accepte l'ancien format (objet, qte, prix, tranche)."""
    v = tuple(v)
    if len(v) >= 8:
        return v[:8]
    iid, qty, unit, tl = v[:4]
    c = v[4] if len(v) > 4 else 0
    lo, hi = TL_BOUNDS[tl]
    return (iid, qty, unit, tl, c, at + lo, at + hi, at)


def with_windows(prev, cur, at):
    """Ajoute a chaque annonce de cur sa fenetre de fin [lo, hi] et sa premiere vue."""
    out = {}
    for aid, v in cur.items():
        iid, qty, unit, tl = v[:4]
        c = v[4] if len(v) > 4 else 0   # annonce sans drapeau commodite : traitee comme un objet
        lo, hi = at + TL_BOUNDS[tl][0], at + TL_BOUNDS[tl][1]
        first = at
        p = prev.get(aid) if prev else None
        if p and p[0] == iid:
            first = p[7]
            plo, phi = max(lo, p[5]), min(hi, p[6])
            if plo <= phi:              # sinon les photos se contredisent : on garde la tranche du moment
                lo, hi = plo, phi
        hi = max(lo, min(hi, first + MAX_DURATION))
        out[aid] = (iid, qty, unit, tl, c, lo, hi, first)
    return out


def track_sales(prev, prev_at, cur, cur_at, sales, tally=None):
    """Ajoute a sales[objet][jour] les ventes entre deux photos (annonces au format
    norm_listing). Renvoie (ventes, expirations, retraits). tally['w'] : la somme des
    poids des ventes (pour le rythme horaire, act)."""
    if not prev or not prev_at or not (60 < cur_at - prev_at <= MAX_GAP):
        return None
    day = str(cur_at // 86400)
    survivors, fresh = {}, {}         # par objet : prix des annonces restees ; nouvelles annonces
    for aid, v in cur.items():
        if aid in prev:
            survivors.setdefault(v[0], []).append(v[2])
        else:
            fresh.setdefault(v[0], []).append([v[1], v[2], False])
    found = expired = cancelled = 0

    def add(iid, unit, qty, w):
        d = sales.setdefault(str(iid), {}).setdefault(day, {'n': 0, 'u': 0, 'x': 0, 'l': 0, 'p': []})
        if w < 0:
            d['x'] += qty
            return
        d['n'] = round(d['n'] + w, 2)
        if tally is not None:
            tally['w'] = tally.get('w', 0) + w
        d['u'] = round(d['u'] + qty * w, 2)
        d['l'] = max(d['l'], cur_at)
        for e in d['p']:
            if e[0] == unit:
                e[1] = round(e[1] + w, 2)
                break
        else:
            d['p'].append([unit, w])
            if len(d['p']) > MAX_PRICES:
                d['p'].sort(key=lambda e: e[1])
                del d['p'][0]

    for aid, (iid, qty, unit, tl, c, lo, hi, first) in prev.items():
        now = cur.get(aid)
        if now:
            if now[1] < qty:
                add(iid, unit, qty - now[1], 1)
                found += 1
            continue
        # 1) a-t-elle pu expirer avant cette photo ?
        if hi <= cur_at:
            add(iid, unit, qty, -1)
            expired += 1
            continue
        p_exp = 0.0 if lo >= cur_at else (cur_at - lo) / float(hi - lo)
        if p_exp >= 0.5:
            add(iid, unit, qty, -1)
            expired += 1
            continue
        w = 1.0 - p_exp
        # 2) des annonces plus anciennes et moins cheres sont restees
        cheaper = sum(1 for u in survivors.get(iid, ()) if u < unit * (1.0 if c else 0.95))
        if c and cheaper:
            w = 0.0
        elif cheaper:
            w *= 0.4 if cheaper <= 2 else 0.15
        # 3) remise en vente moins cher : nouvelle annonce, meme objet, meme quantite,
        #    prix plus bas (une coincidence reste possible : poids divise par deux)
        if w > 0:
            for f in fresh.get(iid, ()):
                if not f[2] and f[0] == qty and f[1] < unit:
                    f[2] = True
                    w *= 0.5
                    break
        if w < MIN_WEIGHT:
            cancelled += 1
            continue
        add(iid, unit, qty, round(w, 2))
        found += 1
    return found, expired, cancelled


DEPTH_LEVELS = 6


def depth_string(listings, wanted):
    """'id=prix:unites,prix:unites;' : les DEPTH_LEVELS prix les plus bas en vente
    (unites cumulees par prix), pour les objets de wanted (ceux qui ont des ventes)."""
    ladders = {}
    for iid, qty, unit, *_ in listings.values():
        if str(iid) in wanted and unit > 0:
            lv = ladders.setdefault(iid, {})
            lv[unit] = lv.get(unit, 0) + qty
    out = []
    for iid in sorted(ladders):
        lv = sorted(ladders[iid].items())[:DEPTH_LEVELS]
        out.append('%d=%s;' % (iid, ','.join('%d:%d' % pq for pq in lv)))
    return ''.join(out)


def sales_string(sales, since, now):
    """'id=n,unites,expirees,jours,p25,p50,p75,derniere,duree;' sur 14 jours."""
    day = now // 86400
    span = max(1.0, min(KEEP_DAYS, (now - since) / 86400)) if since else 1.0
    out = []
    for iid in sorted(sales, key=int):
        n = u = x = 0
        last, days, prices = 0, 0, {}
        for d, e in sales[iid].items():
            if int(d) <= day - KEEP_DAYS:
                continue
            n += e['n']; u += e['u']; x += e['x']
            last = max(last, e['l'])
            if e['n'] > 0:
                days += 1
            for p, w in e['p']:
                prices[p] = prices.get(p, 0) + w
        if n <= 0 and x <= 0:
            continue
        q = [0, 0, 0]
        if prices:
            pts = sorted(prices.items())
            total = sum(w for _, w in pts)
            for k, pct in enumerate((0.25, 0.5, 0.75)):
                acc, target = 0, total * pct
                for p, w in pts:
                    acc += w
                    if acc >= target:
                        q[k] = p
                        break
        out.append('%s=%g,%d,%d,%d,%d,%d,%d,%d,%.1f;' % (iid, round(n, 2), round(u), x, days, q[0], q[1], q[2], last, span))
    return ''.join(out)


def prune_sales(sales, day):
    for iid in list(sales):
        for d in list(sales[iid]):
            if int(d) <= day - KEEP_DAYS:
                del sales[iid][d]
        if not sales[iid]:
            del sales[iid]


def cov_string(cov, day):
    """'jour:photos,jour:photos' : combien de photos de l'API ont ete recues chaque jour."""
    return ','.join('%d:%d' % (int(d), n) for d, n in sorted(cov.items(), key=lambda kv: int(kv[0]))
                    if int(d) > day - KEEP_DAYS)


PROF_MIN_ITEMS = 200      # une photo ne compte que si assez d'objets ont un prix habituel
PROF_MIN_DAYS = 3         # jours de prix bas necessaires pour qu'un objet ait un prix habituel


def market_index(items, lows_key, at):
    """L'indice de prix du marche a l'heure d'une photo : la moyenne, sur les objets qui
    ont un prix habituel (mediane de leurs prix bas des jours d'avant), de prix / habituel.
    Meme definition que l'addon (Timing.lua). None si trop peu d'objets."""
    day = at // 86400
    tot, n = 0.0, 0
    for iid, (price, _) in items.items():
        days = lows_key.get(str(iid))
        if not days or price <= 0:
            continue
        prev = sorted(p for d, p in days.items() if int(d) < day)
        if len(prev) < PROF_MIN_DAYS:
            continue
        usual = prev[len(prev) // 2]
        tot += max(0.2, min(3.0, price / usual))
        n += 1
    return (tot / n, n) if n >= PROF_MIN_ITEMS else None


def prof_note(prof_key, idx, at):
    """Une observation par (jour de la semaine, heure) UTC et par jour calendaire : la derniere
    ecrase la precedente. Gardee KEEP_DAYS jours."""
    t = time.gmtime(at)
    wd = (t.tm_wday + 1) % 7 + 1          # 1 = dimanche, comme l'addon
    prof_key.setdefault('%d:%d' % (wd, t.tm_hour), {})[str(at // 86400)] = round(idx, 4)


def prof_string(prof_key, day):
    """'jour:heure:indice(milliemes):nombre de jours;...' : la mediane des observations."""
    out = []
    for k, obs in sorted(prof_key.items(), key=lambda kv: tuple(int(x) for x in kv[0].split(':'))):
        vals = sorted(v for d, v in obs.items() if int(d) > day - KEEP_DAYS)
        if vals:
            med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
            out.append('%s:%d:%d;' % (k, round(med * 1000), len(vals)))
    return ''.join(out)


def act_note(act_key, weight, prev_at, cur_at):
    """Le rythme des ventes entre deux photos (ventes par heure), note a l'heure UTC du milieu de
    l'intervalle, par (jour de la semaine, heure) et par jour calendaire : la derniere ecrase la
    precedente. Les photos de Blizzard tombent toutes les heures, jour et nuit : c'est le seul
    rythme horaire qui ne depend pas des heures ou le joueur scanne. Garde KEEP_DAYS jours."""
    gap = cur_at - prev_at
    if gap <= 0 or gap > MAX_GAP:
        return
    mid = prev_at + gap // 2
    t = time.gmtime(mid)
    wd = (t.tm_wday + 1) % 7 + 1          # 1 = dimanche, comme l'addon
    act_key.setdefault('%d:%d' % (wd, t.tm_hour), {})[str(mid // 86400)] = round(weight * 3600.0 / gap, 1)


def act_string(act_key, day):
    """'jour:heure:ventes par heure x10:nombre de jours;...' : la mediane des observations."""
    out = []
    for k, obs in sorted(act_key.items(), key=lambda kv: tuple(int(x) for x in kv[0].split(':'))):
        vals = sorted(v for d, v in obs.items() if int(d) > day - KEEP_DAYS)
        if vals:
            med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
            out.append('%s:%d:%d;' % (k, round(med * 10), len(vals)))
    return ''.join(out)


def median_low(days, day):
    vals = sorted(p for d, p in days.items() if int(d) > day - KEEP_DAYS)
    return vals[len(vals) // 2] if vals else 0


def others_lua(others, rs, wanted, day, now=None):
    """Les HV de l'autre faction : 'id:prix bas:quantite;' et 'id:habituel;', puis (2026-12-12) les prix bas
    de chaque jour, les ventes et la couverture, au format des HV suivies ; objets de wanted seulement."""
    out = []
    for key, o in sorted(others.items()):
        if not key.startswith(rs + '-'):
            continue
        items = o.get('items') or {}
        snap = ''.join('%s:%d:%d;' % (iid, e[0], e[1]) for iid, e in sorted(items.items(), key=lambda kv: int(kv[0]))
                       if iid in wanted)
        usual = []
        for iid, days in sorted((o.get('lows') or {}).items(), key=lambda kv: int(kv[0])):
            m = median_low(days, day) if iid in wanted else 0
            if m > 0:
                usual.append('%s:%d;' % (iid, m))
        lw = []
        for iid, days in sorted((o.get('lows') or {}).items(), key=lambda kv: int(kv[0])):
            kept = sorted((int(d), p) for d, p in days.items() if int(d) > day - KEEP_DAYS) if iid in wanted else []
            if kept:
                lw.append('%s=%s;' % (iid, ','.join('%d:%d' % dp for dp in kept)))
        sales = {iid: s for iid, s in (o.get('sales') or {}).items() if iid in wanted}
        out.append('["%s"] = { id = %d, at = %d, items = "%s", usual = "%s", lows = "%s", cov = "%s", sales = "%s" },'
                   % (key, o['id'], o['at'], snap, ''.join(usual), ''.join(lw), cov_string(o.get('cov') or {}, day),
                      sales_string(sales, o.get('since'), now or o['at'])))
    return out


def lua_file(rs, houses, lows, now, sales=None, since=None, cov=None, prof=None, act=None, others=None, wanted=None):
    """Le fichier lu par GoldMaster (GoldMasterData), avec l'origine
    (src, gen), la duree gardee (keep) et la couverture par jour (cov)."""
    day = now // 86400
    out = ['-- Prix publies par goldmaster-prix (API Blizzard). Ne pas modifier.',
           'GoldMasterData = { v = 1, at = %d, region = "%s", ruleset = "%s", keep = %d, src = "%s", gen = "%s", houses = {'
           % (now, REGION, rs, KEEP_DAYS, SOURCE, RUN_ID)]
    for key, h in sorted(houses.items()):
        snap = ''.join('%d:%d:%d;' % (iid, e[0], e[1]) for iid, e in sorted(h['items'].items()))
        lw = []
        for iid, days in sorted(lows.get(key, {}).items(), key=lambda kv: int(kv[0])):
            kept = sorted((int(d), p) for d, p in days.items() if int(d) > day - KEEP_DAYS)
            if kept:
                lw.append('%s=%s;' % (iid, ','.join('%d:%d' % dp for dp in kept)))
        out.append('["%s"] = { id = %d, at = %d,' % (key, h['id'], h['at']))
        out.append('cov = "%s",' % cov_string((cov or {}).get(key, {}), day))
        out.append('items = "%s",' % snap)
        out.append('lows = "%s",' % ''.join(lw))
        out.append('depth = "%s",' % h.get('depth', ''))
        out.append('prof = "%s",' % prof_string((prof or {}).get(key, {}), day))
        out.append('act = "%s",' % act_string((act or {}).get(key, {}), day))
        out.append('sales = "%s" },' % sales_string((sales or {}).get(key, {}), (since or {}).get(key), now))
    out.append('}, others = {')
    out.extend(others_lua(others or {}, rs, wanted or set(), day, now))
    out.append('} }')
    return '\n'.join(out) + '\n'


def load_prev(hid):
    """Les annonces de la photo precedente d'un hotel (norm_listing) et son heure ; (None, None) sans."""
    prev_path = os.path.join(OUT, 'prev-%d.json.gz' % hid)
    if not os.path.exists(prev_path):
        return None, None
    try:
        with gzip.open(prev_path, 'rt') as f:
            pv = json.load(f)
        return {k: norm_listing(v, pv['at']) for k, v in pv['l'].items()}, pv['at']
    except (OSError, ValueError, KeyError):
        return None, None


def save_prev(hid, at, cur):
    with gzip.open(os.path.join(OUT, 'prev-%d.json.gz' % hid), 'wt') as f:
        json.dump({'at': at, 'l': cur}, f, separators=(',', ':'))


def run(fetch=fetch_house, tok=None, state_path=None):
    now = int(time.time())
    day = now // 86400
    state_path = state_path or os.path.join(OUT, 'state.json')
    state = {'lows': {}, 'snap': {}}
    if os.path.exists(state_path):
        with open(state_path) as f:
            state = json.load(f)
    lows, snaps = state.setdefault('lows', {}), state.setdefault('snap', {})
    sales_all, since = state.setdefault('sales', {}), state.setdefault('since', {})
    cov = state.setdefault('cov', {})
    prof = state.setdefault('prof', {})
    act = state.setdefault('act', {})
    others = state.setdefault('others', {})
    ok = new = 0
    for rs in RULESETS:
        for side, hid in zip(SIDES, HOUSES[rs]):
            key = '%s-%s' % (rs, side)
            try:
                items, at, listings = fetch(rs, hid, tok)
            except Exception as e:  # une HV en panne ne bloque pas les autres
                log('%s (hotel %d) : erreur : %s' % (key, hid, e))
                continue
            if not items:
                log('%s (hotel %d) : vide' % (key, hid))
                continue
            ok += 1
            # ventes depuis la photo precedente (annonces gardees a part, compressees)
            prev_path = os.path.join(OUT, 'prev-%d.json.gz' % hid)
            prev, prev_at = None, None
            if os.path.exists(prev_path):
                try:
                    with gzip.open(prev_path, 'rt') as f:
                        pv = json.load(f)
                    prev_at = pv['at']
                    prev = {k: norm_listing(v, prev_at) for k, v in pv['l'].items()}
                except (OSError, ValueError, KeyError):
                    prev = None
            depth = (snaps.get(key) or {}).get('depth', '')
            if prev_at != at:
                new += 1
                cur = with_windows(prev, listings, at)
                hc = cov.setdefault(key, {})
                hc[str(at // 86400)] = hc.get(str(at // 86400), 0) + 1
                hs = sales_all.setdefault(key, {})
                tally = {'w': 0}
                r = track_sales(prev, prev_at, cur, at, hs, tally)
                if r:
                    act_note(act.setdefault(key, {}), tally['w'], prev_at, at)
                since.setdefault(key, at)
                mi = market_index(items, lows.get(key, {}), at)
                if mi:
                    prof_note(prof.setdefault(key, {}), mi[0], at)
                if r:
                    log('%s : %d vente(s), %d expiration(s), %d retrait(s) depuis %d min' % (key, r[0], r[1], r[2], (at - prev_at) // 60))
                with gzip.open(prev_path, 'wt') as f:
                    json.dump({'at': at, 'l': cur}, f, separators=(',', ':'))
                depth = depth_string(listings, hs)
            snaps[key] = {'id': hid, 'at': at, 'items': {str(k): v for k, v in items.items()}, 'depth': depth}
            d = str(at // 86400)
            hl = lows.setdefault(key, {})
            for iid, (price, _) in items.items():
                days = hl.setdefault(str(iid), {})
                if d not in days or price < days[d]:
                    days[d] = price
            log('%s (hotel %d) : %d objets' % (key, hid, len(items)))
        # l'autre faction : prix du moment et prix bas du jour, en lecture seule (ne compte pas dans ok/new)
        for side, hid in OTHERS.get(rs, ()):
            key = '%s-%s' % (rs, side)
            try:
                items, at, listings = fetch(rs, hid, tok)
            except Exception as e:
                log('%s (hotel %d) : erreur : %s' % (key, hid, e))
                continue
            if not items:
                log('%s (hotel %d) : vide' % (key, hid))
                continue
            o = others.setdefault(key, {})
            # (2026-12-12) ses ventes d'une photo a l'autre, comme les HV suivies
            prev, prev_at = load_prev(hid)
            if prev_at != at:
                cur = with_windows(prev, listings, at)
                oc = o.setdefault('cov', {})
                oc[str(at // 86400)] = oc.get(str(at // 86400), 0) + 1
                r = track_sales(prev, prev_at, cur, at, o.setdefault('sales', {}))
                o.setdefault('since', at)
                if r:
                    log('%s : %d vente(s), %d expiration(s), %d retrait(s) depuis %d min' % (key, r[0], r[1], r[2], (at - prev_at) // 60))
                save_prev(hid, at, cur)
            o['id'], o['at'] = hid, at
            o['items'] = {str(k): v for k, v in items.items()}
            ol, d = o.setdefault('lows', {}), str(at // 86400)
            for iid, (price, _) in items.items():
                days = ol.setdefault(str(iid), {})
                if d not in days or price < days[d]:
                    days[d] = price
            log('%s (hotel %d) : %d objets (lecture seule)' % (key, hid, len(items)))
    # purge : les jours trop vieux...
    for hs in sales_all.values():
        prune_sales(hs, day)
    for hl in lows.values():
        for iid in list(hl):
            hl[iid] = {d: p for d, p in hl[iid].items() if int(d) > day - KEEP_DAYS}
            if not hl[iid]:
                del hl[iid]
    for hc in cov.values():
        for d in [d for d in hc if int(d) <= day - KEEP_DAYS]:
            del hc[d]
    for o in others.values():
        prune_sales(o.get('sales') or {}, day)
        oc = o.get('cov') or {}
        for d in [d for d in oc if int(d) <= day - KEEP_DAYS]:
            del oc[d]
        ol = o.get('lows') or {}
        for iid in list(ol):
            ol[iid] = {d: p for d, p in ol[iid].items() if int(d) > day - KEEP_DAYS}
            if not ol[iid]:
                del ol[iid]
    keep_others = {'%s-%s' % (rs, side) for rs in RULESETS for side, _ in OTHERS.get(rs, ())}
    for k in [k for k in others if k not in keep_others]:
        del others[k]
    # ... et tout ce qui concerne un autre type de serveur
    active = {'%s-%s' % (rs, side): HOUSES[rs][i] for rs in RULESETS for i, side in enumerate(SIDES)}
    for hp in list(prof.values()) + list(act.values()):
        for k in list(hp):
            hp[k] = {d: v for d, v in hp[k].items() if int(d) > day - KEEP_DAYS}
            if not hp[k]:
                del hp[k]
    for table in (lows, snaps, sales_all, since, cov, prof, act):
        for k in [k for k in table if k not in active]:
            del table[k]
    os.makedirs(OUT, exist_ok=True)
    for name in os.listdir(OUT):
        prev_m = re.match(r'^prev-(\d+)\.json\.gz$', name)
        data_m = re.match(r'^Data-(\w+)\.lua$', name)
        kept_ids = set(active.values()) | {hid for rs in RULESETS for _, hid in OTHERS.get(rs, ())}
        stale = (prev_m and int(prev_m.group(1)) not in kept_ids) or (data_m and data_m.group(1) not in RULESETS)
        if stale:
            os.remove(os.path.join(OUT, name))
            log('purge : %s' % name)
    for rs in RULESETS:
        houses = {k: {'id': s['id'], 'at': s['at'], 'items': {int(i): e for i, e in s['items'].items()}, 'depth': s.get('depth', '')}
                  for k, s in snaps.items() if k.startswith(rs + '-')}
        if houses:
            # l'autre faction ne sert qu'a la commune : ses objets en vente ou vendus la-bas
            nk = rs + '-Neutral'
            wanted = set((snaps.get(nk) or {}).get('items', {})) | set(sales_all.get(nk, {}))
            path = os.path.join(OUT, 'Data-%s.lua' % rs)
            with open(path, 'w') as f:
                f.write(lua_file(rs, houses, lows, now, sales_all, since, cov, prof, act, others, wanted))
            log('ecrit %s (%d Ko)' % (path, os.path.getsize(path) // 1024))
    with open(state_path, 'w') as f:
        json.dump(state, f, separators=(',', ':'))
    log('%d photo(s) nouvelle(s), couverture : %s' % (new, {k: sum(v.values()) for k, v in cov.items()}))
    return ok, new


if __name__ == '__main__':
    cid, sec = os.environ.get('BLIZZARD_CLIENT_ID', '').strip(), os.environ.get('BLIZZARD_CLIENT_SECRET', '').strip()
    if not cid or not sec:
        sys.exit('Secrets BLIZZARD_CLIENT_ID / BLIZZARD_CLIENT_SECRET absents (Settings > Secrets and variables > Actions).')
    try:
        tok = token(cid, sec)
    except urllib.error.HTTPError as e:
        sys.exit('Blizzard refuse les identifiants (HTTP %d) : verifie les secrets du depot.' % e.code)
    n, new = run(tok=tok)
    # le workflow ne publie que s'il y a une photo nouvelle (Blizzard en produit une par heure)
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            f.write('changed=%d\n' % (1 if new else 0))
    sys.exit(0 if n else 1)
