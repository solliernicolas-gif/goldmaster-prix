"""Recettes des metiers (recettes.py), sans reseau : une fausse API.

    python3 tests/test_recettes.py
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import recettes  # noqa: E402

API = {
    '/data/wow/profession/index': {'professions': [{'id': 197, 'name': 'Couture'}]},
    '/data/wow/profession/197': {'name': 'Couture', 'skill_tiers': [{'id': 9}]},
    '/data/wow/profession/197/skill-tier/9': {'categories': [{'recipes': [{'id': 101}, {'id': 102}, {'id': 103}]}]},
    '/data/wow/recipe/101': {'crafted_item': {'id': 2996}, 'crafted_quantity': {'value': 1},
                             'reagents': [{'reagent': {'id': 2589}, 'quantity': 2}]},
    '/data/wow/recipe/102': {'crafted_item': {'id': 4316}, 'crafted_quantity': {'minimum': 1, 'maximum': 3},
                             'reagents': [{'reagent': {'id': 2996}, 'quantity': 3}, {'reagent': {'id': 2320}, 'quantity': 1}]},
    # 103 : absente (404), ignoree
    '/data/wow/item/2598': {'quality': {'type': 'UNCOMMON'}, 'purchase_price': 400,
                            'preview_item': {'recipe': {'item': {'id': 4316},
                                                        'reagents': [{'reagent': {'id': 2320}, 'quantity': 1}, {'reagent': {'id': 2996}, 'quantity': 3}]},
                                             'requirements': {'skill': {'level': 40}}}},
    '/data/wow/item/2599': {'quality': {'type': 'RARE'}, 'purchase_price': 0,
                            'preview_item': {'recipe': {'item': {'item': {'id': 2996}}, 'reagents': []}}},
    '/data/wow/item/9999': {'quality': {'type': 'RARE'}, 'purchase_price': 0,
                            'preview_item': {'recipe': {'item': {'id': 7777}, 'reagents': []}}},
}


def fake(path, tok, extra=None):
    if path == '/data/wow/search/item':
        if extra.get('item_subclass.id') == '2' and extra.get('_page') == '1':
            return {'pageCount': 1, 'results': [{'data': {'id': 2598}}, {'data': {'id': 2599}}, {'data': {'id': 9999}}]}
        return {'pageCount': 1, 'results': []}
    return API.get(path)


class Recettes(unittest.TestCase):
    def setUp(self):
        self.profs, self.recipes, self.plans = recettes.collect('t', fake)

    def test_recipes(self):
        self.assertEqual(self.profs, {197: 'Couture'})
        self.assertEqual(self.recipes[101], (197, 2996, 1, 1, [(2589, 2)]))
        self.assertEqual(self.recipes[102][2:4], (1, 3), 'une quantite variable garde son minimum et son maximum')
        self.assertNotIn(103, self.recipes, 'une recette absente de l\'API est ignoree')

    def test_plans_linked_by_signature(self):
        self.assertEqual(self.plans[2598], (102, 2, 40, 400), 'le plan relie a sa recette par objet fabrique et composants (dans le desordre)')
        self.assertEqual(self.plans[9999][0], 0, 'un plan sans recette connue : 0')
        self.assertEqual(self.plans[2599][0], 101, 'composants absents, objet range plus profond : relie par l objet fabrique seul (une seule recette le fait)')

    def test_lua_text(self):
        body, gen = recettes.lua_text(self.profs, self.recipes, self.plans, 123)
        self.assertTrue(body.startswith('-- ') and 'GoldMasterRecipes = { v = 1, at = 123, gen = "%s"' % gen in body)
        self.assertIn('102=197,4316,1,3,2996:3/2320:1', body)
        self.assertIn('2598=102,2,40,400', body)
        self.assertEqual(recettes.lua_text(self.profs, self.recipes, self.plans, 999)[1], gen, 'l\'empreinte ne depend pas de l\'heure')
        self.assertTrue(re.search(r'profs = "197=Couture"', body))

    def test_namespace(self):
        self.assertTrue(recettes.NS.startswith('static-forever-'), 'les recettes de Forever (les espaces Classic n\'ont pas les metiers)')


if __name__ == '__main__':
    unittest.main(verbosity=2)
