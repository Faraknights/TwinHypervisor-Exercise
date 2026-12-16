"""Tests des demandes de modification (audit_log.jsonl) sur le graphe déployé du Duplex, sans le modèle :
un faux modèle renvoie les commandes. Le graphe est celui que main.py écrit dans livrables/."""
import json
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from rdflib import RDF

from tests.test_iwcmc import erreurs_schema
from twin.agent import demandes
from twin.agent.outils import Contexte
from twin.graphe import validation
from twin.graphe.vocabulaire import SSI, iri

RACINE = Path(__file__).resolve().parent.parent
LIVRABLES = RACINE / "livrables"
VIDE = {"classe": "SafetyDevice", "relation": "situe_dans", "espaces": [], "niveau": "", "prefixe_nom": "",
        "nouvelle_classe": "", "destination": "", "instant_s": None, "route": "habituelle"}


def commande(operation, **champs):
    return {**VIDE, "operation": operation, **champs}


@unittest.skipUnless((LIVRABLES / "kg.ttl").exists(), "kg.ttl pas encore produit (lancer main.py)")
class TestDemandesDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = Contexte(LIVRABLES / "kg.ttl", LIVRABLES / "geometry.json", LIVRABLES / "pareto.json")
        # Les quatre demandes de l'exercice, telles que le modèle les traduit
        cls.lignes, cls.g = cls.traiter([
            commande("changer_type", classe="Detector", relation="couvre", espaces=["A103"],
                     nouvelle_classe="HeatDetector"),
            commande("deplacer", relation="couvre", espaces=["A201"], destination="A202"),
            commande("retirer", classe="Detector", niveau="Level 2"),
            commande("diriger_occupants", prefixe_nom="A", instant_s=200)])

    @classmethod
    def traiter(cls, commandes):
        suite = iter(commandes)
        a_traiter = [{"id": f"D{n + 1}", "demande": "…"} for n in range(len(commandes))]
        with mock.patch.object(demandes.llm, "appeler", lambda *a, **k: (next(suite), 10)):
            return demandes.traiter_demandes(cls.ctx, a_traiter, [])

    def decision(self, ligne):
        return ligne["decision"], ligne["formes_violees"], ligne["source"]

    def test_changement_de_type_accepte(self):
        self.assertEqual(self.decision(self.lignes[0]), ("acceptee", [], "llm"))
        self.assertEqual((self.lignes[0]["triplets_ajoutes"], self.lignes[0]["triplets_retires"]), (1, 1))

    def test_deplacement_qui_decouvre_un_espace_refuse_par_f3(self):
        self.assertEqual(self.decision(self.lignes[1]), ("refusee", ["F3"], "veto_symbolique"))
        self.assertEqual((self.lignes[1]["triplets_ajoutes"], self.lignes[1]["triplets_retires"]), (0, 0))
        self.assertIn("A201", self.lignes[1]["justification"])

    def test_retrait_adapte_en_detecteurs_de_chaleur(self):
        self.assertEqual(self.decision(self.lignes[2]), ("acceptee_avec_adaptation", ["F3"], "regle"))
        niveau = next(iri("Niveau", n["globalId"]) for n in self.ctx.geo["niveaux"] if n["nom"] == "Level 2")
        self.assertEqual({t for d in self.g.subjects(SSI.onStorey, niveau) for t in self.g.objects(d, RDF.type)
                          if t in (SSI.SmokeDetector, SSI.HeatDetector)}, {SSI.HeatDetector})

    def test_route_habituelle_dans_le_feu_refusee_par_f8(self):
        self.assertEqual(self.decision(self.lignes[3]), ("refusee", ["F8"], "veto_symbolique"))
        self.assertIn("A202", self.lignes[3]["action"])

    def test_graphe_final_conforme(self):
        conforme, violations = validation.valider(self.g)
        self.assertTrue(conforme, violations)

    def test_lignes_conformes_au_schema(self):
        schema = json.loads((RACINE / "schemas" / "audit_log.schema.json").read_text(encoding="utf-8"))
        for ligne in self.lignes:
            self.assertEqual(erreurs_schema(ligne, schema), [], ligne)
            datetime.fromisoformat(ligne["horodatage"])

    def test_route_acceptee_avant_le_feu(self):
        lignes, g = self.traiter([commande("diriger_occupants", espaces=["A202"], instant_s=0)])
        self.assertEqual(self.decision(lignes[0]), ("acceptee", [], "llm"))
        self.assertGreater(lignes[0]["triplets_ajoutes"], 0)
        self.assertTrue(set(g.subjects(RDF.type, SSI.EvacuationRoute)))

    def test_demandes_appliquees_dans_l_ordre(self):
        # La seconde demande ne trouve le détecteur de chaleur que si la première a été appliquée
        lignes, _ = self.traiter([
            commande("changer_type", classe="Detector", relation="couvre", espaces=["A103"],
                     nouvelle_classe="HeatDetector"),
            commande("changer_type", classe="HeatDetector", relation="couvre", espaces=["A103"],
                     nouvelle_classe="SmokeDetector")])
        self.assertEqual([l["decision"] for l in lignes], ["acceptee", "acceptee"])

    def test_commande_inutilisable_refusee_sans_modification(self):
        lignes, g = self.traiter([commande("autre"), commande("retirer", classe="Detector", espaces=["Z999"])])
        self.assertEqual([self.decision(l) for l in lignes], [("refusee", [], "regle")] * 2)
        self.assertIn("espace inconnu : Z999", lignes[1]["justification"])
        self.assertEqual(len(g), len(self.ctx.g))


if __name__ == "__main__":
    unittest.main()
