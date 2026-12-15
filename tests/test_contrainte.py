"""Tests de M5.3 : pénalité de 1 000 m de Pang contre contrainte dure (forme F8).
Lancer avec : python -m unittest discover tests"""
import json
import unittest
from pathlib import Path

import ifcopenshell

from tests.test_evacuation import batiment
from twin import evacuation, geometry, graphe

RACINE = Path(__file__).resolve().parents[1]
INSTANT = "2026-11-20T10:03:00Z"


#Le petit bâtiment de test_evacuation, avec une seconde sortie très lointaine (détour réel de plus de 1 000 m)
def batiment_lointain():
    geo = batiment()
    for porte in geo["portes"]:
        if porte["globalId"] == "sortie_hall2":
            porte["distance_sortie_m"] = 2000.0
    return geo


class TestRoutePenalisee(unittest.TestCase):
    def test_pang_contourne_si_le_detour_coute_moins_de_1000_m(self):
        graphe_ = evacuation.graphe_circulation(batiment())
        pang = evacuation.route_penalisee(graphe_, "chambre", {"hall1"})
        self.assertEqual(pang, evacuation.route_sure(graphe_, "chambre", {"hall1"}))

    def test_pang_traverse_le_feu_si_le_detour_est_plus_long(self):
        graphe_ = evacuation.graphe_circulation(batiment_lointain())
        pang = evacuation.route_penalisee(graphe_, "chambre", {"hall1"})
        sure = evacuation.route_sure(graphe_, "chambre", {"hall1"})
        self.assertEqual(pang["espaces"], ["chambre", "couloir", "hall1"])
        self.assertAlmostEqual(pang["distance_m"], 4 + 1000 + 2)   # la pénalité remplace couloir -> hall1
        self.assertEqual(sure["espaces"], ["chambre", "couloir", "hall2"])

    def test_pang_propose_une_route_meme_sans_route_sure(self):
        graphe_ = evacuation.graphe_circulation(batiment())
        pang = evacuation.route_penalisee(graphe_, "chambre", {"couloir"})
        self.assertEqual(pang["espaces"], ["chambre", "couloir", "hall1"])
        self.assertAlmostEqual(pang["distance_m"], 1000 + 3 + 2)
        self.assertIsNone(evacuation.route_sure(graphe_, "chambre", {"couloir"}))


class TestGardeF8(unittest.TestCase):
    def test_refuse_une_route_qui_traverse_un_espace_dangereux(self):
        routes = {"feu": (["chambre", "couloir", "hall1"], "sortie_hall1"),
                  "sure": (["chambre", "couloir", "hall2"], "sortie_hall2")}
        self.assertEqual(graphe.refusees_par_f8(routes, ["hall1"], INSTANT), {"feu"})

    def test_refuse_une_route_qui_part_d_un_espace_dangereux(self):
        routes = {"depart": (["chambre", "couloir", "hall1"], "sortie_hall1")}
        self.assertEqual(graphe.refusees_par_f8(routes, ["chambre"], INSTANT), {"depart"})

    def test_accepte_tout_sans_danger(self):
        routes = {"a": (["chambre", "couloir", "hall1"], "sortie_hall1")}
        self.assertEqual(graphe.refusees_par_f8(routes, [], INSTANT), set())


class TestComparaison(unittest.TestCase):
    def test_bilan_detour_long(self):
        etats = [{"t_s": 0, "horodatage": INSTANT, "alarme": ["hall1"], "dangereux": ["hall1"],
                  "personnes": {"chambre": 2}}]
        b = evacuation.bilan_penalite(evacuation.comparer_penalite(batiment_lointain(), etats))
        self.assertEqual((b["pang_dans_le_feu"], b["avec_route_sure"], b["sans_route_sure"]), (1, 1, 0))
        self.assertEqual(b["contrainte_refusee"], 0)

    def test_bilan_sans_route_sure(self):
        etats = [{"t_s": 0, "horodatage": INSTANT, "alarme": ["couloir"], "dangereux": ["couloir"],
                  "personnes": {"chambre": 2, "hall2": 0}}]
        cas = evacuation.comparer_penalite(batiment(), etats)
        self.assertEqual(len(cas), 1)   # hall2 est vide
        b = evacuation.bilan_penalite(cas)
        self.assertEqual((b["pang_dans_le_feu"], b["sans_route_sure"]), (1, 1))
        self.assertEqual(b["distances_pang_sans_route_sure"], [1005.0])


class TestScenarioDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = ifcopenshell.open(str(RACINE / "duplex_TwinHypervisor.ifc"))
        geo = geometry.get_geometry(m)
        parametres = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))
        g, _ = graphe.construire_graphe(geo, m, RACINE / "observations.csv", parametres)
        cls.bilan = evacuation.bilan_penalite(evacuation.comparer_penalite(geo, graphe.rejouer(g)))

    def test_pang_traverse_le_feu_exactement_quand_il_n_y_a_plus_de_route_sure(self):
        b = self.bilan
        self.assertGreater(b["sans_route_sure"], 0)
        self.assertEqual(b["pang_dans_le_feu"], b["sans_route_sure"])
        self.assertEqual(b["avec_route_sure"], 0)
        self.assertTrue(all(d > 1000 for d in b["distances_pang_sans_route_sure"]))

    def test_f8_accepte_toutes_les_routes_de_la_contrainte_dure(self):
        self.assertEqual(self.bilan["contrainte_refusee"], 0)


if __name__ == "__main__":
    unittest.main()
