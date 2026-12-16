"""Tests de M2 (ontologie et graphe de connaissances) sur le Duplex de l'exercice.

Lancement depuis la racine du dépôt :  python -m unittest discover tests
"""
import csv
import json
import unittest
from pathlib import Path

import ifcopenshell
from rdflib import RDF, Graph, Literal

from twin import geometry, graphe
from twin.graphe import observations, validation
from twin.graphe.vocabulaire import BOT, SOSA, SSI

RACINE = Path(__file__).resolve().parent.parent
IFC = RACINE / "duplex_TwinHypervisor.ifc"
OBSERVATIONS = RACINE / "observations.csv"
PARAMETRES = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))
IFC_ELECTRIQUE = RACINE / "maquettes_test" / "duplex_elec" / "Duplex_Electrical_20121207.ifc"

PREFIXES = """PREFIX ssi: <https://ligm.univ-eiffel.fr/twinhypervisor/ssi#>
PREFIX bot: <https://w3id.org/bot#>
PREFIX sosa: <http://www.w3.org/ns/sosa/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""


class TestOntologie(unittest.TestCase):
    def test_extension_ne_contredit_pas_le_socle(self):
        # L'exemple conforme du kit doit le rester avec notre extension
        exemple = Graph().parse(RACINE / "ontologie" / "exemple_minimal.ttl")
        conforme, violations = validation.valider(exemple)
        self.assertTrue(conforme, violations)


class TestGrapheDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m = ifcopenshell.open(str(IFC))
        cls.geo = geometry.get_geometry(cls.m)
        cls.g, cls.bilan = graphe.construire_graphe(cls.geo, cls.m, OBSERVATIONS, PARAMETRES)

    def compte(self, requete):
        return int(next(iter(self.g.query(PREFIXES + requete)))[0])

    # M2.2 - niveaux, espaces, liaisons, distances
    def test_niveaux_et_espaces(self):
        self.assertEqual(len(set(self.g.subjects(RDF.type, BOT.Storey))), len(self.geo["niveaux"]))
        self.assertEqual(len(set(self.g.subjects(RDF.type, BOT.Space))), len(self.geo["espaces"]))

    def test_liaisons_symetriques_et_distances_dans_les_deux_sens(self):
        self.assertEqual(len(set(self.g.subjects(RDF.type, SSI.EvacuationDistance))), 2 * len(self.geo["liaisons"]))
        asymetriques = self.compte("SELECT (COUNT(*) AS ?n) WHERE { ?a ssi:isConnectedTo ?b . "
                                   "FILTER NOT EXISTS { ?b ssi:isConnectedTo ?a } }")
        self.assertEqual(asymetriques, 0)

    def test_sorties(self):
        sorties = [p for p in self.geo["portes"] if p["sortie"]]
        self.assertEqual(len(set(self.g.subjects(RDF.type, SSI.Exit))), len(sorties))

    def test_escaliers_au_bon_niveau(self):
        # L'escalier B est rattaché à « Roof » dans l'IFC (anomalie) : le graphe doit le mettre à Level 1
        self.assertEqual(self.bilan["escaliers"], 2)
        niveaux = {str(r.nom) for r in self.g.query(PREFIXES +
                   "SELECT ?nom WHERE { ?s a ssi:Stair ; ssi:onStorey ?n . ?n rdfs:label ?nom }")}
        self.assertEqual(niveaux, {"Level 1"})
        sans_espace = self.compte("SELECT (COUNT(*) AS ?n) WHERE { ?s a ssi:Stair . "
                                  "FILTER NOT EXISTS { ?e bot:containsElement ?s } }")
        self.assertEqual(sans_espace, 0)

    def test_largeur_de_chaque_porte(self):
        portes = set(self.g.subjects(RDF.type, SSI.Door)) | set(self.g.subjects(RDF.type, SSI.Exit))
        self.assertEqual({p for p in portes if self.g.value(p, SSI.width) is None}, set())
        for porte in portes:
            ifc = self.m.by_guid(str(self.g.value(porte, SSI.ifcGlobalId)))
            self.assertAlmostEqual(float(self.g.value(porte, SSI.width)), ifc.OverallWidth, places=3)

    def test_nom_et_nom_long_ifc_separes(self):
        # Les deux espaces nommés B202 (anomalie) gardent chacun leur nom long
        b202 = self.g.query(PREFIXES + 'SELECT ?long WHERE { ?e ssi:ifcName "B202" ; ssi:ifcLongName ?long }')
        self.assertEqual(sorted(str(r.long) for r in b202), ["Bedroom 1", "Bedroom 2"])
        sans_nom = self.compte("SELECT (COUNT(?e) AS ?n) WHERE { ?e a bot:Space . FILTER NOT EXISTS { ?e ssi:ifcName ?x } }")
        self.assertEqual(sans_nom, 0)

    def test_surface_gsa_differente_de_la_surface_calculee(self):
        # A102 : 30,14 m² déclarés dans l'IFC (GSA BIM Area), 27,66 m² calculés sur le contour au sol (M1.1)
        self.assertEqual(self.bilan["espaces_avec_surface_gsa"], len(self.geo["espaces"]))
        a102 = next(e for e in self.geo["espaces"] if e["nom"] == "A102")
        espace = next(self.g.subjects(SSI.ifcGlobalId, Literal(a102["globalId"])))
        self.assertAlmostEqual(float(self.g.value(espace, SSI.gsaBimArea)), 30.142, places=3)
        self.assertAlmostEqual(float(self.g.value(espace, SSI.area)), a102["surface_m2"], places=3)

    # M2.3 - observations SOSA
    def test_toutes_les_observations_sont_ecrites(self):
        with open(OBSERVATIONS, encoding="utf-8") as f:
            attendues = sum(1 for l in csv.DictReader(f) if l["type"] in observations.CAPTEURS)
        self.assertEqual(self.bilan["observations"], attendues)
        self.assertEqual(len(set(self.g.subjects(RDF.type, SOSA.Observation))), attendues)

    def test_observation_complete(self):
        incompletes = self.compte("""SELECT (COUNT(*) AS ?n) WHERE { ?o a sosa:Observation .
            FILTER NOT EXISTS { ?o sosa:madeBySensor ?c ; sosa:hasSimpleResult ?v ; sosa:resultTime ?t ;
                                   sosa:observedProperty ?p ; sosa:hasFeatureOfInterest ?e ; ssi:unit ?u } }""")
        self.assertEqual(incompletes, 0)

    def test_capteurs_iot_ne_sont_pas_des_detecteurs_ssi(self):
        # Sinon F3/F6 les compteraient comme le déploiement SSI
        capteurs = set(self.g.objects(None, SOSA.madeBySensor))
        detecteurs = set(self.g.subjects(RDF.type, SSI.SmokeDetector))
        self.assertTrue(capteurs)
        self.assertEqual(capteurs & detecteurs, set())

    def test_etat_initial_normal(self):
        self.assertEqual(len(set(self.g.subjects(SSI.hasStatus, SSI.Normal))), len(self.geo["espaces"]))

    # M2.4 - formes publiques : seules F3 et F4 (équipements SSI, déployés en M4) peuvent encore échouer
    def test_formes_publiques_hors_equipements(self):
        _, violations = validation.valider(self.g)
        autres = [m for m in violations if not m.startswith(("F3", "F4"))]
        self.assertEqual(autres, [])

    def test_f1_f2_f7_detectent_une_erreur(self):
        # Un graphe fautif : espace sans GlobalId (F1), porte qui ne relie rien (F2), distance nulle (F7)
        fautif = Graph()
        fautif += self.g
        espace = next(fautif.subjects(RDF.type, BOT.Space))
        fautif.remove((espace, SSI.ifcGlobalId, None))
        porte = next(p for p in fautif.subjects(RDF.type, SSI.Door) if (p, RDF.type, SSI.Exit) not in fautif)
        fautif.remove((porte, SSI.connects, None))
        distance = next(fautif.subjects(RDF.type, SSI.EvacuationDistance))
        fautif.set((distance, SSI.hasDistance, Literal(0)))
        _, violations = validation.valider(fautif)
        self.assertTrue({"F1", "F2", "F7"} <= {m.split(" :")[0] for m in violations}, violations)


@unittest.skipUnless(IFC_ELECTRIQUE.exists(), "maquette électrique du Duplex (WBDG) absente")
class TestEquipementsIfc(unittest.TestCase):
    """Les détecteurs de la maquette électrique du Duplex sont exportés en IfcFlowController :
    ils doivent être reconnus par leur nom et placés dans les espaces du Duplex."""

    @classmethod
    def setUpClass(cls):
        geo = geometry.get_geometry(ifcopenshell.open(str(IFC)))
        m = ifcopenshell.open(str(IFC_ELECTRIQUE))
        cls.g, cls.bilan = graphe.construire_graphe(geo, m, OBSERVATIONS, PARAMETRES)

    def test_six_detecteurs_places(self):
        detecteurs = set(self.g.subjects(RDF.type, SSI.SmokeDetector))
        self.assertEqual(len(detecteurs), 6)
        self.assertEqual(self.bilan["equipements_ifc"], 6)
        for d in detecteurs:
            self.assertIn((d, SSI.isLocatedIn, None), self.g)
            self.assertIn((d, SSI.onStorey, None), self.g)


if __name__ == "__main__":
    unittest.main()
