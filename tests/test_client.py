"""Tables du client du jeu (client.py, wago.tools), sans reseau : un faux wago.tools.

    python3 tests/test_client.py
"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import client  # noqa: E402
import recettes  # noqa: E402

SLA = ('SkillLine,Spell,MinSkillLineRank,TrivialSkillLineRankLow,TrivialSkillLineRankHigh,NumSkillUps\n'
       '197,2387,1,30,60,1\n'      # couture : une recette
       '197,2389,40,70,100,2\n'    # couture : meme signature qu'une autre (ambigue)
       '197,2390,40,70,100,1\n'
       '333,7418,1,70,110,1\n'     # enchantement : rien de fabrique
       '40,8681,1,0,0,1\n')        # poisons : pas un metier de GoldMaster
EFFECT = ('SpellID,Effect,EffectItemType\n'
          '2387,24,2568\n2389,24,4316\n2390,24,4316\n7418,53,0\n')
REAG = ('SpellID,' + ','.join('Reagent_%d' % i for i in range(8)) + ',' + ','.join('ReagentCount_%d' % i for i in range(8)) + '\n'
        '2387,2996,2320,0,0,0,0,0,0,1,1,0,0,0,0,0,0\n'
        '2389,2996,0,0,0,0,0,0,0,3,0,0,0,0,0,0,0\n'
        '2390,2996,0,0,0,0,0,0,0,3,0,0,0,0,0,0,0\n'
        '7418,10940,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0\n')


def fake(url):
    if url.endswith('/api/builds'):
        return json.dumps({'wowf': [{'version': '1.60.1.99999'}, {'version': '1.60.1.1'}], 'wow': []}).encode()
    for name, text in (('SkillLineAbility', SLA), ('SpellEffect', EFFECT), ('SpellReagents', REAG)):
        if '/db2/%s/csv?build=1.60.1.99999' % name in url:
            return text.encode()
    raise AssertionError(url)


RECIPES = {
    10: (197, 2568, 1, 1, [(2320, 1), (2996, 1)]),   # -> 2387 (composants dans un autre ordre)
    11: (197, 4316, 1, 1, [(2996, 3)]),              # deux sorts : pas de lien
    12: (333, 0, 1, 1, [(10940, 1)]),                # -> 7418
    13: (333, 0, 1, 1, [(10940, 2)]),                # aucun sort : pas de lien
}


class Client(unittest.TestCase):
    def setUp(self):
        self.build, self.tiers, self.spells = client.collect(RECIPES, {197, 333}, fake)

    def test_build(self):
        self.assertEqual(self.build, '1.60.1.99999', 'la derniere version de Forever (wowf)')

    def test_tiers(self):
        self.assertEqual(self.tiers[2387], (1, 30, 60, 1))
        self.assertEqual(self.tiers[2389], (40, 70, 100, 2))
        self.assertNotIn(8681, self.tiers, 'seulement les metiers de GoldMaster')

    def test_links(self):
        self.assertEqual(self.spells, {10: 2387, 12: 7418}, 'relie par la signature, jamais devine quand elle est ambigue')

    def test_lua_and_fallback(self):
        body, gen = recettes.lua_text({197: 'Couture'}, RECIPES, {}, 1, (self.build, self.tiers, self.spells))
        self.assertIn('\nclient = "1.60.1.99999"', body)
        self.assertIn('2387=1,30,60,1', body)
        self.assertIn('\nspells = "10=2387;12=7418"', body)
        self.assertNotEqual(gen, recettes.lua_text({197: 'Couture'}, RECIPES, {}, 1)[1], 'l\'empreinte change avec les donnees du client')
        self.assertEqual(recettes.old_client(body), (self.build, self.tiers, self.spells), 'relu du fichier precedent si wago.tools ne repond pas')
        self.assertIsNone(recettes.old_client('GoldMasterRecipes = { v = 1 }'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
