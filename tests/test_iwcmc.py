"""Tests du M3 (reproduction IWCMC 2024). Lancer avec : python -m unittest discover tests"""
import json
import unittest
from pathlib import Path

import ifcopenshell
import networkx as nx
import numpy as np

from twin import iwcmc, voxels
from twin.iwcmc import connexite, materiaux, score
from twin.iwcmc.parametres import E_TX, N_MAX, PERTE_MATERIAU, PL0, S_RX
from twin.iwcmc.prep_nsga import PrepNsga, distance_de_foule, premier_front
from twin.iwcmc.propagation import Environnement

RACINE = Path(__file__).resolve().parents[1]


#Couloir de 20 voxels de 0,5 m avec un mur d'un voxel au milieu (i = 10), au format de voxels.json
def couloir(avec_mur=True):
    vox = {
        "origine_m": [0.0, 0.0, 0.0],
        "taille_voxel_m": [0.5, 0.5, 0.5],
        "dimensions": [20, 1, 1],
        "elements": [{"globalId": "mur", "type": "IfcWall", "nom": "mur"}],
        "obstacles": [[10, 0, 0, 0]] if avec_mur else [],
        "positions_autorisees": {"RDC": [[x + 0.25, 0.25, 0.25] for x in (0.0, 1.0, 2.0, 7.0, 8.0, 9.0)]},
    }
    return vox


class TestPropagation(unittest.TestCase):

    def test_perte_en_espace_libre(self):
        vox = couloir(avec_mur=False)
        env = Environnement(vox, materiaux.carte_pertes(vox, [], avec_jumeau=True))
        perte = env.perte_trajet([0.25, 0.25, 0.25])
        # 10 voxels plus loin = 5 m : PL0 + 20 log 5, sans obstacle
        self.assertAlmostEqual(perte[10], PL0 + 20 * np.log10(5.0), places=6)

    def test_mur_ajoute_sa_perte_par_cm(self):
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["mur_beton"], avec_jumeau=True))
        perte = env.perte_trajet([0.25, 0.25, 0.25])
        # Le voxel 11 est juste derrière le mur (numéro 10 parmi les voxels d'air)
        attendu = PL0 + 20 * np.log10(5.5) + 50 * PERTE_MATERIAU["mur_beton"]
        self.assertAlmostEqual(perte[10], attendu, delta=1.0)

    def test_sans_jumeau_plus_absorbant(self):
        vox = couloir()
        avec = Environnement(vox, materiaux.carte_pertes(vox, ["mur_beton"], avec_jumeau=True))
        sans = Environnement(vox, materiaux.carte_pertes(vox, ["mur_beton"], avec_jumeau=False))
        depart = [0.25, 0.25, 0.25]
        self.assertTrue(np.all(sans.perte_trajet(depart) >= avec.perte_trajet(depart)))


class TestZoneACouvrir(unittest.TestCase):

    def test_seulement_l_air_des_espaces_occupables(self):
        # Grille 4 x 2 x 2 de voxels de 1 m ; une pièce occupable sur x de 0 à 2, haute de 1 m,
        # et un placard non occupable sur x de 2 à 4
        vox = {"origine_m": [0.0, 0.0, 0.0], "taille_voxel_m": [1.0, 1.0, 1.0], "dimensions": [4, 2, 2]}
        geo = {
            "niveaux": [{"globalId": "rdc", "altitude_m": 0.0}],
            "espaces": [
                {"occupable": True, "niveau_globalId": "rdc", "hauteur_m": 1.0,
                 "polygone_xy": [[0, 0], [2, 0], [2, 2], [0, 2]]},
                {"occupable": False, "niveau_globalId": "rdc", "hauteur_m": 1.0,
                 "polygone_xy": [[2, 0], [4, 0], [4, 2], [2, 2]]},
            ],
        }
        zone = voxels.voxels_dans_espaces_occupables(vox, geo)
        # Seulement x = 0 ou 1 (la pièce), et z = 0 (le centre à 0,5 m est sous le plafond à 1 m)
        self.assertEqual(sorted(map(tuple, np.argwhere(zone))), [(0, 0, 0), (0, 1, 0), (1, 0, 0), (1, 1, 0)])

    def test_environnement_restreint_a_la_zone(self):
        vox = couloir()
        pertes = materiaux.carte_pertes(vox, ["mur_beton"], avec_jumeau=True)
        zone = np.zeros(vox["dimensions"], dtype=bool)
        zone[:5] = True
        env = Environnement(vox, pertes, zone)
        # Seuls les 5 voxels d'air de la zone sont à couvrir ; les ondes traversent toujours le reste
        self.assertEqual(len(env.centres), 5)
        tout = Environnement(vox, pertes)
        self.assertAlmostEqual(env.perte_trajet([9.25, 0.25, 0.25])[0], tout.perte_trajet([9.25, 0.25, 0.25])[0])


class TestScore(unittest.TestCase):

    def test_couverture_entre_0_et_1(self):
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["placo"], avec_jumeau=True))
        couverture, qualite = score.mesures(env, [[0.25, 0.25, 0.25]])
        self.assertGreater(couverture, 0)
        self.assertLessEqual(couverture, 1)
        self.assertTrue(S_RX <= qualite <= E_TX)

    def test_ajouter_un_appareil_ne_baisse_pas_le_score(self):
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["placo"], avec_jumeau=True))
        un = score.f_obj(env, [[0.25, 0.25, 0.25]])
        deux = score.f_obj(env, [[0.25, 0.25, 0.25], [9.25, 0.25, 0.25]])
        self.assertGreaterEqual(deux, un)


class TestConnexite(unittest.TestCase):

    def test_graphes_connus(self):
        self.assertEqual(connexite.connectivite(nx.complete_graph(4)), 3)
        self.assertEqual(connexite.connectivite(nx.path_graph(3)), 1)
        self.assertEqual(connexite.connectivite(nx.cycle_graph(4)), 2)
        deux_morceaux = nx.Graph([(0, 1), (2, 3)])
        self.assertEqual(connexite.connectivite(deux_morceaux), 0)
        un_seul = nx.Graph()
        un_seul.add_node(0)
        self.assertEqual(connexite.connectivite(un_seul), 0)

    def test_mu_3_demande_4_appareils(self):
        vox = couloir(avec_mur=False)
        env = Environnement(vox, materiaux.carte_pertes(vox, [], avec_jumeau=True))
        trois = [[0.25, 0.25, 0.25], [1.25, 0.25, 0.25], [2.25, 0.25, 0.25]]
        self.assertFalse(connexite.respecte(env, trois, 3))
        self.assertTrue(connexite.respecte(env, trois + [[3.25, 0.25, 0.25]], 3))


class TestPrepNsga(unittest.TestCase):

    def test_front_de_pareto(self):
        objectifs = [(1, 10.0), (2, 15.0), (2, 12.0), (3, 14.0), (3, 20.0)]
        self.assertEqual(premier_front(objectifs, range(5)), [0, 1, 4])

    def test_distance_de_foule_garde_les_extremes(self):
        distances = distance_de_foule([(1, 10.0), (2, 15.0), (3, 20.0)])
        self.assertEqual(distances[0], np.inf)
        self.assertEqual(distances[2], np.inf)
        self.assertLess(distances[1], np.inf)

    def test_population_respecte_la_contrainte(self):
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["placo"], avec_jumeau=True))
        algo = PrepNsga(env, vox["positions_autorisees"], mu=1, rng=np.random.default_rng(0))
        population = algo.lancer(n_it=5, n_pop=6, n_mu=10)
        self.assertTrue(population)
        for individu in population:
            self.assertTrue(1 <= len(individu) <= N_MAX)
            self.assertTrue(connexite.respecte(env, algo.coordonnees(individu), 1))

    def test_limite_de_temps(self):
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["placo"], avec_jumeau=True))
        algo = PrepNsga(env, vox["positions_autorisees"], mu=0, rng=np.random.default_rng(0))
        algo.lancer(n_it=50, n_pop=4, n_mu=5, temps_max=0)
        self.assertEqual(algo.iterations_faites, 0)
        algo.lancer(n_it=3, n_pop=4, n_mu=5, temps_max=60)
        self.assertEqual(algo.iterations_faites, 3)

    def test_limite_de_temps_au_milieu_d_une_iteration(self):
        # Le temps s'écoule après 3 mutations : l'itération en cours s'arrête là, sans attendre ses 1000 mutations
        vox = couloir()
        env = Environnement(vox, materiaux.carte_pertes(vox, ["placo"], avec_jumeau=True))
        algo = PrepNsga(env, vox["positions_autorisees"], mu=0, rng=np.random.default_rng(0))
        mutations = []
        muter = algo.muter
        algo.muter = lambda individu: mutations.append(1) or muter(individu)
        algo.temps_ecoule = lambda: len(mutations) >= 3
        population = algo.lancer(n_it=50, n_pop=4, n_mu=1000, temps_max=60)
        self.assertEqual(len(mutations), 3)
        self.assertEqual(algo.iterations_faites, 1)
        self.assertTrue(population)


#Vérification minimale d'un JSON Schema (type, enum, oneOf, required, properties, items), jsonschema n'étant pas installé
TYPES = {"object": dict, "array": list, "string": str, "number": (int, float), "integer": int, "boolean": bool,
         "null": type(None)}

def erreurs_schema(valeur, schema, chemin="$"):
    erreurs = []
    types = schema.get("type", [])
    types = [types] if isinstance(types, str) else types
    if types and not any(isinstance(valeur, TYPES[t]) for t in types):
        return [f"{chemin} : {'/'.join(types)} attendu"]
    if "enum" in schema and valeur not in schema["enum"]:
        return [f"{chemin} : {valeur!r} hors de {schema['enum']}"]
    if "oneOf" in schema and sum(not erreurs_schema(valeur, s, chemin) for s in schema["oneOf"]) != 1:
        return [f"{chemin} : ne correspond pas à exactement un des cas oneOf"]
    for cle in schema.get("required", []):
        if cle not in valeur:
            erreurs.append(f"{chemin} : clé {cle} manquante")
    for cle, sous_schema in schema.get("properties", {}).items():
        if isinstance(valeur, dict) and cle in valeur:
            erreurs += erreurs_schema(valeur[cle], sous_schema, f"{chemin}.{cle}")
    if "items" in schema and isinstance(valeur, list):
        for n, element in enumerate(valeur):
            erreurs += erreurs_schema(element, schema["items"], f"{chemin}[{n}]")
    return erreurs


class TestParetoSchema(unittest.TestCase):

    def setUp(self):
        with open(RACINE / "schemas" / "pareto.schema.json", encoding="utf-8") as f:
            self.schema = json.load(f)

    def test_format_ecrit_conforme(self):
        point = {"scenario": "avec jumeau, mu=0", "n_equipements": 1, "couverture": 0.4,
                 "qualite_lien_moyenne_dBm": -57.0, "connectivite": 0, "positions_m": [[0.0, 0.0, 0.0]]}
        resultats = [{"scenario": "avec jumeau, mu=0", "temps_cpu_s": 1.0, "front": [point]}]
        self.assertEqual(erreurs_schema(iwcmc.pareto(resultats, 300), self.schema), [])

    def test_verificateur_detecte_une_erreur(self):
        self.assertTrue(erreurs_schema([], self.schema))
        self.assertTrue(erreurs_schema({"scenario": "x", "parametres_algo": {}, "front": [{"n_equipements": 1.5}]},
                                       self.schema))

    def test_pareto_json_du_depot(self):
        fichier = RACINE / "livrables" / "pareto.json"
        if not fichier.exists():
            self.skipTest("pareto.json pas encore produit (lancer main.py)")
        with open(fichier, encoding="utf-8") as f:
            self.assertEqual(erreurs_schema(json.load(f), self.schema), [])


class TestMateriauxDuplex(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.m = ifcopenshell.open(str(RACINE / "duplex_TwinHypervisor.ifc"))

    def categorie_de(self, type_ifc, condition):
        element = next(e for e in self.m.by_type(type_ifc) if condition(e))
        return materiaux.categorie(element)

    def test_categories(self):
        self.assertEqual(self.categorie_de("IfcDoor", lambda e: True), "porte_bois")
        # Dalles déclarées LoadBearing dans Pset_SlabCommon
        self.assertEqual(self.categorie_de("IfcSlab", materiaux.est_porteur), "mur_porteur")
        # Plafonds en plaques de plâtre
        self.assertEqual(self.categorie_de("IfcCovering", lambda e: True), "placo")
        # Mur extérieur non porteur en brique et parpaing
        brique = lambda e: not materiaux.est_porteur(e) and "Brick" in (e.Name or "")
        self.assertEqual(self.categorie_de("IfcWallStandardCase", brique), "mur_beton")


if __name__ == "__main__":
    unittest.main()
