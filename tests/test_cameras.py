"""Tests du déploiement des caméras (M4.1). Lancer avec : python -m unittest discover tests"""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from tests.test_chemins_evacuation import batiment
from tests.test_iwcmc import erreurs_schema
from twin import cameras, chemins_evacuation

RACINE = Path(__file__).resolve().parents[1]
PARAM = {"champ_h": 90.0, "champ_v": 60.0, "portee": 8.0, "hauteur": 2.4, "couverture_min": 1.0}


#Bâtiment de test_chemins_evacuation (chambre -> séjour -> sortie, 8 x 4 m), avec ce que demandent les caméras
def batiment_cameras():
    geo, vox = batiment()
    for e in geo["espaces"]:
        e["hauteur_m"] = 2.5
    vox["elements"] = [{"type": "IfcWall"}, {"type": "IfcDoor"}]
    return geo, vox


class TestCameras(unittest.TestCase):

    def test_tous_les_voxels_de_chemin_vus_et_de_face(self):
        geo, vox = batiment_cameras()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        r = cameras.deployer(geo, vox, cellules, PARAM)
        self.assertEqual(r["couverture"], 1.0)
        self.assertEqual(r["couverture_full_view"], 1.0)
        self.assertGreater(len(r["cameras"]), 0)

    def test_camera_dans_le_dos_ne_compte_pas_en_full_view(self):
        # Personne en (4, 2) qui marche en x croissant : vue de face depuis x > 4, de dos depuis x < 4
        geo, vox = batiment_cameras()
        centres = np.array([[4.25, 2.25, 1.75]])
        sens = np.array([[1.0, 0.0]])
        obstacle = cameras.grille_obstacles(vox)
        for x, attendu in ((7.0, True), (1.0, False)):
            position = np.array([x, 2.25, 2.4])
            de_face = set()
            for _, couples, _ in cameras.ce_que_voit(position, centres, np.array([0]), sens, obstacle, vox, PARAM):
                de_face |= set(couples.tolist())
            self.assertEqual(bool(de_face), attendu)

    def test_un_mur_bloque_la_vue_mais_pas_une_porte(self):
        geo, vox = batiment_cameras()
        # Cloison pleine en x = 5 m (i = 10), dont un voxel est une porte (élément 1)
        vox["obstacles"] = [[10, j, k, 0] for j in range(8) for k in range(5) if (j, k) != (4, 3)]
        vox["obstacles"].append([10, 4, 3, 1])
        position = np.array([7.0, 2.25, 1.75])
        cibles = np.array([[3.0, 2.25, 1.75]])
        mur = cameras.grille_obstacles(vox)
        self.assertFalse(cameras.ligne_de_vue_libre(position, cibles, mur, vox).any())
        # Ligne de vue qui passe par la porte (j = 4 : y de 2 à 2,5 m) : libre si les portes sont ouvertes
        ouvertes = cameras.grille_obstacles(vox, sans_portes=True)
        self.assertTrue(cameras.ligne_de_vue_libre(position, cibles, ouvertes, vox).all())

    def test_glouton_prend_le_moins_de_cameras(self):
        # La troisième caméra couvre tout à elle seule : les deux autres sont inutiles
        couverts_par = [np.array([0, 1]), np.array([1, 2]), np.array([0, 1, 2])]
        self.assertEqual(cameras.recouvrement_glouton(couverts_par, np.zeros(3, dtype=int), [3]), [2])
        # Redondance : 0 puis 1 puis 2 sont choisies, mais 0 est couverte par 1 et 2 ensemble
        couverts_par = [np.array([0, 1, 2]), np.array([0, 3]), np.array([1, 2, 4])]
        self.assertEqual(sorted(cameras.recouvrement_glouton(couverts_par, np.zeros(5, dtype=int), [5])), [1, 2])

    def test_glouton_s_arrete_a_la_couverture_demandee(self):
        # 4 éléments, il suffit d'en couvrir 3 : une seule caméra
        couverts_par = [np.array([0, 1, 2]), np.array([3])]
        self.assertEqual(cameras.recouvrement_glouton(couverts_par, np.zeros(4, dtype=int), [3]), [0])

    def test_moins_de_cameras_si_couverture_video_min_baisse(self):
        geo, vox = batiment_cameras()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        # Portée de 2 m : il faut plusieurs caméras pour tout couvrir
        tout = cameras.deployer(geo, vox, cellules, dict(PARAM, portee=2.0))
        moitie = cameras.deployer(geo, vox, cellules, dict(PARAM, portee=2.0, couverture_min=0.5))
        self.assertLess(len(moitie["cameras"]), len(tout["cameras"]))
        self.assertGreaterEqual(moitie["couverture"], 0.5)
        self.assertGreaterEqual(moitie["couverture_full_view"], 0.5)

    def test_devices_json_conforme_au_schema(self):
        geo, vox = batiment_cameras()
        cellules = chemins_evacuation.cellules_de_chemin(geo, vox)
        with tempfile.TemporaryDirectory() as dossier:
            fichier = Path(dossier) / "devices.json"
            r = cameras.run(geo, vox, cellules, RACINE / "parametres.json", fichier, dossier)
            devices = json.loads(fichier.read_text(encoding="utf-8"))
        schema = json.loads((RACINE / "schemas" / "devices.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(erreurs_schema(devices, schema), [])
        self.assertEqual(devices["objectif"]["valeur"], len(r["cameras"]))
        self.assertTrue(all(e["type"] == "Camera" for e in devices["equipements"]))


if __name__ == "__main__":
    unittest.main()
