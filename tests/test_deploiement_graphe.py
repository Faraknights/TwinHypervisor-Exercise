"""Tests du M4.4 : le déploiement SSI du Duplex écrit dans le graphe respecte F3 à F6,
et chaque forme détecte bien un déploiement fautif.

Lancement depuis la racine du dépôt :  python -m unittest discover tests
"""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

import ifcopenshell
from rdflib import RDF, Literal
from rdflib.namespace import XSD

from twin import geometry, graphe, ssi, voxels
from twin.evacuation import chemins_vers_sortie
from twin.graphe import validation
from twin.graphe.deploiement import noeud_equipement
from twin.graphe.vocabulaire import SSI
from twin.iwcmc import materiaux

RACINE = Path(__file__).resolve().parent.parent
IFC = RACINE / "duplex_TwinHypervisor.ifc"
OBSERVATIONS = RACINE / "observations.csv"
PARAMETRES = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))


class TestDeploiementDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = ifcopenshell.open(str(IFC))
        cls.geo = geometry.get_geometry(m)
        with tempfile.TemporaryDirectory() as dossier:
            vox, _ = voxels.run(m, cls.geo, dossier, PARAMETRES["pas_grille_m"])
            pertes = materiaux.carte_pertes(vox, materiaux.categories_elements(m, vox), avec_jumeau=True)
            r = ssi.run(cls.geo, vox, chemins_vers_sortie(cls.geo), pertes, PARAMETRES, RACINE / "parametres.json",
                        dossier, Path(dossier) / "devices.json")
        cls.equipements = r["devices"]["equipements"]
        cls.g, _ = graphe.construire_graphe(cls.geo, m, OBSERVATIONS, PARAMETRES)
        cls.bilan = graphe.ajouter_deploiement(cls.g, cls.geo, cls.equipements, r["cellules"],
                                               r["cameras"]["vue_par_camera"], r["reseau"]["liens"])

    def violations_apres(self, retirer=(), ajouter=()):
        """Violations du graphe modifié ; le graphe est remis en état ensuite."""
        for t in retirer:
            self.g.remove(t)
        for t in ajouter:
            self.g.add(t)
        try:
            return validation.valider(self.g)[1]
        finally:
            for t in ajouter:
                self.g.remove(t)
            for t in retirer:
                self.g.add(t)

    def premier(self, type_equipement):
        return next(e for e in self.equipements if e["type"] == type_equipement)

    def noeud(self, equipement):
        return noeud_equipement(equipement)

    def test_formes_publiques_conformes(self):
        conforme, violations = validation.valider(self.g)
        self.assertTrue(conforme, violations)

    def test_tous_les_equipements_et_chemins_sont_ecrits(self):
        nb_equipements, nb_chemins = self.bilan
        self.assertEqual(nb_equipements, len(self.equipements))
        self.assertEqual(nb_chemins, sum(e["occupable"] for e in self.geo["espaces"]))
        for e in self.equipements:
            self.assertIn((self.noeud(e), SSI.onStorey, None), self.g)

    def test_f3_espace_sans_detecteur(self):
        espace = self.premier("SmokeDetector")["espace_globalId"]
        couvrent = [t for t in self.g.triples((None, SSI.coversSpace, None)) if str(t[2]).endswith(espace)]
        self.assertTrue(any(m.startswith("F3") for m in self.violations_apres(retirer=couvrent)))

    def test_f4_declencheur_trop_loin(self):
        d = self.noeud(self.premier("ManualCallPoint"))
        distance = next(self.g.triples((d, SSI.distanceToExit, None)))
        loin = (d, SSI.distanceToExit, Literal(Decimal("50"), datatype=XSD.decimal))
        self.assertTrue(any(m.startswith("F4") for m in self.violations_apres([distance], [loin])))

    def test_f5_couverture_insuffisante(self):
        chemin = next(self.g.subjects(RDF.type, SSI.EvacuationPath))
        couverture = next(self.g.triples((chemin, SSI.coverageRatio, None)))
        faible = (chemin, SSI.coverageRatio, Literal(Decimal("0.5"), datatype=XSD.decimal))
        self.assertTrue(any(m.startswith("F5") for m in self.violations_apres([couverture], [faible])))

    def test_f6_zone_sur_deux_niveaux(self):
        detecteurs = [e for e in self.equipements if e["type"] == "SmokeDetector"]
        a = detecteurs[0]
        b = next(e for e in detecteurs if e["zone_detection"] != a["zone_detection"])
        zone_b = next(self.g.triples((self.noeud(b), SSI.inDetectionZone, None)))
        dans_zone_a = (self.noeud(b), SSI.inDetectionZone, next(self.g.objects(self.noeud(a), SSI.inDetectionZone)))
        violations = self.violations_apres([zone_b], [dans_zone_a])
        self.assertTrue(any("plusieurs niveaux" in m for m in violations), violations)


if __name__ == "__main__":
    unittest.main()
