"""Tests des chemins d'évacuation (Dijkstra). Lancer avec : python -m unittest discover tests"""
import json
import unittest
from pathlib import Path

from twin import evacuation

RACINE = Path(__file__).resolve().parents[1]


#Petit bâtiment au format de geometry.json : chambre -> couloir -> deux halls, chacun avec une sortie
#(la sortie du hall 1 est plus proche), plus un local isolé et un placard non occupable.
def batiment():
    espaces = ["chambre", "couloir", "hall1", "hall2", "isole", "placard"]
    return {
        "espaces": [{"globalId": e, "occupable": e != "placard"} for e in espaces],
        "liaisons": [
            {"de": "chambre", "vers": "couloir", "distance_de_vers_m": 4.0, "distance_vers_de_m": 1.0},
            {"de": "couloir", "vers": "hall1", "distance_de_vers_m": 3.0, "distance_vers_de_m": 1.0},
            {"de": "couloir", "vers": "hall2", "distance_de_vers_m": 3.0, "distance_vers_de_m": 1.0},
            {"de": "couloir", "vers": "placard", "distance_de_vers_m": 1.0, "distance_vers_de_m": 1.0},
        ],
        "portes": [
            {"globalId": "sortie_hall1", "espaces": ["hall1"], "sortie": True, "distance_sortie_m": 2.0},
            {"globalId": "sortie_hall2", "espaces": ["hall2"], "sortie": True, "distance_sortie_m": 5.0},
            {"globalId": "porte_interieure", "espaces": ["couloir", "hall1"], "sortie": False,
             "distance_sortie_m": None},
        ],
    }


class TestEvacuation(unittest.TestCase):

    def test_chemin_le_plus_court(self):
        chemin = evacuation.chemins_vers_sortie(batiment())["chambre"]
        self.assertEqual(chemin["espaces"], ["chambre", "couloir", "hall1"])
        self.assertEqual(chemin["sortie"], "sortie_hall1")
        # 4 (chambre -> couloir) + 3 (couloir -> hall1) + 2 (hall1 -> extérieur)
        self.assertAlmostEqual(chemin["distance_m"], 9.0)

    def test_distances_dans_le_sens_de_la_fuite(self):
        # Le sens inverse (couloir -> chambre = 1 m) ne doit pas être utilisé
        graphe = evacuation.graphe_circulation(batiment())
        self.assertEqual(graphe["chambre"]["couloir"]["poids"], 4.0)
        self.assertEqual(graphe["couloir"]["chambre"]["poids"], 1.0)

    def test_espace_sans_issue(self):
        self.assertIsNone(evacuation.chemins_vers_sortie(batiment())["isole"])

    def test_espaces_non_occupables_ignores(self):
        self.assertNotIn("placard", evacuation.chemins_vers_sortie(batiment()))

    def test_plusieurs_sorties_pour_un_espace(self):
        geo = batiment()
        geo["portes"].append({"globalId": "sortie_proche", "espaces": ["hall1"], "sortie": True,
                              "distance_sortie_m": 1.0})
        self.assertEqual(evacuation.chemins_vers_sortie(geo)["chambre"]["sortie"], "sortie_proche")

    def test_duplex(self):
        geo = json.loads((RACINE / "livrables" / "geometry.json").read_text(encoding="utf-8"))
        chemins = evacuation.chemins_vers_sortie(geo)
        niveau = {e["globalId"]: e["niveau_globalId"] for e in geo["espaces"]}
        sorties = {p["globalId"] for p in geo["portes"] if p["sortie"]}

        # Chaque espace occupable a un chemin qui finit par une vraie sortie
        for gid, chemin in chemins.items():
            self.assertIsNotNone(chemin, gid)
            self.assertIn(chemin["sortie"], sorties)
            self.assertEqual(chemin["espaces"][0], gid)

        # Chaque chemin se termine dans un espace qui a une sortie, même s'il part de l'étage
        niveaux_sorties = {niveau[p["espaces"][0]] for p in geo["portes"] if p["sortie"]}
        for chemin in chemins.values():
            self.assertIn(niveau[chemin["espaces"][-1]], niveaux_sorties)


if __name__ == "__main__":
    unittest.main()
