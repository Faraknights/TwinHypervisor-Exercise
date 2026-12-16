"""Tests du M6 sans le modèle : les outils sur le Duplex, et l'enchaînement routeur -> outil avec un faux modèle."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ifcopenshell
from rdflib.plugins.sparql import prepareQuery

from tests.test_iwcmc import erreurs_schema
from twin import geometry, graphe
from twin.agent import entites, llm, outils, questions
from twin.agent.outils import Contexte, ErreurOutil
from twin.agent.outils.commun import PREFIXES
from twin.agent.outils.sparql import filtre_agregat_en_having, replacer_regroupement, verifier_selection

RACINE = Path(__file__).resolve().parent.parent
PARAMETRES = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))
ESPACE = 'SELECT ?gid WHERE {{ ?e a bot:Space ; rdfs:label ?nom ; ssi:ifcGlobalId ?gid . FILTER({}) }}'
A202 = ESPACE.format('STRSTARTS(?nom, "A202")')
PARETO = {"front": [
    {"scenario": "avec jumeau, mu=0", "n_equipements": 1, "couverture": 0.44},
    {"scenario": "avec jumeau, mu=0", "n_equipements": 3, "couverture": 0.93},
    {"scenario": "sans jumeau, mu=0", "n_equipements": 2, "couverture": 0.95}]}


class TestOutilsDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m = ifcopenshell.open(str(RACINE / "duplex_TwinHypervisor.ifc"))
        geo = geometry.get_geometry(m)
        g, _ = graphe.construire_graphe(geo, m, RACINE / "observations.csv", PARAMETRES)
        with tempfile.TemporaryDirectory() as dossier:
            dossier = Path(dossier)
            graphe.ecrire(g, dossier / "kg.ttl")
            (dossier / "geometry.json").write_text(json.dumps(geo), encoding="utf-8")
            (dossier / "pareto.json").write_text(json.dumps(PARETO), encoding="utf-8")
            cls.ctx = Contexte(dossier / "kg.ttl", dossier / "geometry.json", dossier / "pareto.json")
        cls.gid = {nom.split(" –")[0]: gid for gid, nom in cls.ctx.noms.items() if nom.startswith(("A", "B"))}

    def noms(self, gids):
        return [self.ctx.noms[g].split(" –")[0] for g in gids]

    # sparql
    def test_objets_du_graphe_rendus_par_leur_globalid(self):
        reponse, requetes = outils.sparql(self.ctx, {"requete": ESPACE.format('STRSTARTS(?nom, "A101")')
                                                     .replace("SELECT ?gid", "SELECT ?e")})
        self.assertEqual(reponse, [self.gid["A101"]])
        self.assertEqual(len(requetes), 1)

    def test_une_seule_valeur_numerique_donne_un_nombre(self):
        reponse, _ = outils.sparql(self.ctx, {"requete": "SELECT (COUNT(?p) AS ?n) WHERE { ?p a ssi:Exit }"})
        self.assertEqual(reponse, 4.0)

    def test_requete_invalide(self):
        with self.assertRaises(ErreurOutil):
            outils.sparql(self.ctx, {"requete": "SELECT ?x WHERE { ?x"})

    def test_diagnostic_triplet_a_l_envers(self):
        texte = outils.diagnostic(self.ctx, "SELECT ?e WHERE { ?e a bot:Space . ?e bot:hasSpace ?n }")
        self.assertIn("à l'envers", texte)
        self.assertIn("?n bot:hasSpace ?e", texte)

    def test_diagnostic_filtre_qui_elimine_tout(self):
        texte = outils.diagnostic(self.ctx, 'SELECT ?e WHERE { ?e a bot:Space ; rdfs:label ?l . FILTER(?l = "zzz") }')
        self.assertIn('c\'est le filtre « FILTER(?l = "zzz") »', texte)

    # scenario
    def test_scenario(self):
        self.assertEqual(outils.scenario(self.ctx, {"demande": "premiere_alarme", "t_s": None})[0], 70)
        dangereux, _ = outils.scenario(self.ctx, {"demande": "dangereux", "t_s": 300})
        self.assertEqual(set(self.noms(dangereux)), {"A101", "A102", "A103", "A105", "A201"})
        occupes, _ = outils.scenario(self.ctx, {"demande": "occupes", "t_s": 300})
        self.assertEqual(set(self.noms(occupes)), {"A202", "A203"})

    def test_scenario_sans_instant(self):
        with self.assertRaises(ErreurOutil):
            outils.scenario(self.ctx, {"demande": "dangereux", "t_s": None})

    # evacuation
    def test_route_a_l_instant_de_l_alarme(self):
        espaces, _ = outils.evacuation_(self.ctx, {"requete_espace": A202, "instant": "alarme", "demande": "espaces"})
        self.assertEqual(self.noms(espaces), ["A202", "A201", "A105", "A101"])

    def test_plus_de_route_sure_a_180_s(self):
        t, _ = outils.evacuation_(self.ctx, {"requete_espace": A202, "instant": None, "demande": "instant_sans_route"})
        self.assertEqual(t, 180)
        espaces, _ = outils.evacuation_(self.ctx, {"requete_espace": A202, "instant": 200, "demande": "espaces"})
        self.assertEqual(espaces, [])

    def test_largeur_min_des_portes_franchies(self):
        portes, _ = outils.evacuation_(self.ctx, {"requete_espace": A202, "instant": None, "demande": "portes"})
        largeur, _ = outils.evacuation_(self.ctx, {"requete_espace": A202, "instant": None,
                                                    "demande": "largeur_min_porte"})
        largeurs = {p["globalId"]: p["largeur_m"] for p in self.ctx.geo["portes"]}
        self.assertEqual(largeur, min(largeurs[p] for p in portes))
        self.assertTrue(any(p["globalId"] == portes[-1] and p["sortie"] for p in self.ctx.geo["portes"]))

    def test_espace_ambigu(self):
        # Deux espaces s'appellent B202 : l'erreur les nomme pour que le modèle précise
        with self.assertRaisesRegex(ErreurOutil, "Bedroom 1.*Bedroom 2|Bedroom 2.*Bedroom 1"):
            outils.evacuation_(self.ctx, {"requete_espace": ESPACE.format('STRSTARTS(?nom, "B202")'),
                                          "instant": None, "demande": "espaces"})

    # pareto
    def test_pareto(self):
        commande = {"jumeau": True, "mu": 0, "demande": "noeuds_min", "couverture_min": 0.9, "noeuds": None}
        self.assertEqual(outils.pareto(self.ctx, commande)[0], 3)
        self.assertEqual(outils.pareto(self.ctx, {**commande, "couverture_min": 90})[0], 3)
        with self.assertRaises(ErreurOutil):
            outils.pareto(self.ctx, {**commande, "mu": 5})

    # shacl : le graphe de ce contexte n'a pas le déploiement du M4, seules F3 et F4 échouent
    def test_shacl_formes_violees(self):
        self.assertEqual(outils.shacl(self.ctx, {"demande": "formes_violees", "forme": ""})[0], ["F3", "F4"])
        self.assertEqual(outils.shacl(self.ctx, {"demande": "formes_violees", "forme": "F8"})[0], [])

    def test_shacl_noeuds_en_defaut(self):
        sans_detecteur, _ = outils.shacl(self.ctx, {"demande": "noeuds", "forme": "f3"})
        self.assertEqual(set(sans_detecteur), {e["globalId"] for e in self.ctx.geo["espaces"] if e["occupable"]})
        nombre, _ = outils.shacl(self.ctx, {"demande": "nombre", "forme": "F3"})
        self.assertEqual(nombre, len(sans_detecteur))
        with self.assertRaises(ErreurOutil):
            outils.shacl(self.ctx, {"demande": "conforme", "forme": ""})

    # enchaînement, avec un faux modèle : par défaut un seul essai, une commande fausse est un échec
    def test_un_seul_essai_par_defaut(self):
        reponses = iter([{"type": "question", "outil": "sparql"}, {"requete": "SELECT ?x WHERE { ?x"}])
        with mock.patch.object(questions.llm, "appeler", lambda *a, **k: (next(reponses), 10)):
            bilan = questions.repondre(self.ctx, "Combien de sorties ?", [])
        self.assertEqual((bilan["reponse"], bilan["iterations"]), (None, 2))
        self.assertIn("requête SPARQL invalide", bilan["erreur"])

    # avec plusieurs essais (ESSAIS_MAX > 1) : une première commande fausse, corrigée au second essai
    @mock.patch.object(questions, "ESSAIS_MAX", 3)
    def test_erreur_renvoyee_au_modele_puis_corrigee(self):
        reponses = iter([{"type": "question", "outil": "sparql"},
                         {"requete": "SELECT ?x WHERE { ?x"},
                         {"requete": "SELECT (COUNT(?p) AS ?n) WHERE { ?p a ssi:Exit }"}])
        vus = []

        def faux_modele(nom, echanges, schema, journal, temperature=0, graine=0):
            vus.append((echanges[-1]["content"], temperature))
            return next(reponses), 10

        with mock.patch.object(questions.llm, "appeler", faux_modele):
            bilan = questions.repondre(self.ctx, "Combien de sorties ?", [])
        self.assertEqual(bilan["reponse"], 4.0)
        self.assertEqual(bilan["iterations"], 3)
        self.assertIsNone(bilan["erreur"])
        self.assertIn("Erreur de l'outil", vus[-1][0])
        self.assertEqual([t for _, t in vus], [0, 0, questions.TEMPERATURE_NOUVEL_ESSAI])
        self.assertIn("Niveaux du bâtiment", vus[1][0])

    @mock.patch.object(questions, "ESSAIS_MAX", 3)
    def test_resultat_vide_renvoye_au_modele_qui_le_confirme(self):
        reponses = iter([{"type": "question", "outil": "sparql"},
                         {"requete": "SELECT ?gid WHERE { ?p a ssi:Exit ; ssi:width 99 ; ssi:ifcGlobalId ?gid }"},
                         {"requete": ""}])
        vus = []

        def faux_modele(nom, echanges, schema, journal, temperature=0, graine=0):
            vus.append(echanges[-1]["content"])
            return next(reponses), 10

        with mock.patch.object(questions.llm, "appeler", faux_modele):
            bilan = questions.repondre(self.ctx, "Quelles sorties font 99 m ?", [])
        self.assertEqual((bilan["reponse"], bilan["iterations"], bilan["erreur"]), ([], 3, None))
        self.assertTrue(vus[-1].endswith(questions.RESULTAT_VIDE))
        self.assertIn("Diagnostic : le triplet « ?p ssi:width", vus[-1])   # le triplet qui vide le résultat

    def test_answers_conformes_au_schema(self):
        reponses = iter([{"type": "question", "outil": "sparql"},
                         {"requete": "SELECT (COUNT(?p) AS ?n) WHERE { ?p a ssi:Exit }"},
                         {"type": "question", "outil": "scenario"}, {"demande": "occupes", "t_s": 300},
                         {"type": "autre", "outil": "aucun"}])
        questions_ = [{"id": "Q1", "question": "Combien de sorties ?", "type": "valeur"},
                      {"id": "Q2", "question": "Où sont les occupants à 300 s ?", "type": "ensemble"},
                      {"id": "Q3", "question": "Bonjour", "type": "valeur"}]
        schema = json.loads((RACINE / "schemas" / "answers.schema.json").read_text(encoding="utf-8"))
        with mock.patch.object(questions.llm, "appeler", lambda *a, **k: (next(reponses), 10)), \
                contextlib.redirect_stdout(io.StringIO()):
            lignes = questions.traiter_questions(self.ctx, questions_, [])
        self.assertEqual([l["reponse"] for l in lignes][0::2], [4.0, []])
        for ligne in lignes:
            self.assertEqual(erreurs_schema(ligne, schema), [], ligne)

    def test_demande_non_traitee_comme_question(self):
        with mock.patch.object(questions.llm, "appeler", lambda *a, **k: ({"type": "demande", "outil": "aucun"}, 5)):
            bilan = questions.repondre(self.ctx, "Retire les détecteurs.", [])
        self.assertEqual((bilan["type"], bilan["reponse"], bilan["iterations"]), ("demande", None, 1))


class TestGardeFousSparql(unittest.TestCase):
    """Réparations de syntaxe faites avant d'exécuter la requête du modèle : la requête réparée doit être valide."""

    def assertValide(self, requete):
        prepareQuery(PREFIXES + requete)

    def test_group_by_dans_le_where_replace_apres(self):
        requete = replacer_regroupement("SELECT ?t (COUNT(?e) AS ?n) WHERE { ?e a ?t . GROUP BY ?t }")
        self.assertEqual(requete, "SELECT ?t (COUNT(?e) AS ?n) WHERE { ?e a ?t } GROUP BY ?t")
        self.assertValide(requete)

    def test_group_by_d_une_sous_requete_intact(self):
        requete = "SELECT ?x WHERE { { SELECT ?x WHERE { ?x a ?t } GROUP BY ?x } }"
        self.assertEqual(replacer_regroupement(requete), requete)

    def test_agregat_dans_un_filter_devient_having(self):
        requete = filtre_agregat_en_having("SELECT ?e WHERE { ?e bot:containsElement ?d . FILTER(COUNT(?d) > 1) }")
        self.assertIn("GROUP BY ?e HAVING (COUNT(?d) > 1)", requete)
        self.assertNotIn("FILTER", requete)
        self.assertValide(requete)

    def test_filter_sans_agregat_intact(self):
        requete = 'SELECT ?e WHERE { ?e rdfs:label ?l . FILTER(?l = "A") }'
        self.assertEqual(filtre_agregat_en_having(requete), requete)

    def test_variable_du_select_non_liee(self):
        with self.assertRaisesRegex(ErreurOutil, r"\?gid"):
            verifier_selection("SELECT ?gid WHERE { ?e a bot:Space }")
        verifier_selection("SELECT ?gid WHERE { ?e ssi:ifcGlobalId ?gid }")


class TestJournal(unittest.TestCase):
    """Chaque appel au modèle est journalisé ; Ollama est remplacé par une fausse réponse."""

    def appel(self, contenu, journal, echanges):
        r = mock.Mock(prompt_eval_count=100, eval_count=5, load_duration=0, prompt_eval_duration=10 ** 9,
                      eval_duration=10 ** 9, message=mock.Mock(content=contenu))
        with mock.patch.object(llm.ollama, "chat", return_value=r):
            return llm.appeler("sparql", echanges, {}, journal)

    def test_appel_journalise(self):
        journal, echanges = [], [{"role": "user", "content": "Combien de sorties ?"}]
        commande, jetons = self.appel('{"requete": "SELECT"}', journal, echanges)
        self.assertEqual((commande, jetons), ({"requete": "SELECT"}, 105))
        entree = journal[0]
        self.assertEqual((entree["modele"], entree["prompt"], entree["reponse"]),
                         (llm.MODELE, "prompts/sparql.md", '{"requete": "SELECT"}'))
        # Le journal garde les messages de cet appel, pas la conversation qui continue après
        echanges.append({"role": "assistant", "content": "suite"})
        self.assertEqual(len(entree["messages"]), 1)

    def test_json_invalide_donne_none(self):
        self.assertEqual(self.appel("pas du JSON", [], [])[0], None)

    def test_ecriture_jsonl(self):
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "sous" / "journal.jsonl"
            llm.ecrire_journal([{"a": 1}, {"b": "é"}], chemin)
            self.assertEqual([json.loads(l) for l in chemin.read_text(encoding="utf-8").splitlines()],
                             [{"a": 1}, {"b": "é"}])


class TestFormeDesReponses(unittest.TestCase):
    def test_forme(self):
        self.assertEqual(questions.forme(3, "valeur"), 3)
        self.assertEqual(questions.forme([3.5], "valeur"), 3.5)
        self.assertEqual(questions.forme(None, "valeur"), [])
        self.assertEqual(questions.forme(None, "ensemble"), [])
        self.assertEqual(questions.forme(["a", "b"], "ensemble"), ["a", "b"])


class TestEntites(unittest.TestCase):
    """Liaison d'entités sur un petit bâtiment : identifiants tirés des données, jamais écrits à la main."""
    GEO = {"niveaux": [{"globalId": "n1", "nom": "Floor 1"}],
           "espaces": [{"globalId": "e1", "nom": "X101", "type": "Office"},
                       {"globalId": "e2", "nom": "X102", "type": "Office"},
                       {"globalId": "e3", "nom": "X103", "type": "Meeting Room"}]}

    def setUp(self):
        self.dico = entites.dictionnaire(self.GEO)

    def reconnues(self, question):
        return {e["variable"]: e["gids"] for e in entites.reconnaitre(self.dico, question)}

    def test_identifiants_reconnus_pas_les_noms_longs(self):
        # « Office » désigne deux espaces : c'est un type de pièce, pas un identifiant
        self.assertEqual(self.reconnues("Quels bureaux (Office) du niveau floor 1 touchent X103 ?"),
                         {"?niveau_Floor_1": {"n1"}, "?espace_X103": {"e3"}})

    def test_mot_dans_un_autre_mot_non_reconnu(self):
        self.assertEqual(self.reconnues("le bureau X1010 et les Offices"), {})

    def test_values_ajoute_seulement_pour_les_variables_employees(self):
        reconnues = entites.reconnaitre(self.dico, "X101 et Floor 1")
        requete = entites.lier("SELECT ?gid WHERE { ?espace_X101 ssi:ifcGlobalId ?gid }", reconnues)
        self.assertIn("WHERE { VALUES ?espace_X101 { <", requete)
        self.assertNotIn("?niveau_Floor_1", requete)
