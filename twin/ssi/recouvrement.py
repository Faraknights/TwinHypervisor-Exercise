"""Recouvrement d'ensembles glouton, commun aux caméras (M4.1) et aux détecteurs (M4.2)."""
import numpy as np


#couverts_par : pour chaque candidat (caméra ou détecteur), les éléments qu'il couvre ; groupe : la sorte de
#chaque élément ; objectifs : pour chaque sorte, le nombre d'éléments à couvrir. On prend à chaque fois le
#candidat qui couvre le plus d'éléments encore non couverts, jusqu'à atteindre les objectifs ; puis on retire
#les candidats sans lesquels ils restent atteints. Renvoie les numéros des candidats choisis.
def recouvrement_glouton(couverts_par, groupe, objectifs):
    def atteints(couvert):
        return all(np.sum(couvert[groupe == g]) >= objectif for g, objectif in enumerate(objectifs))

    couvert = np.zeros(len(groupe), dtype=bool)
    choisies = []
    while couverts_par and not atteints(couvert):
        gains = [int((~couvert[c]).sum()) for c in couverts_par]
        meilleure = int(np.argmax(gains))
        if gains[meilleure] == 0:
            break
        choisies.append(meilleure)
        couvert[couverts_par[meilleure]] = True

    # Suppression des redondances (en commençant par les derniers choisis, qui couvrent le moins) :
    # nombre_de_vues compte, pour chaque élément, les candidats choisis qui le couvrent
    nombre_de_vues = np.zeros(len(groupe), dtype=int)
    for k in choisies:
        nombre_de_vues[couverts_par[k]] += 1
    for k in reversed(list(choisies)):
        nombre_de_vues[couverts_par[k]] -= 1
        if atteints(nombre_de_vues > 0):
            choisies.remove(k)
        else:
            nombre_de_vues[couverts_par[k]] += 1
    return choisies
