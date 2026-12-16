import json
import multiprocessing
import os

import ifcopenshell.geom
import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union

from twin.geometry import IFCType, settings

PAS_GRILLE = 0.5            # pas de la grille en plan [m], par défaut (pas_grille_m de parametres.json)
DEPART_RAYON = 0.1
TOLERANCE_CONTACT = 0.01
TOLERANCE_EMPRISE = 0.05
HAUTEUR_MIN_PLAFOND = 1.8   # même seuil que "occupable" dans geometry.py

OBSTACLES = [IFCType.DOOR, IFCType.WALL, IFCType.SLAB, IFCType.COVERING]

def run(m, geometry, dossier_sortie="output", pas_grille=PAS_GRILLE):
    taille = taille_voxel(pas_grille)
    triangles = lire_triangles(m)
    origine, dimensions = calculer_emprise(triangles, geometry, taille)
    numero_element, elements = remplir_voxels(m, triangles, origine, dimensions, taille)
    grille = (numero_element == -1).astype(np.uint8)  # 1 = air, 0 = obstacle
    positions = trouver_positions(m, geometry, triangles, grille, origine, dimensions, taille)

    voxels = construire_resultat(origine, dimensions, grille, numero_element, elements, positions, taille)
    ecrire_json(voxels, dossier_sortie)
    return voxels, grille


#Taille d'un voxel (x, y, z) : pas_grille en plan, la moitié en hauteur (0,5 x 0,5 x 0,25 m par défaut),
#pour mieux suivre les hauteurs de plafond et de pose
def taille_voxel(pas_grille):
    return np.array([pas_grille, pas_grille, pas_grille / 2])


#Lire les triangles des obstacles
def lire_triangles(m):
    a_lire = [objet for type_ifc in OBSTACLES for objet in m.by_type(type_ifc)]
    a_lire += m.by_type(IFCType.STAIR_FLIGHT)

    triangles = {}
    iterateur = ifcopenshell.geom.iterator(settings, m, multiprocessing.cpu_count(), include=a_lire)
    if not iterateur.initialize():
        return triangles

    while True:
        forme = iterateur.get()
        sommets = np.array(forme.geometry.verts).reshape(-1, 3) 
        faces = np.array(forme.geometry.faces).reshape(-1, 3)
        triangles[forme.id] = sommets[faces]
        if not iterateur.next():
            break

    return triangles


#Choisir l'emprise de la grille
def calculer_emprise(triangles, geometry, taille):
    # Sol de la grille : le plus bas niveau qui contient des espaces
    niveaux_avec_espaces = {espace["niveau_globalId"] for espace in geometry["espaces"]}
    z_sol = min(n["altitude_m"] for n in geometry["niveaux"] if n["globalId"] in niveaux_avec_espaces)

    # Zone de départ : le rectangle qui contient tous les espaces vus de dessus
    points_espaces = np.array([p for espace in geometry["espaces"] for p in espace["polygone_xy"]])
    zone_min = points_espaces.min(axis=0)
    zone_max = points_espaces.max(axis=0) 

    bas = np.array([zone_min[0], zone_min[1], z_sol])
    haut = np.array([zone_max[0], zone_max[1], z_sol])

    for tri in triangles.values():
        points = tri.reshape(-1, 3)
        p_min, p_max = points.min(axis=0), points.max(axis=0)
        if touche_la_zone(p_min, p_max, zone_min, zone_max, z_sol):
            bas = np.minimum(bas, p_min)
            haut = np.maximum(haut, p_max)

    bas[2] = z_sol

    dimensions = np.ceil((haut - bas) / taille).astype(int)
    return bas, dimensions

#est-ce que deux objets se touchent dans le plan XY et au-dessus du sol
def touche_la_zone(p_min, p_max, zone_min, zone_max, z_sol):
    marge = TOLERANCE_EMPRISE
    chevauche_x = p_min[0] <= zone_max[0] + marge and p_max[0] >= zone_min[0] - marge
    chevauche_y = p_min[1] <= zone_max[1] + marge and p_max[1] >= zone_min[1] - marge
    au_dessus_du_sol = p_max[2] > z_sol + TOLERANCE_CONTACT
    return chevauche_x and chevauche_y and au_dessus_du_sol



#Remplir la grille : chaque obstacle écrit son numéro dans les voxels de sa boîte englobante
def remplir_voxels(m, triangles, origine, dimensions, taille):
    numero_element = np.full(dimensions, -1, dtype=int)
    elements = []

    # Du moins prioritaire au plus prioritaire : le dernier écrit gagne (la porte écrase le mur)
    for type_ifc in reversed(OBSTACLES):
        for objet in m.by_type(type_ifc):
            # Objet sans géométrie
            if objet.id() not in triangles:
                continue

            # Objet hors de la grille (fondations, terrasses)
            debut, fin = voxels_de_la_boite(triangles[objet.id()], origine, taille, dimensions)
            if np.any(fin <= debut):
                continue

            elements.append({"globalId": objet.GlobalId, "type": objet.is_a(), "nom": objet.Name})
            numero = len(elements) - 1
            numero_element[debut[0]:fin[0], debut[1]:fin[1], debut[2]:fin[2]] = numero

    return retirer_elements_caches(numero_element, elements)

#Indices (i, j, k) du premier voxel couvert par l'objet et de celui juste après le dernier
def voxels_de_la_boite(tri, origine, taille, dimensions):
    points = tri.reshape(-1, 3)

    # On réduit la boîte de 1 cm de chaque côté pour ne pas déborder sur le voxel voisin
    debut = np.floor((points.min(axis=0) + TOLERANCE_CONTACT - origine) / taille).astype(int)
    fin = np.ceil((points.max(axis=0) - TOLERANCE_CONTACT - origine) / taille).astype(int)

    # On reste dans la grille
    debut = np.clip(debut, 0, dimensions)
    fin = np.clip(fin, 0, dimensions)
    return debut, fin

#Retirer de la table les obstacles entièrement recouverts par d'autres et renuméroter les voxels
def retirer_elements_caches(numero_element, elements):
    utilises = np.unique(numero_element[numero_element >= 0])

    # Ancien numéro -> nouveau numéro
    nouveau_numero = np.full(len(elements), -1)
    nouveau_numero[utilises] = np.arange(len(utilises))

    # On ne touche qu'aux voxels obstacles, l'air reste à -1
    est_obstacle = numero_element >= 0
    numero_element[est_obstacle] = nouveau_numero[numero_element[est_obstacle]]

    elements = [elements[ancien] for ancien in utilises]
    return numero_element, elements


#Positions autorisées : rayons verticaux depuis le sol de chaque pièce vers le plafond (IWCMC, Fig. 1)
def trouver_positions(m, geometry, triangles, grille, origine, dimensions, taille):
    triangles_rayons = preparer_triangles_pour_rayons(triangles)
    ids_plafonds = {p.id() for p in m.by_type(IFCType.COVERING) if p.PredefinedType == "CEILING"}
    ids_dalles = {d.id() for d in m.by_type(IFCType.SLAB)}
    altitudes = [n["altitude_m"] for n in geometry["niveaux"]]

    # Un rayon part du centre de chaque colonne de voxels
    centres_x = origine[0] + (np.arange(dimensions[0]) + 0.5) * taille[0]
    centres_y = origine[1] + (np.arange(dimensions[1]) + 0.5) * taille[1]
    X, Y = np.meshgrid(centres_x, centres_y)

    positions = {}
    for niveau in geometry["niveaux"]:
        positions[niveau["nom"]] = []
        z_depart = niveau["altitude_m"] + DEPART_RAYON

        # Altitude de l'étage du dessus (infinie pour le dernier étage)
        z_etage_dessus = min([a for a in altitudes if a > niveau["altitude_m"]], default=np.inf)

        # On ne tire que depuis l'intérieur des espaces du niveau
        espaces = unary_union([Polygon(e["polygone_xy"]) for e in geometry["espaces"]
                               if e["niveau_globalId"] == niveau["globalId"]])
        dedans = shapely.contains_xy(espaces, X, Y)

        for x, y in zip(X[dedans], Y[dedans]):
            # Rien au-dessus
            impact = lancer_rayon(triangles_rayons, x, y, z_depart)
            if impact is None:
                continue

            # Le premier objet touché doit être un plafond, ou une dalle quand la pièce n'a pas
            # de faux plafond (maquettes ArchiCAD par exemple : aucun IfcCovering CEILING)
            z, objet_id = impact
            if objet_id not in ids_plafonds and objet_id not in ids_dalles:
                continue

            # ... de cet étage, et pas celui de l'étage du dessus vu à travers une trémie d'escalier
            if z > z_etage_dessus:
                continue

            # ... et assez haut : sinon on a touché le plancher de la pièce, pas son plafond
            if z - z_depart < HAUTEUR_MIN_PLAFOND:
                continue

            # Il doit y avoir de l'air dans la grille entre le sol et le plafond, sinon le point est dans un mur
            i = int((x - origine[0]) // taille[0])
            j = int((y - origine[1]) // taille[1])
            k_depart = int((z_depart - origine[2]) // taille[2])
            k_plafond = int((z - origine[2]) // taille[2])
            if not grille[i, j, k_depart:k_plafond].any():
                continue

            # Le voxel juste sous l'impact doit être de l'air : pour une dalle, sa sous-face est alors vue
            # depuis la pièce et joue le rôle de plafond ; dans tous les cas, c'est là qu'on place la position
            if not grille[i, j, k_plafond - 1]:
                continue

            # Position = centre du voxel d'air juste sous le plafond (ou la dalle)
            z_position = origine[2] + (k_plafond - 0.5) * taille[2]
            positions[niveau["nom"]].append([round(float(x), 3), round(float(y), 3), round(float(z_position), 3)])

    return positions

#Mettre tous les triangles dans des tableaux uniques et retirer les triangles verticaux
def preparer_triangles_pour_rayons(triangles):
    ids = list(triangles)
    if not ids:   # maquette sans élément lu : aucun rayon ne touche rien
        vide = np.empty((0, 3))
        return vide, vide, vide, np.empty(0), np.empty(0, dtype=int)
    tous = np.concatenate([triangles[i] for i in ids])
    objet_du_triangle = np.concatenate([np.full(len(triangles[i]), i) for i in ids])

    # Les 3 sommets de chaque triangle
    A, B, C = tous[:, 0], tous[:, 1], tous[:, 2]

    # det = 2 x aire du triangle vu de dessus (dénominateur des coordonnées barycentriques)
    det = (B[:, 1] - C[:, 1]) * (A[:, 0] - C[:, 0]) + (C[:, 0] - B[:, 0]) * (A[:, 1] - C[:, 1])

    # Un triangle vertical a une aire nulle vu de dessus : un rayon vertical ne le touche jamais
    garde = np.abs(det) > 1e-9
    return A[garde], B[garde], C[garde], det[garde], objet_du_triangle[garde]

#Rayon vertical vers le haut depuis (x, y, z_depart) : renvoie (z, id) du premier objet touché, ou None
def lancer_rayon(triangles_rayons, x, y, z_depart):
    A, B, C, det, objet_du_triangle = triangles_rayons

    # Coordonnées barycentriques de (x, y) dans chaque triangle (tous en même temps avec numpy)
    l1 = ((B[:, 1] - C[:, 1]) * (x - C[:, 0]) + (C[:, 0] - B[:, 0]) * (y - C[:, 1])) / det
    l2 = ((C[:, 1] - A[:, 1]) * (x - C[:, 0]) + (A[:, 0] - C[:, 0]) * (y - C[:, 1])) / det
    l3 = 1 - l1 - l2

    # Hauteur où le rayon traverse chaque triangle : moyenne des z des sommets pondérée par l1, l2, l3
    z = l1 * A[:, 2] + l2 * B[:, 2] + l3 * C[:, 2]

    # Le rayon traverse le triangle si (x, y) est dedans vu de dessus (l1, l2, l3 >= 0) et au-dessus du départ
    touche = (l1 >= 0) & (l2 >= 0) & (l3 >= 0) & (z > z_depart)
    if not touche.any():
        return None

    # Le premier objet touché est le triangle le plus bas
    n = np.argmin(np.where(touche, z, np.inf))
    return z[n], objet_du_triangle[n]


#Rassembler tout ce qu'on écrit dans voxels.json
def construire_resultat(origine, dimensions, grille, numero_element, elements, positions, taille):
    # Voxels obstacles : [i, j, k, numéro dans elements] (les voxels absents sont de l'air)
    obstacles = [[int(i), int(j), int(k), int(numero_element[i, j, k])]
                 for i, j, k in np.argwhere(grille == 0)]

    return {
        "origine_m": [round(float(c), 3) for c in origine],
        "taille_voxel_m": [float(t) for t in taille],
        "dimensions": dimensions.tolist(),
        "nb_voxels_libres": int(grille.sum()),
        "pas_positions_m": float(taille[0]),
        "positions_autorisees": positions,
        "elements": elements,
        "obstacles": obstacles,
    }

#Écrire le résultat dans dossier_sortie/voxels.json
def ecrire_json(voxels, dossier_sortie):
    os.makedirs(dossier_sortie, exist_ok=True)
    with open(os.path.join(dossier_sortie, "voxels.json"), "w", encoding="utf-8") as f:
        json.dump(voxels, f, ensure_ascii=False, indent=2)


#Voxels situés dans un espace occupable (entre le sol de son niveau et son plafond), en grille de booléens.
#C'est la zone que le réseau radio doit couvrir (M3) : l'air hors des espaces (autour d'un bâtiment
#qui n'est pas rectangulaire, faux plafonds, combles) laisse passer les ondes mais n'a pas à être couvert.
def voxels_dans_espaces_occupables(vox, geometry):
    dimensions = vox["dimensions"]
    centres = (np.array(vox["origine_m"])
               + (np.indices(dimensions).reshape(3, -1).T + 0.5) * np.array(vox["taille_voxel_m"]))
    altitude = {n["globalId"]: n["altitude_m"] for n in geometry["niveaux"]}

    dedans = np.zeros(len(centres), dtype=bool)
    for espace in geometry["espaces"]:
        if not espace["occupable"] or espace["niveau_globalId"] not in altitude or len(espace["polygone_xy"]) < 3:
            continue
        sol = altitude[espace["niveau_globalId"]]
        a_la_bonne_hauteur = np.flatnonzero((centres[:, 2] >= sol) & (centres[:, 2] <= sol + espace["hauteur_m"]))
        contour = Polygon(espace["polygone_xy"]).buffer(0)
        dans_contour = shapely.contains_xy(contour, centres[a_la_bonne_hauteur, 0], centres[a_la_bonne_hauteur, 1])
        dedans[a_la_bonne_hauteur[dans_contour]] = True
    return dedans.reshape(dimensions)
