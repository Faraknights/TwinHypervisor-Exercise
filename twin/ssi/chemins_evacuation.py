"""Voxels des chemins d'évacuation (préparation du M4.1 : ce que les caméras doivent voir).

Les chemins de evacuation.py (Dijkstra) forment un arbre : chaque espace occupable a un seul espace
suivant vers la sortie. Dans chaque espace traversé, on trace le plus court chemin à l'intérieur de son
contour, jusqu'à son point de sortie (porte vers l'espace suivant, ou porte de sortie du bâtiment) :
    - depuis son point le plus éloigné de la sortie (départ de ses occupants) ;
    - depuis chaque point par lequel arrivent les espaces précédents.
Chaque tracé est découpé en petits pas ; chaque pas donne le voxel traversé à hauteur de visage et le
sens de marche. Les tracés de tous les espaces sont réunis, sans doublon. Les voxels traversés sur la
dernière longueur de voxel d'un tracé qui finit à une porte de sortie du bâtiment sont marqués "sortie" :
la personne y passe la porte, seule une caméra dehors pourrait la voir de face.
"""
import json
import os

import networkx as nx
import numpy as np
from shapely.geometry import LineString, Point, Polygon

from twin.evacuation import chemins_vers_sortie
from .grille import grille_obstacles, indices

HAUTEUR_VISAGE = 1.6   # hauteur des cellules au-dessus du sol [m] : on filme le visage des personnes
MARGE_MUR = 0.3        # on ne marche pas collé aux murs [m]
PAS_M = 0.1            # pas d'échantillonnage des tracés [m] (plus petit qu'un voxel)


#Écrit output/chemins_evacuation.json et renvoie la liste des cellules. chemins : résultat de
#evacuation.chemins_vers_sortie, recalculé s'il n'est pas donné
def run(geo, vox, dossier_sortie="output", chemins=None):
    cellules = cellules_de_chemin(geo, vox, chemins)
    with open(os.path.join(dossier_sortie, "chemins_evacuation.json"), "w", encoding="utf-8") as f:
        json.dump({"hauteur_visage_m": HAUTEUR_VISAGE, "cellules": cellules}, f, ensure_ascii=False)
    return cellules


#Liste des voxels de chemin : {"voxel": [i, j, k], "centre_m": [x, y, z], "directions": [[dx, dy], ...],
#"espaces": [...], "sortie": vrai pour les voxels de la dernière longueur de voxel avant une porte de sortie}
def cellules_de_chemin(geo, vox, chemins=None):
    liste_traces = traces(geo, chemins)

    origine, taille = np.array(vox["origine_m"]), np.array(vox["taille_voxel_m"])
    dimensions = np.array(vox["dimensions"])
    obstacle = grille_obstacles(vox)

    cellules = {}
    for espace, points, vers_sortie in liste_traces:
        reste = LineString([p[:2] for p in points]).length   # longueur du tracé qui reste à parcourir
        for (x0, y0, z0), (x1, y1, z1) in zip(points, points[1:]):
            longueur = np.hypot(x1 - x0, y1 - y0)
            if longueur == 0:
                continue
            direction = [round(float((x1 - x0) / longueur), 3), round(float((y1 - y0) / longueur), 3)]
            for t in np.linspace(0, 1, max(2, int(np.ceil(longueur / PAS_M)) + 1)):
                point = np.array([x0 + t * (x1 - x0), y0 + t * (y1 - y0), z0 + t * (z1 - z0) + HAUTEUR_VISAGE])
                voxel = tuple(int(c) for c in indices(vox, point))
                if not all(0 <= c < d for c, d in zip(voxel, dimensions)) or obstacle[voxel]:
                    continue
                cellule = cellules.setdefault(voxel, {
                    "voxel": list(voxel),
                    "centre_m": [round(float(c), 3) for c in origine + (np.array(voxel) + 0.5) * taille],
                    "directions": [],
                    "espaces": [],
                    "sortie": False,
                })
                if vers_sortie and reste - t * longueur <= max(taille[0], taille[1]):
                    cellule["sortie"] = True
                if direction not in cellule["directions"]:
                    cellule["directions"].append(direction)
                if espace not in cellule["espaces"]:
                    cellule["espaces"].append(espace)
            reste -= longueur
    return list(cellules.values())


#Tracés de marche, espace par espace : liste de (globalId de l'espace, [(x, y, z du sol), ...], vrai si le
#tracé finit à une porte de sortie du bâtiment)
def traces(geo, chemins=None):
    espaces = {e["globalId"]: e for e in geo["espaces"]}
    sol = {n["globalId"]: n["altitude_m"] for n in geo["niveaux"]}
    passages = {frozenset((l["de"], l["vers"])): l["point_xy"] for l in geo["liaisons"]}
    portes = {p["globalId"]: p for p in geo["portes"]}

    def altitude(gid):
        return sol.get(espaces[gid]["niveau_globalId"], 0.0)

    # Arbre des chemins : espace -> (point de sortie de l'espace, altitude de ce point)
    sortie_de = {}
    sort_du_batiment = set()   # espaces dont le point de sortie est une porte de sortie du bâtiment
    arrivees = {}   # espace -> points (et altitudes) par lesquels arrivent les espaces précédents
    for chemin in (chemins or chemins_vers_sortie(geo)).values():
        if chemin is None:
            continue
        suite = chemin["espaces"]
        for a, b in zip(suite, suite[1:]):
            # Un passage entre deux niveaux (escalier) est à l'altitude du niveau le plus haut
            point = (*passages[frozenset((a, b))], max(altitude(a), altitude(b)))
            sortie_de[a] = point
            arrivees.setdefault(b, set()).add(point)
        dernier = suite[-1]
        sortie_de[dernier] = (*portes[chemin["sortie"]]["centre_xy"], altitude(dernier))
        sort_du_batiment.add(dernier)

    liste_traces = []
    for gid, (sx, sy, sz) in sortie_de.items():
        contour = zone_de_marche(espaces[gid]["polygone_xy"])
        sortie = Point(sx, sy)
        departs = [(*point_le_plus_eloigne(contour, sortie), altitude(gid))] if espaces[gid]["occupable"] else []
        departs += sorted(arrivees.get(gid, ()))
        for dx, dy, dz in departs:
            ligne = plus_court_chemin(contour, Point(dx, dy), sortie)
            liste_traces.append((gid, altitudes_le_long(ligne, dz, sz), gid in sort_du_batiment))
    return liste_traces


#Contour où l'on marche : le polygone de l'espace, éloigné des murs de MARGE_MUR quand c'est possible
def zone_de_marche(polygone_xy):
    contour = Polygon(polygone_xy).buffer(0)
    if contour.geom_type != "Polygon":
        contour = max(contour.geoms, key=lambda g: g.area)
    reduit = contour.buffer(-MARGE_MUR)
    return reduit if reduit.geom_type == "Polygon" and not reduit.is_empty else contour


#Ramène un point à l'intérieur (ou sur le bord) du contour
def dans_contour(contour, point):
    if contour.covers(point):
        return point
    return contour.exterior.interpolate(contour.exterior.project(point))


#Coin du contour le plus éloigné de la sortie en marchant dans l'espace (départ le plus défavorable, Pang)
def point_le_plus_eloigne(contour, sortie):
    sortie = dans_contour(contour, sortie)
    graphe = graphe_de_visibilite(contour, [sortie])
    distances = nx.single_source_dijkstra_path_length(graphe, 0, weight="longueur")
    loin = max(distances, key=distances.get)
    return graphe.nodes[loin]["point"]


#Plus court chemin de a à b à l'intérieur du contour : il passe par des coins du contour
def plus_court_chemin(contour, a, b):
    a, b = dans_contour(contour, a), dans_contour(contour, b)
    graphe = graphe_de_visibilite(contour, [a, b])
    try:
        noeuds = nx.dijkstra_path(graphe, 0, 1, weight="longueur")
    except nx.NetworkXNoPath:
        noeuds = [0, 1]
    return [graphe.nodes[n]["point"] for n in noeuds]


#Graphe dont les nœuds sont les points donnés (numéros 0, 1, ...) puis les coins du contour,
#reliés quand on peut aller de l'un à l'autre en ligne droite sans sortir du contour
def graphe_de_visibilite(contour, points):
    coins = [c for anneau in [contour.exterior, *contour.interiors] for c in anneau.coords[:-1]]
    tous = [(p.x, p.y) for p in points] + coins
    interieur = contour.buffer(1e-6)   # un segment le long d'un mur compte comme intérieur

    graphe = nx.Graph()
    for n, p in enumerate(tous):
        graphe.add_node(n, point=p)
    for n, p in enumerate(tous):
        for q in range(n + 1, len(tous)):
            if interieur.covers(LineString([p, tous[q]])):
                graphe.add_edge(n, q, longueur=Point(p).distance(Point(tous[q])))
    return graphe


#Ajoute l'altitude du sol à chaque point du tracé, de z_debut à z_fin proportionnellement à la longueur
#parcourue (constante dans une pièce, en pente dans un escalier)
def altitudes_le_long(ligne, z_debut, z_fin):
    longueurs = [0.0] + list(np.cumsum([np.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(ligne, ligne[1:])]))
    total = longueurs[-1] or 1.0
    return [(x, y, z_debut + (z_fin - z_debut) * l / total) for (x, y), l in zip(ligne, longueurs)]
