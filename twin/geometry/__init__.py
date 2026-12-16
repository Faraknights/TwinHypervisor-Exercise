"""M1 – Jumeau géométrique : geometry.json à partir d'une maquette IFC.

    parametres.py  seuils et tolérances
    ifc.py         lecture de l'IFC : types utilisés, géométrie d'un élément, niveaux
    espaces.py     espaces : contour au sol, hauteur, niveau, occupabilité (M1.1)
    portes.py      portes : espaces reliés (chaîne de Pang), sorties
    liaisons.py    liaisons entre espaces : portes, ouvertures, escaliers (M1.2)
    distances.py   distance d'évacuation de Pang
    anomalies.py   incohérences de la maquette, écrites dans geometry.json

Utilisation seule : python -m twin.geometry maquette.ifc
"""
import json

import ifcopenshell.util.unit

from twin.geometry import anomalies
from twin.geometry.espaces import lire_espaces, marquer_non_occupables
from twin.geometry.ifc import IFCType, altitude, niveau_element, position_element, settings   # utilisés par voxels et graphe
from twin.geometry.liaisons import TypeLiaison, trouver_liaisons
from twin.geometry.portes import lire_portes


def get_geometry(m):
    echelle = ifcopenshell.util.unit.calculate_unit_scale(m)
    niveaux_ifc = m.by_type(IFCType.BUILDING_STOREY)

    espaces, formes, gids, anomalies_espaces = lire_espaces(m, niveaux_ifc, echelle)
    noms = {e["globalId"]: e["nom"] for e in espaces}
    portes, centres, anomalies_portes = lire_portes(m, formes, gids, noms)
    liaisons = trouver_liaisons(m, espaces, formes, portes, centres, niveaux_ifc, echelle)
    marquer_non_occupables(espaces, liaisons, portes)

    return {
        "niveaux": [{"globalId": n.GlobalId, "nom": n.Name, "altitude_m": round(altitude(n, echelle), 3)}
                    for n in niveaux_ifc],
        "espaces": espaces,
        "portes": portes,
        "liaisons": liaisons,
        "anomalies": (anomalies_espaces
                      + anomalies.homonymes(espaces)
                      + anomalies.escaliers_mal_rattaches(m, niveaux_ifc, echelle)
                      + anomalies_portes),
    }


def run(m, chemin_sortie="geometry.json"):
    geometry = get_geometry(m)
    with open(chemin_sortie, "w", encoding="utf-8") as f:
        json.dump(geometry, f, ensure_ascii=False, indent=2)
    return geometry
