
import json
import time
from pathlib import Path

import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon

LAMBDA_DEG = 45.0       # seuil du full-view de [PIMRC] (tableau II : lambda = pi/4)
NB_ORIENTATIONS = 8     # azimuts essayés pour chaque position : tous les 45°
PAS_RAYON = 0.1         # pas d'échantillonnage de la ligne de vue [m]
MARGE_MUR = 0.2         # distance minimale entre une caméra et un mur, en plan [m]
TYPE_PORTE = "IfcDoor"
DESCENTE_MAX = 0.5      # si le plafond est trop bas pour la hauteur de pose, on descend au plus de 0,5 m


#Déploie les caméras, écrit devices.json (format de schemas/devices.schema.json) et, dans dossier,
#cameras.json (couverture obtenue, voxels vus par chaque caméra) pour le visualiseur et le M4.4
def run(geo, vox, cellules, chemin_parametres, fichier, dossier):
    resultat = deployer(geo, vox, cellules, lire_parametres(chemin_parametres))
    devices = {
        "parametres": Path(chemin_parametres).name,
        "objectif": {
            "valeur": len(resultat["cameras"]),
            "statut_solveur": "glouton + suppression des redondances",
            "temps_s": resultat["temps_s"],
            "mode": "3D",
        },
        "equipements": [{
            "id": f"CAM-{n + 1:03d}",
            "type": "Camera",
            "espace_globalId": c["espace_globalId"],
            "x": c["position_m"][0],
            "y": c["position_m"][1],
            "z": c["position_m"][2],
            "orientation_deg": c["orientation_deg"],
            "inclinaison_deg": c["inclinaison_deg"],
        } for n, c in enumerate(resultat["cameras"])],
    }
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(devices, f, indent=2, ensure_ascii=False)
    Path(dossier).mkdir(parents=True, exist_ok=True)
    with open(Path(dossier) / "cameras.json", "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False)
    return resultat


#Lit les paramètres des caméras dans parametres.json
def lire_parametres(chemin):
    with open(chemin, encoding="utf-8") as f:
        p = json.load(f)
    return {
        "champ_h": p["camera_champ_horizontal_deg"],
        "champ_v": p["camera_champ_vertical_deg"],
        "portee": p["camera_portee_m"],
        "hauteur": p["camera_hauteur_pose_m"],
        "couverture_min": p["couverture_video_min"],
    }


#Inclinaison vers le bas : le bord haut du champ vertical est à l'horizontale. La caméra voit alors aussi loin
#que sa portée, et ne laisse sous elle qu'un petit angle mort (points vus avec une plongée > champ_v).
def inclinaison(param):
    return param["champ_v"] / 2


#Déploiement des caméras. cellules : voxels de chemin (chemins_evacuation.cellules_de_chemin).
#Renvoie un dictionnaire : caméras choisies, couverture obtenue, couples non couvrables, temps de calcul.
def deployer(geo, vox, cellules, param):
    debut = time.perf_counter()
    obstacle = grille_obstacles(vox)                       # pour placer les caméras (pas dans une porte)
    vue_bloquee = grille_obstacles(vox, sans_portes=True)  # pour la ligne de vue (portes ouvertes)

    # Ce qu'il faut voir de face : (voxel de chemin, sens de marche), hors derniers voxels avant une sortie
    centres = np.array([c["centre_m"] for c in cellules], dtype=float)
    couples = [(n, np.array(d, dtype=float)) for n, c in enumerate(cellules) if not c["sortie"]
               for d in c["directions"]]
    cellule_du_couple = np.array([n for n, _ in couples], dtype=int)
    direction_du_couple = np.array([d for _, d in couples], dtype=float).reshape(-1, 2)

    # Caméras possibles : positions x orientations, et les éléments que chacune couvre.
    # Éléments numérotés : d'abord les couples (full-view), puis les voxels (vus).
    positions, espaces = positions_candidates(geo, vox, obstacle, param)
    candidates, couverts_par = [], []
    for position, espace in zip(positions, espaces):
        for azimut, de_face, vus in ce_que_voit(position, centres, cellule_du_couple, direction_du_couple,
                                                vue_bloquee, vox, param):
            if len(vus):
                candidates.append((position, espace, azimut))
                couverts_par.append(np.concatenate([de_face, len(couples) + vus]))

    # Objectif de chaque sorte d'élément (0 : couples, 1 : voxels) : couverture_video_min de ses éléments,
    # sans dépasser ce que l'ensemble des caméras possibles peut couvrir
    groupe = np.r_[np.zeros(len(couples), dtype=int), np.ones(len(cellules), dtype=int)]
    atteignable = np.zeros(len(groupe), dtype=bool)
    for c in couverts_par:
        atteignable[c] = True
    objectifs = [min(int(np.ceil(param["couverture_min"] * np.sum(groupe == g) - 1e-9)),
                     int(np.sum(atteignable[groupe == g]))) for g in (0, 1)]

    choisies = recouvrement_glouton(couverts_par, groupe, objectifs)

    deja = np.zeros(len(couples) + len(cellules), dtype=bool)
    for k in choisies:
        deja[couverts_par[k]] = True
    face, vue = deja[:len(couples)], deja[len(couples):]
    cameras = [{
        "position_m": [round(float(c), 3) for c in candidates[k][0]],
        "espace_globalId": candidates[k][1],
        "orientation_deg": candidates[k][2],
        "inclinaison_deg": inclinaison(param),
    } for k in choisies]

    return {
        "cameras": cameras,
        "nb_cellules": len(cellules),
        "nb_couples": len(couples),
        "couverture": float(vue.mean()) if len(cellules) else 1.0,
        "couverture_full_view": float(face.mean()) if len(couples) else 1.0,
        "cellules_non_vues": [int(n) for n in np.flatnonzero(~vue)],
        "cellules_sans_full_view": sorted({int(cellule_du_couple[i]) for i in np.flatnonzero(~face)}),
        "vue_par_camera": [sorted({int(i) - len(couples) for i in couverts_par[k] if i >= len(couples)})
                           for k in choisies],
        "nb_positions_candidates": len(positions),
        "temps_s": round(time.perf_counter() - debut, 2),
    }


#Grille de booléens : vrai pour un voxel obstacle. Les portes n'en sont pas : pendant une évacuation, les
#portes du chemin sont ouvertes, et la personne qui arrive devant une porte est filmée depuis l'autre côté.
def grille_obstacles(vox, sans_portes=False):
    portes = {n for n, e in enumerate(vox["elements"]) if e["type"] == TYPE_PORTE}
    obstacle = np.zeros(vox["dimensions"], dtype=bool)
    for i, j, k, element in vox["obstacles"]:
        if not (sans_portes and element in portes):
            obstacle[i, j, k] = True
    return obstacle


#Positions possibles : centre (en plan) de chaque voxel d'un espace occupable, à MARGE_MUR des murs au moins,
#à la hauteur de pose au-dessus du sol de l'espace. Si ce voxel touche déjà le plafond (obstacle), la caméra
#descend dans le premier voxel d'air en dessous, au plus DESCENTE_MAX plus bas.
def positions_candidates(geo, vox, obstacle, param):
    origine, taille = np.array(vox["origine_m"]), np.array(vox["taille_voxel_m"])
    dimensions = np.array(vox["dimensions"])
    sol = {n["globalId"]: n["altitude_m"] for n in geo["niveaux"]}
    i, j = np.meshgrid(np.arange(dimensions[0]), np.arange(dimensions[1]), indexing="ij")
    xs, ys = (origine[0] + (i.ravel() + 0.5) * taille[0]), (origine[1] + (j.ravel() + 0.5) * taille[1])

    positions, espaces = [], []
    for e in geo["espaces"]:
        if not e["occupable"] or len(e["polygone_xy"]) < 3 or e["hauteur_m"] <= param["hauteur"]:
            continue
        contour = Polygon(e["polygone_xy"]).buffer(0).buffer(-MARGE_MUR)
        if contour.is_empty:
            continue
        z = sol.get(e["niveau_globalId"], 0.0) + param["hauteur"]
        k = int(np.floor((z - origine[2]) / taille[2]))
        if not 0 <= k < dimensions[2]:
            continue
        for x, y in zip(*(a[contains_xy(contour, xs, ys)] for a in (xs, ys))):
            ii, jj = int((x - origine[0]) // taille[0]), int((y - origine[1]) // taille[1])
            for kk in range(k, max(-1, k - int(round(DESCENTE_MAX / taille[2])) - 1), -1):
                if not obstacle[ii, jj, kk]:
                    hauteur = min(z, origine[2] + (kk + 0.5) * taille[2])
                    positions.append(np.array([x, y, hauteur]))
                    espaces.append(e["globalId"])
                    break
    return positions, espaces


#Pour une position, et chaque azimut essayé : numéros des couples (voxel, sens de marche) vus de face,
#et numéros des voxels vus
def ce_que_voit(position, centres, cellule_du_couple, direction_du_couple, obstacle, vox, param):
    vecteurs = centres - position
    distances = np.linalg.norm(vecteurs, axis=1)
    horizontales = np.linalg.norm(vecteurs[:, :2], axis=1)

    # À portée, dans la tranche verticale du champ (plongée autour de l'inclinaison), et sans obstacle
    plongee = np.degrees(np.arctan2(-vecteurs[:, 2], horizontales))
    possibles = (distances <= param["portee"]) & (np.abs(plongee - inclinaison(param)) <= param["champ_v"] / 2)
    possibles[possibles] = ligne_de_vue_libre(position, centres[possibles], obstacle, vox)

    # Full-view : la direction personne -> caméra est à moins de LAMBDA du sens de marche
    vers_camera = -vecteurs[cellule_du_couple, :2]
    vers_camera /= np.maximum(np.linalg.norm(vers_camera, axis=1), 1e-9)[:, None]
    de_face = np.sum(vers_camera * direction_du_couple, axis=1) >= np.cos(np.radians(LAMBDA_DEG))
    couples_possibles = possibles[cellule_du_couple] & de_face

    azimut_cellule = np.degrees(np.arctan2(vecteurs[:, 1], vecteurs[:, 0]))
    for azimut in np.arange(NB_ORIENTATIONS) * 360.0 / NB_ORIENTATIONS:
        ecart = (azimut_cellule - azimut + 180) % 360 - 180
        dans_le_champ = np.abs(ecart) <= param["champ_h"] / 2
        yield (float(azimut), np.flatnonzero(couples_possibles & dans_le_champ[cellule_du_couple]),
               np.flatnonzero(possibles & dans_le_champ))


#Pour chaque point cible : vrai si aucun voxel obstacle n'est sur le segment position -> cible
def ligne_de_vue_libre(position, cibles, obstacle, vox):
    if len(cibles) == 0:
        return np.zeros(0, dtype=bool)
    origine, taille = np.array(vox["origine_m"]), np.array(vox["taille_voxel_m"])
    nb_pas = int(np.ceil(np.linalg.norm(cibles - position, axis=1).max() / PAS_RAYON))
    libre = np.ones(len(cibles), dtype=bool)
    for s in range(1, nb_pas):
        points = position + (s / nb_pas) * (cibles - position)
        ijk = np.clip(np.floor((points - origine) / taille).astype(int), 0, np.array(obstacle.shape) - 1)
        libre &= ~obstacle[ijk[:, 0], ijk[:, 1], ijk[:, 2]]
    return libre


#Recouvrement d'ensembles glouton. groupe : la sorte de chaque élément ; objectifs : pour chaque sorte, le
#nombre d'éléments à couvrir. On prend à chaque fois la caméra qui couvre le plus d'éléments encore non
#couverts, jusqu'à atteindre les objectifs ; puis on retire les caméras sans lesquelles ils restent atteints.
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

    # Suppression des redondances (en commençant par les dernières choisies, qui couvrent le moins) :
    # nombre_de_vues compte, pour chaque élément, les caméras choisies qui le couvrent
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
