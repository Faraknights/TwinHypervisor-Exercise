"""Tests du réseau SSI (M4.3). Lancer avec : python -m unittest discover tests"""
import unittest

import numpy as np

from twin.ssi import devices, grille, reseau
from twin.iwcmc.parametres import PERTE_MATERIAU

PLACO = PERTE_MATERIAU["placo"]   # 0,32 dB/cm : 16 dB pour un voxel de 50 cm


#Couloir de 12 x 4 m, voxels de 0,5 m, deux cloisons en placo (x = 4 et x = 8, un voxel d'épaisseur).
#Équipements A en x = 1 et B en x = 11 : 10 m et deux cloisons, PL = 37,15 + 20 + 32 = 89 dB > 85 dB,
#ils ne s'entendent pas. Un relais entre les cloisons (5 m et une cloison de chaque côté, 67 dB) les relie.
def couloir():
    pertes = np.zeros((24, 8, 6))
    pertes[8, :, :] = PLACO
    pertes[16, :, :] = PLACO
    xs, ys = np.meshgrid(np.arange(0.25, 12, 0.5), np.arange(0.25, 4, 0.5), indexing="ij")
    vox = {"origine_m": [0.0, 0.0, 0.0], "taille_voxel_m": [0.5, 0.5, 0.5], "dimensions": [24, 8, 6],
           "positions_autorisees": {"rdc": [[float(x), float(y), 2.25] for x, y in zip(xs.ravel(), ys.ravel())]}}
    geo = {"niveaux": [{"globalId": "rdc", "nom": "rdc", "altitude_m": 0.0}],
           "espaces": [{"globalId": "couloir_______________", "niveau_globalId": "rdc", "occupable": True,
                        "polygone_xy": [[0, 0], [12, 0], [12, 4], [0, 4]]}]}
    equipements = [{"id": "A", "x": 1.25, "y": 2.25, "z": 2.25}, {"id": "B", "x": 11.25, "y": 2.25, "z": 2.25}]
    return vox, geo, pertes, equipements


class TestReseauSsi(unittest.TestCase):

    def test_equipements_separes_sans_relais(self):
        vox, geo, pertes, equipements = couloir()
        r = reseau.construire_reseau(vox, geo, pertes, equipements, mu=0)
        self.assertEqual(r["gamma_initial"], 0)
        self.assertEqual(r["liens"], [])
        self.assertEqual(r["relais"], [])

    def test_un_relais_entre_les_cloisons(self):
        vox, geo, pertes, equipements = couloir()
        r = reseau.construire_reseau(vox, geo, pertes, equipements, mu=1)
        self.assertEqual(len(r["relais"]), 1)
        self.assertTrue(4.5 <= r["relais"][0]["position_m"][0] <= 7.5)
        self.assertEqual(r["gamma"], 1)
        self.assertTrue(r["respecte"])

    def test_mu_plus_grand_demande_plus_de_relais(self):
        vox, geo, pertes, equipements = couloir()
        r = reseau.construire_reseau(vox, geo, pertes, equipements, mu=2)
        self.assertGreaterEqual(len(r["relais"]), 2)
        self.assertGreaterEqual(r["gamma"], 2)
        self.assertTrue(r["respecte"])

    def test_reseau_deja_robuste_sans_relais(self):
        vox, geo, pertes, equipements = couloir()
        pertes[:] = 0   # sans cloison, A et B s'entendent
        r = reseau.construire_reseau(vox, geo, pertes, equipements, mu=1)
        self.assertEqual((r["gamma_initial"], len(r["relais"])), (1, 0))

    def test_equipement_dans_un_obstacle_emet_depuis_l_air_voisin(self):
        vox, _, pertes, _ = couloir()
        position = reseau.position_radio(vox, pertes, [4.25, 2.25, 2.25])   # dans la cloison
        i, j, k = grille.voxel_de(vox, position)
        self.assertEqual(pertes[i, j, k], 0)
        self.assertLessEqual(abs(position[0] - 4.25), 0.5)

    def test_relais_au_format_devices(self):
        vox, geo, pertes, equipements = couloir()
        r = reseau.construire_reseau(vox, geo, pertes, equipements, mu=1)
        relais = devices.relais(r)
        self.assertEqual([(x["id"], x["type"]) for x in relais], [("RL-001", "IoTNode")])


if __name__ == "__main__":
    unittest.main()
