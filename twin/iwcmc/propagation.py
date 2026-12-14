"""Modèle multi-murs (IWCMC, éq. 2) : PL = PL0 + 20 log d + somme des pertes des obstacles traversés.

X_sigma (gaussienne centrée) est omis : on travaille sur la perte moyenne, ce qui rend les
résultats déterministes et recalculables.
"""
import numpy as np

from twin.iwcmc.parametres import CM_PAR_M, PAS_RAYON, PL0


class Environnement:
    """Grille de voxels dont les obstacles ont une perte [dB/cm] ; calcule PL vers chaque voxel d'air."""

    def __init__(self, vox, pertes, a_couvrir=None):
        self.origine = np.array(vox["origine_m"])
        self.taille = np.array(vox["taille_voxel_m"])
        self.pertes = pertes

        # Les voxels à couvrir : l'air (v = 1 dans l'article), seuls voxels sans perte.
        # a_couvrir (grille de booléens) restreint cette zone, par exemple aux espaces occupables :
        # les ondes traversent toujours tout l'air, seule la zone où l'on mesure la couverture change.
        air = pertes == 0
        self.voxels_air = np.argwhere(air if a_couvrir is None else air & a_couvrir)
        self.centres = self.origine + (self.voxels_air + 0.5) * self.taille
        self.numero_voxel = {tuple(v): n for n, v in enumerate(self.voxels_air)}

        # PL déjà calculées, par position
        self.cache = {}

    #Perte de trajet [dB] d'une position vers chaque voxel d'air (tableau de taille len(self.centres))
    def perte_trajet(self, position):
        cle = tuple(position)
        if cle not in self.cache:
            self.cache[cle] = self.calculer_perte(np.array(position))
        return self.cache[cle]

    #Éq. 2 sans X_sigma, de `depart` vers tous les voxels d'air d'un coup (numpy)
    def calculer_perte(self, depart):
        distances = np.linalg.norm(self.centres - depart, axis=1)

        # On avance le long de chaque rayon par petits pas et on additionne la perte du voxel traversé
        nb_pas = int(np.ceil(distances.max() / PAS_RAYON))
        somme = np.zeros(len(self.centres))
        for s in range(nb_pas):
            t = (s + 0.5) / nb_pas
            points = depart + t * (self.centres - depart)
            i, j, k = self.indices(points).T
            somme += self.pertes[i, j, k]

        # Chaque pas couvre distance / nb_pas mètres, la perte est en dB par cm
        perte_obstacles = somme * (distances / nb_pas) * CM_PAR_M

        # PL0 est la perte à 1 m : on ne descend pas en dessous
        return PL0 + 20 * np.log10(np.maximum(distances, 1.0)) + perte_obstacles

    #Indices (i, j, k) du voxel qui contient chaque point
    def indices(self, points):
        ijk = np.floor((points - self.origine) / self.taille).astype(int)
        return np.clip(ijk, 0, np.array(self.pertes.shape) - 1)

    #Numéro (dans self.centres) du voxel d'air qui contient une position
    def voxel_de(self, position):
        return self.numero_voxel[tuple(self.indices(np.array([position]))[0])]

