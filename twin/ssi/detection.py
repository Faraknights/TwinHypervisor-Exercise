"""M4.2 - Détecteurs automatiques et déclencheurs manuels.

Détecteurs : dans chaque espace occupable, on couvre tous les points de la grille (pas_grille_m) de l'espace
avec des détecteurs posés au plafond, sur les positions autorisées de voxels.json (M1.3) qui sont dans cet
espace. Un détecteur couvre les points de son espace à moins de detecteur_rayon_m en plan ; il ne couvre pas
les espaces voisins (la fumée ne traverse pas les murs). On essaie d'abord un seul détecteur à la position la
plus centrale ; s'il ne suffit pas, recouvrement glouton à plusieurs détecteurs, comme pour les caméras.

Déclencheurs manuels : un par porte de sortie, dans l'espace intérieur, devant la porte, à HAUTEUR_DECLENCHEUR.
Sa distance à la sortie doit rester inférieure ou égale à declencheur_distance_max_m (forme F4).

Zones de détection : une par niveau, pour qu'une zone ne s'étende jamais sur deux niveaux (forme F6).
"""
import time

import numpy as np
from shapely import contains_xy
from shapely.geometry import Point, Polygon

from .chemins_evacuation import dans_contour, zone_de_marche
from .grille import centres_colonnes
from .recouvrement import recouvrement_glouton

HAUTEUR_DECLENCHEUR = 1.4   # hauteur de pose d'un déclencheur manuel [m] (EN 54-11 : 1,4 m ± 0,2)


#Détecteurs et déclencheurs. Renvoie un dictionnaire : détecteurs, déclencheurs, zones, temps de calcul.
def run(geo, vox, p):
    debut = time.perf_counter()
    zones = zones_de_detection(geo)
    detecteurs = placer_detecteurs(geo, vox, p["detecteur_rayon_m"], zones)
    declencheurs = placer_declencheurs(geo, zones)
    trop_loin = [d for d in declencheurs if d["distance_sortie_m"] > p["declencheur_distance_max_m"]]
    return {
        "detecteurs": detecteurs,
        "declencheurs": declencheurs,
        "declencheurs_trop_loin": trop_loin,
        "zones": zones,
        "temps_s": round(time.perf_counter() - debut, 2),
    }


#Une zone de détection par niveau qui contient un espace occupable : {globalId du niveau : nom de la zone},
#numérotées par altitude (les niveaux sans espace occupable, fondations ou toit, n'ont pas d'équipement)
def zones_de_detection(geo):
    avec_espaces = {e["niveau_globalId"] for e in geo.get("espaces", []) if e.get("occupable", True)}
    niveaux = sorted((n for n in geo["niveaux"] if n["globalId"] in avec_espaces), key=lambda n: n["altitude_m"])
    return {n["globalId"]: f"ZD-{numero + 1}" for numero, n in enumerate(niveaux)}


#Détecteurs de fumée, espace par espace
def placer_detecteurs(geo, vox, rayon, zones):
    grille_x, grille_y = centres_colonnes(vox)
    niveaux = {n["globalId"]: n for n in geo["niveaux"]}

    detecteurs = []
    for e in geo["espaces"]:
        if not e["occupable"] or len(e["polygone_xy"]) < 3:
            continue
        niveau = niveaux[e["niveau_globalId"]]
        contour = Polygon(e["polygone_xy"]).buffer(0)
        if contour.is_empty:
            continue
        points = points_a_couvrir(contour, grille_x, grille_y)
        positions = positions_dans_espace(contour, vox["positions_autorisees"].get(niveau.get("nom"), []))
        sans_position_autorisee = len(positions) == 0
        if sans_position_autorisee:
            # Aucun plafond trouvé au-dessus de l'espace : un détecteur au centre, sous la hauteur de l'espace
            centre = contour.representative_point()
            positions = np.array([[centre.x, centre.y, niveau["altitude_m"] + e.get("hauteur_m", 2.5)]])

        for k in choisir_positions(positions, points, rayon):
            detecteurs.append({
                "position_m": [round(float(c), 3) for c in positions[k]],
                "espace_globalId": e["globalId"],
                "niveau_globalId": e["niveau_globalId"],
                "zone": zones[e["niveau_globalId"]],
                "sans_position_autorisee": sans_position_autorisee,
            })
    return detecteurs


#Numéros des positions choisies pour couvrir les points d'un espace.
#1. Un seul détecteur, à la position la plus centrale : celle dont le point de l'espace le plus éloigné est le
#   plus proche. S'il couvre tout l'espace, c'est fini (cas de presque toutes les pièces).
#2. Sinon, aucune position ne couvre seule tout l'espace (même la plus centrale a un point hors de portée) :
#   recouvrement glouton à plusieurs détecteurs.
def choisir_positions(positions, points, rayon):
    distances = np.linalg.norm(positions[:, None, :2] - points[None, :, :], axis=2)
    point_le_plus_loin = distances.max(axis=1)
    centrale = int(np.argmin(point_le_plus_loin))
    if point_le_plus_loin[centrale] <= rayon:
        return [centrale]

    # Glouton : à gain égal, il prend la première position de la liste ; on les range donc de la plus centrale
    # à la moins centrale, pour ne pas choisir celles collées aux murs
    ordre = np.argsort(point_le_plus_loin, kind="stable")
    couverts_par = [np.flatnonzero(distances[k] <= rayon) for k in ordre]
    atteignables = len(set(np.concatenate(couverts_par).tolist()))
    choisis = recouvrement_glouton(couverts_par, np.zeros(len(points), dtype=int), [atteignables])
    return [int(ordre[k]) for k in choisis]


#Points à couvrir : les points de la grille (centres des colonnes de voxels) dans l'espace, plus les coins de
#l'espace, que les centres de voxels laissent jusqu'à une demi-diagonale de voxel plus loin
def points_a_couvrir(contour, grille_x, grille_y):
    dedans = contains_xy(contour, grille_x, grille_y)
    contours = [contour] if contour.geom_type == "Polygon" else list(contour.geoms)
    coins = np.array([c for p in contours for c in p.exterior.coords[:-1]])
    return np.vstack([np.column_stack([grille_x[dedans], grille_y[dedans]]), coins])


#Positions autorisées (x, y, z) du niveau qui sont dans l'espace
def positions_dans_espace(contour, positions_niveau):
    if not positions_niveau:
        return np.zeros((0, 3))
    positions = np.array(positions_niveau, dtype=float)
    return positions[contains_xy(contour, positions[:, 0], positions[:, 1])]


#Un déclencheur manuel par porte de sortie, dans l'espace intérieur, devant la porte
def placer_declencheurs(geo, zones):
    espaces = {e["globalId"]: e for e in geo["espaces"]}
    altitudes = {n["globalId"]: n["altitude_m"] for n in geo["niveaux"]}
    declencheurs = []
    for porte in geo["portes"]:
        if not porte["sortie"] or not porte["espaces"] or porte["espaces"][0] not in espaces:
            continue
        espace = espaces[porte["espaces"][0]]
        if espace["niveau_globalId"] not in zones:
            # Sortie sur un niveau sans espace occupable (sas trop petit par exemple) : zone propre à ce niveau
            zones[espace["niveau_globalId"]] = f"ZD-{len(zones) + 1}"
        centre_porte = Point(porte["centre_xy"])
        point = dans_contour(zone_de_marche(espace["polygone_xy"]), centre_porte)
        declencheurs.append({
            "position_m": [round(point.x, 3), round(point.y, 3),
                           round(altitudes[espace["niveau_globalId"]] + HAUTEUR_DECLENCHEUR, 3)],
            "espace_globalId": espace["globalId"],
            "niveau_globalId": espace["niveau_globalId"],
            "zone": zones[espace["niveau_globalId"]],
            "sortie_globalId": porte["globalId"],
            "distance_sortie_m": round(point.distance(centre_porte), 3),
        })
    return declencheurs
