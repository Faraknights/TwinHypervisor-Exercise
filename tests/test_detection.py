"""Tests des détecteurs, des déclencheurs manuels (M4.2) et de devices.json.
Lancer avec : python -m unittest discover tests"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_cameras import batiment_cameras
from tests.test_iwcmc import erreurs_schema
from twin.ssi import cameras, chemins_evacuation, detection, devices

RACINE = Path(__file__).resolve().parents[1]


#Bâtiment de test_chemins_evacuation (chambre 4 x 4 m -> séjour 4 x 4 m -> sortie en x = 8), avec des
#positions autorisées au plafond (z = 2,4 m) au centre de chaque colonne de voxels de 0,5 m
def batiment_detection():
    geo, vox = batiment_cameras()
    geo["niveaux"][0]["nom"] = "rdc"
    xs, ys = np.meshgrid(np.arange(0.25, 8, 0.5), np.arange(0.25, 4, 0.5), indexing="ij")
    vox["positions_autorisees"] = {"rdc": [[float(x), float(y), 2.4] for x, y in zip(xs.ravel(), ys.ravel())]}
    return geo, vox


#Pour chaque espace, vrai si chaque point de grille et chaque coin de l'espace est à moins de rayon d'un
#détecteur de l'espace
def tout_couvert(geo, detecteurs, rayon):
    for e in geo["espaces"]:
        (x0, y0), (x1, y1) = e["polygone_xy"][0], e["polygone_xy"][2]
        xs, ys = np.meshgrid(np.arange(x0 + 0.25, x1, 0.5), np.arange(y0 + 0.25, y1, 0.5))
        points = np.vstack([np.column_stack([xs.ravel(), ys.ravel()]), e["polygone_xy"]])
        poses = np.array([d["position_m"][:2] for d in detecteurs if d["espace_globalId"] == e["globalId"]])
        if len(poses) == 0 or np.linalg.norm(points[:, None] - poses[None], axis=2).min(axis=1).max() > rayon:
            return False
    return True


class TestDetecteurs(unittest.TestCase):

    def test_chaque_espace_occupable_couvert_par_ses_propres_detecteurs(self):
        geo, vox = batiment_detection()
        detecteurs = detection.placer_detecteurs(geo, vox, 5.0, detection.zones_de_detection(geo))
        # Un détecteur au centre d'une pièce de 4 x 4 m en couvre tous les points (demi-diagonale 2,8 m)
        self.assertEqual(sorted(d["espace_globalId"] for d in detecteurs), ["chambre", "sejour"])
        self.assertTrue(tout_couvert(geo, detecteurs, 5.0))

    def test_detecteur_au_centre_de_la_piece(self):
        # Toutes les positions de la pièce 4 x 4 m la couvrent en entier : on garde la plus centrale
        geo, vox = batiment_detection()
        detecteurs = detection.placer_detecteurs(geo, vox, 5.0, detection.zones_de_detection(geo))
        chambre = [d for d in detecteurs if d["espace_globalId"] == "chambre"]
        self.assertEqual(len(chambre), 1)
        self.assertLessEqual(np.hypot(chambre[0]["position_m"][0] - 2, chambre[0]["position_m"][1] - 2), 0.36)

    def test_coins_couverts(self):
        # Rayon 3 m dans une pièce 4 x 4 m, positions possibles en (x,25 ou x,75 ; y,25 ou y,75) : depuis
        # (1,75 ; 1,75), le centre de voxel le plus loin est à 2,83 m mais le coin (4 ; 4) à 3,18 m. Un seul
        # détecteur couvrirait tous les centres de voxels, il en faut un deuxième pour les coins.
        geo, vox = batiment_detection()
        detecteurs = detection.placer_detecteurs(geo, vox, 3.0, detection.zones_de_detection(geo))
        self.assertGreater(sum(d["espace_globalId"] == "chambre" for d in detecteurs), 1)
        self.assertTrue(tout_couvert(geo, detecteurs, 3.0))

    def test_petit_rayon_demande_plus_de_detecteurs(self):
        geo, vox = batiment_detection()
        detecteurs = detection.placer_detecteurs(geo, vox, 1.5, detection.zones_de_detection(geo))
        self.assertGreater(len(detecteurs), 2)
        self.assertTrue(tout_couvert(geo, detecteurs, 1.5))

    def test_espace_non_occupable_sans_detecteur(self):
        geo, vox = batiment_detection()
        geo["espaces"][0]["occupable"] = False
        detecteurs = detection.placer_detecteurs(geo, vox, 5.0, detection.zones_de_detection(geo))
        self.assertEqual({d["espace_globalId"] for d in detecteurs}, {"sejour"})

    def test_espace_sans_plafond_detecteur_au_centre(self):
        geo, vox = batiment_detection()
        vox["positions_autorisees"] = {"rdc": []}
        detecteurs = detection.placer_detecteurs(geo, vox, 5.0, detection.zones_de_detection(geo))
        self.assertEqual(len(detecteurs), 2)
        self.assertTrue(all(d["sans_position_autorisee"] for d in detecteurs))


class TestDeclencheurs(unittest.TestCase):

    def test_un_declencheur_par_sortie_devant_la_porte(self):
        geo, _ = batiment_detection()
        declencheurs = detection.placer_declencheurs(geo, detection.zones_de_detection(geo))
        self.assertEqual(len(declencheurs), 1)
        d = declencheurs[0]
        self.assertEqual((d["sortie_globalId"], d["espace_globalId"]), ("entree", "sejour"))
        self.assertLessEqual(d["distance_sortie_m"], 0.5)
        self.assertAlmostEqual(d["position_m"][2], detection.HAUTEUR_DECLENCHEUR)


class TestZones(unittest.TestCase):

    def test_une_zone_par_niveau_avec_espaces(self):
        geo = {"niveaux": [{"globalId": "n2", "altitude_m": 3.0}, {"globalId": "n1", "altitude_m": 0.0},
                           {"globalId": "fondations", "altitude_m": -1.0}, {"globalId": "toit", "altitude_m": 6.0}],
               "espaces": [{"niveau_globalId": "n1", "occupable": True}, {"niveau_globalId": "n2", "occupable": True},
                           {"niveau_globalId": "toit", "occupable": False}]}
        self.assertEqual(detection.zones_de_detection(geo), {"n1": "ZD-1", "n2": "ZD-2"})


class TestDevices(unittest.TestCase):

    def test_devices_json_conforme_au_schema(self):
        geo, vox = batiment_detection()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        parametres = json.loads((RACINE / "parametres.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as dossier:
            cam = cameras.run(geo, vox, cellules, parametres, dossier)
            det = detection.run(geo, vox, parametres)
            fichier = Path(dossier) / "devices.json"
            devices.ecrire(devices.equipements(cam, det), cam["temps_s"] + det["temps_s"],
                           RACINE / "parametres.json", fichier)
            resultat = json.loads(fichier.read_text(encoding="utf-8"))
        schema = json.loads((RACINE / "schemas" / "devices.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(erreurs_schema(resultat, schema), [])
        types = [e["type"] for e in resultat["equipements"]]
        self.assertEqual(types.count("Camera"), len(cam["cameras"]))
        self.assertEqual(types.count("SmokeDetector"), len(det["detecteurs"]))
        self.assertEqual(types.count("ManualCallPoint"), 1)
        self.assertEqual(resultat["objectif"]["valeur"], len(types))
        self.assertEqual(len({e["id"] for e in resultat["equipements"]}), len(types))


if __name__ == "__main__":
    unittest.main()
