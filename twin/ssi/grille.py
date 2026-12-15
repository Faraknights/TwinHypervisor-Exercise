"""Outils communs sur la grille de voxels du M1.3 (voxels.json)."""
import numpy as np

TYPE_PORTE = "IfcDoor"


#Indices (i, j, k) des voxels qui contiennent les points, sans les ramener dans la grille
def indices(vox, points):
    return np.floor((np.asarray(points, dtype=float) - vox["origine_m"]) / vox["taille_voxel_m"]).astype(int)


#Indices (i, j, k) des voxels qui contiennent les points, ramenés dans la grille
def voxel_de(vox, points):
    return np.clip(indices(vox, points), 0, np.array(vox["dimensions"]) - 1)


#Centres (x, y) de toutes les colonnes de voxels, à plat (ordre i puis j)
def centres_colonnes(vox):
    origine, taille, dimensions = vox["origine_m"], vox["taille_voxel_m"], vox["dimensions"]
    i, j = np.meshgrid(np.arange(dimensions[0]), np.arange(dimensions[1]), indexing="ij")
    return origine[0] + (i.ravel() + 0.5) * taille[0], origine[1] + (j.ravel() + 0.5) * taille[1]


#Grille de booléens : vrai pour un voxel obstacle. sans_portes : les portes n'en sont pas (pendant une
#évacuation, les portes du chemin sont ouvertes, et la personne qui arrive devant une porte est filmée depuis
#l'autre côté)
def grille_obstacles(vox, sans_portes=False):
    portes = {n for n, e in enumerate(vox["elements"]) if e["type"] == TYPE_PORTE} if sans_portes else set()
    obstacle = np.zeros(vox["dimensions"], dtype=bool)
    for i, j, k, element in vox["obstacles"]:
        if not (sans_portes and element in portes):
            obstacle[i, j, k] = True
    return obstacle
