"""Tests de M5.2 : stratégie 1 (statique) et stratégie 2 (graphe dynamique). Lancer avec : python -m unittest discover tests"""
import csv
import json
import tempfile
import unittest
from pathlib import Path

import ifcopenshell

from tests.test_evacuation import batiment
from twin import evacuation, geometry, graphe

RACINE = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((RACINE / "schemas" / "evacuation_dynamique.schema.json").read_text(encoding="utf-8"))


#Champs obligatoires et types du schéma (jsonschema n'est pas installé : vérification à la main)
def verifier_schema(test, ligne):
    types = {"integer": (int,), "string": (str,), "array": (list,), "number": (int, float), "null": (type(None),)}
    for champ in SCHEMA["required"]:
        test.assertIn(champ, ligne)
    for champ, regle in SCHEMA["properties"].items():
        if "enum" in regle:
            test.assertIn(ligne[champ], regle["enum"])
            continue
        attendus = regle["type"] if isinstance(regle["type"], list) else [regle["type"]]
        test.assertIsInstance(ligne[champ], sum((types[t] for t in attendus), ()))


#États au format de graphe.rejouer : pas d'alarme à 0 s, le hall 1 en feu à 10 s
def etats():
    return [{"t_s": 0, "alarme": [], "dangereux": [], "personnes": {"chambre": 2, "hall2": 0}},
            {"t_s": 10, "alarme": ["hall1"], "dangereux": ["hall1"], "personnes": {"chambre": 2, "hall2": 0}}]


class TestRouteSure(unittest.TestCase):
    def setUp(self):
        self.graphe = evacuation.graphe_circulation(batiment())

    def test_sans_danger_comme_le_chemin_statique(self):
        route = evacuation.route_sure(self.graphe, "chambre", set())
        statique = evacuation.chemins_vers_sortie(batiment())["chambre"]
        self.assertEqual(route, statique)

    def test_detour_autour_d_un_espace_dangereux(self):
        route = evacuation.route_sure(self.graphe, "chambre", {"hall1"})
        self.assertEqual(route["espaces"], ["chambre", "couloir", "hall2"])
        self.assertEqual(route["sortie"], "sortie_hall2")
        self.assertAlmostEqual(route["distance_m"], 4 + 3 + 5)

    def test_aucune_route_sure(self):
        self.assertIsNone(evacuation.route_sure(self.graphe, "chambre", {"couloir"}))

    def test_depart_dangereux(self):
        self.assertIsNone(evacuation.route_sure(self.graphe, "chambre", {"chambre"}))


class TestComparer(unittest.TestCase):
    def setUp(self):
        self.lignes = evacuation.comparer(batiment(), etats())

    def test_une_ligne_par_pas_espace_occupe_et_strategie(self):
        # hall2 est vide : pas de ligne ; chambre : 2 pas x 2 stratégies
        self.assertEqual([(l["t_s"], l["espace_globalId"], l["strategie"]) for l in self.lignes],
                         [(0, "chambre", 1), (0, "chambre", 2), (10, "chambre", 1), (10, "chambre", 2)])

    def test_strategie_1_ignore_le_feu_et_strategie_2_le_contourne(self):
        s1, s2 = self.lignes[2], self.lignes[3]
        self.assertEqual(s1["route"], ["chambre", "couloir", "hall1"])
        self.assertEqual(s2["route"], ["chambre", "couloir", "hall2"])
        self.assertEqual(s2["espaces_dangereux"], ["hall1"])

    def test_pas_d_alarme_pas_d_evacuation(self):
        self.assertTrue(self.lignes[0]["action_recommandee"].startswith("Pas d'alarme"))
        self.assertTrue(self.lignes[3]["action_recommandee"].startswith("Évacuer"))

    def test_champs_du_schema(self):
        for ligne in self.lignes:
            verifier_schema(self, ligne)

    def test_ecriture_jsonl(self):
        # M5.4 : une ligne JSON par ligne, relue à l'identique et conforme au schéma
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "evacuation_dynamique.jsonl"
            evacuation.ecrire(self.lignes, chemin)
            relues = [json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(relues, self.lignes)
        for ligne in relues:
            verifier_schema(self, ligne)

    def test_bilan(self):
        b = evacuation.bilan(self.lignes)
        self.assertEqual(b["dans_le_feu"], [{"t_s": 10, "espace_globalId": "chambre", "personnes": 2}])
        self.assertEqual(b["sans_route_sure"], [])
        self.assertEqual(b["detours"], [{"t_s": 10, "espace_globalId": "chambre", "personnes": 2, "detour_m": 3.0}])


class TestScenarioDuplex(unittest.TestCase):
    """A202 et A203 (étage du logement A) : dès que A101 et A102 sont en feu (180 s), plus aucune sortie sûre."""

    @classmethod
    def setUpClass(cls):
        m = ifcopenshell.open(str(RACINE / "duplex_TwinHypervisor.ifc"))
        geo = geometry.get_geometry(m)
        parametres = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))
        g, _ = graphe.construire_graphe(geo, m, RACINE / "observations.csv", parametres)
        cls.bilan = evacuation.bilan(evacuation.comparer(geo, graphe.rejouer(g)))
        with open(RACINE / "observations.csv", encoding="utf-8") as f:
            cls.nom = {l["espace_globalId"]: l["capteur"].split("_")[1] for l in csv.DictReader(f)}

    def test_strategie_1_envoie_dans_le_feu_des_180_s(self):
        cas = self.bilan["dans_le_feu"]
        self.assertEqual(cas[0]["t_s"], 180)
        self.assertEqual({self.nom[c["espace_globalId"]] for c in cas}, {"A202", "A203"})

    def test_strategie_2_sans_route_sure_aux_memes_instants(self):
        pas = lambda cle: [(c["t_s"], c["espace_globalId"]) for c in self.bilan[cle]]
        self.assertEqual(pas("sans_route_sure"), pas("dans_le_feu"))

    def test_aucun_detour_possible_dans_le_duplex(self):
        self.assertEqual(self.bilan["detours"], [])


if __name__ == "__main__":
    unittest.main()
