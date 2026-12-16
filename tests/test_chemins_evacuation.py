"""Tests des voxels des chemins d'évacuation. Lancer avec : python -m unittest discover tests"""
import json
import unittest
from pathlib import Path

from shapely.geometry import Point, Polygon

from twin import evacuation
from twin.ssi import chemins_evacuation

RACINE = Path(__file__).resolve().parents[1]


#Deux pièces de plain-pied, au format de geometry.json : chambre (x de 0 à 4) -> séjour (x de 4 à 8),
#porte de sortie au bout du séjour (x = 8). Grille de voxels de 0,5 m sur 8 x 4 x 2,5 m, sans obstacle.
def batiment():
    geo = {
        "niveaux": [{"globalId": "rdc", "altitude_m": 0.0}],
        "espaces": [
            {"globalId": "chambre", "nom": "chambre", "niveau_globalId": "rdc", "occupable": True,
             "polygone_xy": [[0, 0], [4, 0], [4, 4], [0, 4]]},
            {"globalId": "sejour", "nom": "sejour", "niveau_globalId": "rdc", "occupable": True,
             "polygone_xy": [[4, 0], [8, 0], [8, 4], [4, 4]]},
        ],
        "liaisons": [{"de": "chambre", "vers": "sejour", "type": "porte", "point_xy": [4.0, 2.0],
                      "distance_de_vers_m": 4.5, "distance_vers_de_m": 4.5}],
        "portes": [
            {"globalId": "entree", "espaces": ["sejour"], "sortie": True, "centre_xy": [8.0, 2.0],
             "distance_sortie_m": 4.5},
        ],
    }
    vox = {"origine_m": [0.0, 0.0, 0.0], "taille_voxel_m": [0.5, 0.5, 0.5], "dimensions": [16, 8, 5],
           "obstacles": []}
    return geo, vox


class TestCheminsEvacuation(unittest.TestCase):

    def test_chaque_espace_occupable_a_un_chemin(self):
        geo, vox = batiment()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        espaces = {e for c in cellules for e in c["espaces"]}
        self.assertEqual(espaces, {"chambre", "sejour"})

    def test_cellules_a_hauteur_de_visage(self):
        geo, vox = batiment()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        # Visage à 1,6 m : voxel k = 3 (de 1,5 à 2 m)
        self.assertEqual({c["voxel"][2] for c in cellules}, {3})

    def test_sens_de_marche_vers_la_sortie(self):
        geo, vox = batiment()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        # Dans le séjour, on marche vers la sortie, en x croissant
        sejour = [c for c in cellules if c["espaces"] == ["sejour"]]
        self.assertTrue(sejour)
        self.assertTrue(all(d[0] > 0 for c in sejour for d in c["directions"]))

    def test_derniers_voxels_avant_la_sortie(self):
        geo, vox = batiment()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        # Porte de sortie en x = 8, le tracé s'arrête à 7,7 m (marge au mur) : seuls les voxels traversés
        # entre 7,2 et 7,7 m sont marqués, ceux des deux dernières colonnes (x de 7 à 8 m)
        sortie = [c for c in cellules if c["sortie"]]
        self.assertTrue(sortie)
        self.assertTrue(all(c["voxel"][0] >= 14 for c in sortie))
        self.assertTrue(all(c["voxel"][0] < 14 for c in cellules if not c["sortie"] and "sejour" in c["espaces"]))

    def test_pas_de_cellule_dans_un_obstacle(self):
        geo, vox = batiment()
        vox["obstacles"] = [[i, j, 3, 0] for i in range(16) for j in range(8) if i == 10]   # cloison en x = 5 m
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        self.assertFalse(any(c["voxel"][0] == 10 for c in cellules))

    def test_plus_court_chemin_contourne_un_mur(self):
        # Pièce en U : on ne peut pas aller en ligne droite de (1, 3) à (5, 3), il faut passer par le bas
        u = Polygon([(0, 0), (6, 0), (6, 4), (4, 4), (4, 1), (2, 1), (2, 4), (0, 4)])
        ligne = chemins_evacuation.plus_court_chemin(u, Point(1, 3), Point(5, 3))
        self.assertGreater(len(ligne), 2)
        self.assertTrue(all(y <= 4 for _, y in ligne))
        self.assertTrue(any(y <= 1 for _, y in ligne))

    def test_duplex_toutes_les_salles_occupables(self):
        geo = json.loads((RACINE / "livrables" / "geometry.json").read_text(encoding="utf-8"))
        chemin_vox = RACINE / "output" / "voxels.json"
        if "point_xy" not in geo["liaisons"][0] or not chemin_vox.exists():
            self.skipTest("geometry.json / voxels.json à régénérer (lancer main.py)")
        vox = json.loads(chemin_vox.read_text(encoding="utf-8"))
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        avec_chemin = {e for c in cellules for e in c["espaces"]}
        occupables = {gid for gid, chemin in evacuation.chemins_vers_sortie(geo).items() if chemin is not None}
        self.assertTrue(occupables <= avec_chemin)


if __name__ == "__main__":
    unittest.main()
