"""Couverture radio d'un déploiement (IWCMC, éq. 1, 3, 4) et mesures des figures 4 et 5."""
import numpy as np

from twin.iwcmc.parametres import ALPHA, BETA, E_TX, S_RX


#v'' de chaque voxel d'air : puissance reçue du meilleur appareil, ramenée entre 0 (S_RX) et 1 (E_TX)
def couverture_normalisee(env, positions):
    # Éq. 1 : l'article écrit "max PL" ; le voxel est servi par l'appareil le plus proche en perte (min PL)
    perte = np.min([env.perte_trajet(p) for p in positions], axis=0)
    recu = E_TX - perte
    # Éq. 3
    return (recu - S_RX) / (E_TX - S_RX)


#Éq. 4 : F_obj = somme de (alpha v'' + beta) sur les voxels couverts (v'' > 0)
def f_obj(env, positions):
    v = couverture_normalisee(env, positions)
    couverts = v > 0
    return float(np.sum(ALPHA * v[couverts] + BETA))


#Mesures des figures 4 et 5, rapportées à F_max = nombre de voxels d'air
def mesures(env, positions):
    v = couverture_normalisee(env, positions)
    couverts = v > 0
    f_max = len(v)

    # Couverture stricte (fig. b)
    couverture = couverts.sum() / f_max

    # Qualité de lien moyenne (fig. a) : v'' moyen remis en dBm, un voxel non couvert comptant pour S_RX.
    # La formule imprimée, (P_TX + S_RX) F_obj / F_max - S_RX, donne des valeurs positives :
    # elle ne peut pas produire les -50 à -25 dBm des figures.
    qualite = S_RX + (E_TX - S_RX) * v[couverts].sum() / f_max

    return float(couverture), float(qualite)
