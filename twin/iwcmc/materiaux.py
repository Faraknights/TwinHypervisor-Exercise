"""Matériau de chaque obstacle de la grille de voxels, rangé dans une catégorie du tableau I."""
from collections import Counter

import ifcopenshell.util.element
import numpy as np

from twin.iwcmc.parametres import PERTE_MATERIAU, PLUS_ABSORBANT

# Mots qui désignent un matériau minéral dans le nom d'un IfcMaterial
MOTS_BETON = ("concrete", "masonry", "brick", "block", "béton", "beton", "maçonnerie", "brique", "parpaing")


#Catégorie du tableau I d'un obstacle IFC
def categorie(element):
    # Le tableau I n'a qu'un type de porte
    if element.is_a("IfcDoor"):
        return "porte_bois"

    # Propriété standard LoadBearing des Pset_xxxCommon (Pset_WallCommon, Pset_SlabCommon...)
    if est_porteur(element):
        return "mur_porteur"

    # Sinon on regarde les matériaux associés (IfcRelAssociatesMaterial)
    noms = " ".join(materiau.Name or "" for materiau in ifcopenshell.util.element.get_materials(element)).lower()
    if any(mot in noms for mot in MOTS_BETON):
        return "mur_beton"

    # Cloisons, plafonds, et tout ce qu'on ne sait pas classer : le plus absorbant, par prudence
    return PLUS_ABSORBANT

#L'élément est-il déclaré porteur dans un de ses Pset ?
def est_porteur(element):
    return any(pset.get("LoadBearing") is True for pset in ifcopenshell.util.element.get_psets(element).values())


#Catégorie de chaque élément de voxels.json (même ordre que vox["elements"])
def categories_elements(m, vox):
    return [categorie(m.by_guid(element["globalId"])) for element in vox["elements"]]


#Grille 3D des numéros d'éléments (-1 = air), reconstruite depuis voxels.json
def grille_numeros(vox):
    numeros = np.full(vox["dimensions"], -1, dtype=int)
    for i, j, k, numero in vox["obstacles"]:
        numeros[i, j, k] = numero
    return numeros


#Grille 3D de la perte de chaque voxel (0 pour l'air)
def carte_pertes(vox, categories, avec_jumeau):
    numeros = grille_numeros(vox)
    pertes = np.zeros(numeros.shape)
    obstacle = numeros >= 0

    if avec_jumeau:
        # Matériaux réels lus dans l'IFC
        perte_element = np.array([PERTE_MATERIAU[c] for c in categories])
        pertes[obstacle] = perte_element[numeros[obstacle]]
    else:
        # Sans jumeau : on connaît les obstacles mais pas leurs matériaux -> le plus absorbant partout
        pertes[obstacle] = PERTE_MATERIAU[PLUS_ABSORBANT]
    return pertes


#Part du volume d'obstacles (en voxels) de chaque catégorie, à comparer aux 18 % de l'article
def repartition(vox, categories):
    compte = Counter(categories[numero] for _, _, _, numero in vox["obstacles"])
    total = sum(compte.values())
    return {c: round(n / total, 3) for c, n in compte.most_common()}
