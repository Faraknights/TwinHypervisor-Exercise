"""Tests de M5.1 : rejeu des observations et mise à jour du graphe (algorithme 1 de Pang).

Lancement depuis la racine du dépôt :  python -m unittest discover tests
"""
import csv
import json
import unittest
from pathlib import Path

import ifcopenshell
from rdflib import XSD, Literal, URIRef

from twin import geometry, graphe
from twin.graphe import dynamique
from twin.graphe.vocabulaire import SSI, iri

RACINE = Path(__file__).resolve().parent.parent
IFC = RACINE / "duplex_TwinHypervisor.ifc"
OBSERVATIONS = RACINE / "observations.csv"
PARAMETRES = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))

ESPACE = URIRef("urn:espace")


class TestRegles(unittest.TestCase):
    """Les seuils sont des dépassements stricts (« dépasse » dans l'énoncé, « above » chez Pang)."""

    def evaluer(self, propriete, valeur):
        return dynamique.evaluer([(ESPACE, propriete, valeur)])

    def test_alarme_au_dela_de_0_0328(self):
        self.assertEqual(self.evaluer(SSI.SmokeObscuration, 0.0328)[0], set())
        self.assertEqual(self.evaluer(SSI.SmokeObscuration, 0.033)[0], {ESPACE})

    def test_danger_au_dela_de_60_degres(self):
        self.assertEqual(self.evaluer(SSI.Temperature, 60)[1], set())
        self.assertEqual(self.evaluer(SSI.Temperature, 60.1)[1], {ESPACE})

    def test_danger_au_dela_de_1000_ppm(self):
        self.assertEqual(self.evaluer(SSI.COConcentration, 1000)[1], set())
        self.assertEqual(self.evaluer(SSI.COConcentration, 1001)[1], {ESPACE})

    def test_fumee_seule_ne_rend_pas_dangereux(self):
        alarme, danger, _ = self.evaluer(SSI.SmokeObscuration, 5.0)
        self.assertEqual((alarme, danger), ({ESPACE}, set()))

    def test_comptage_des_cameras(self):
        self.assertEqual(self.evaluer(SSI.Occupancy, 3.0)[2], {ESPACE: 3})


class TestRejeuDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = ifcopenshell.open(str(IFC))
        cls.geo = geometry.get_geometry(m)
        cls.g, _ = graphe.construire_graphe(cls.geo, m, OBSERVATIONS, PARAMETRES)
        cls.violations_avant = graphe.valider(cls.g)[1]   # F3, F4 : pas de déploiement M4 dans ce test
        cls.etats = graphe.rejouer(cls.g)
        # Nom des espaces d'après les capteurs du scénario (SD_A103 -> A103)
        with open(OBSERVATIONS, encoding="utf-8") as f:
            cls.gid = {l["capteur"].split("_")[1]: l["espace_globalId"] for l in csv.DictReader(f)}

    def premier_instant(self, cle, nom):
        return next(e["t_s"] for e in self.etats if self.gid[nom] in e[cle])

    def test_un_etat_par_pas_de_10_s(self):
        self.assertEqual([e["t_s"] for e in self.etats], list(range(0, 601, 10)))

    def test_alarme_puis_danger_dans_la_cuisine(self):
        self.assertEqual(self.premier_instant("alarme", "A103"), 70)
        self.assertEqual(self.premier_instant("dangereux", "A103"), 120)

    def test_un_espace_dangereux_le_reste(self):
        for avant, apres in zip(self.etats, self.etats[1:]):
            self.assertLessEqual(set(avant["dangereux"]), set(apres["dangereux"]))

    def test_etat_final_dans_le_graphe(self):
        dangereux = set(self.g.subjects(SSI.hasStatus, SSI.Dangerous))
        self.assertEqual(dangereux, {iri("Espace", gid) for gid in self.etats[-1]["dangereux"]})
        self.assertEqual(len(dangereux), 9)
        cuisine = iri("Espace", self.gid["A103"])
        self.assertEqual(self.g.value(cuisine, SSI.statusTime),
                         Literal("2026-11-20T10:02:00Z", datatype=XSD.dateTime))
        self.assertEqual(self.g.value(cuisine, SSI.alarmTime),
                         Literal("2026-11-20T10:01:10Z", datatype=XSD.dateTime))
        # Un seul état par espace : l'état Normal initial est remplacé, pas complété
        for espace in dangereux:
            self.assertEqual(len(list(self.g.objects(espace, SSI.hasStatus))), 1)

    def test_personnes_mises_a_jour(self):
        self.assertEqual(self.etats[0]["personnes"][self.gid["A102"]], 2)
        self.assertEqual(self.etats[-1]["personnes"][self.gid["A102"]], 0)
        valeur = self.g.value(iri("Espace", self.gid["A202"]), SSI.peopleCount)
        self.assertEqual(valeur.toPython(), self.etats[-1]["personnes"][self.gid["A202"]])

    def test_rejeu_n_ajoute_aucune_violation(self):
        self.assertEqual(graphe.valider(self.g)[1], self.violations_avant)


if __name__ == "__main__":
    unittest.main()
