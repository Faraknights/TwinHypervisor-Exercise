"""Lecture de la maquette IFC : types utilisés, géométrie d'un élément, niveaux."""
from enum import StrEnum

import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.shape
import numpy as np
from shapely.geometry import box

from twin.geometry.parametres import TOL_NIVEAU

settings = ifcopenshell.geom.settings()
settings.set("use-world-coords", True)


class IFCType(StrEnum):
    BUILDING_STOREY = "IfcBuildingStorey"
    SPACE = "IfcSpace"
    DOOR = "IfcDoor"
    STAIR = "IfcStair"
    STAIR_FLIGHT = "IfcStairFlight"
    RAMP = "IfcRamp"
    WALL = "IfcWall"
    SLAB = "IfcSlab"
    COVERING = "IfcCovering"


#Altitude d'un niveau en mètres (Elevation est dans l'unité de la maquette, et peut manquer)
def altitude(niveau, echelle):
    return (niveau.Elevation or 0) * echelle


#Niveaux auxquels l'IFC rattache un espace (il devrait y en avoir exactement un)
def niveaux_espace(espace):
    return [r.RelatingObject for r in espace.Decomposes
            if r.RelatingObject.is_a(IFCType.BUILDING_STOREY)]


#Le niveau le plus haut dont l'altitude est sous z, sinon le plus bas
def niveau_par_altitude(niveaux, z, echelle):
    tries = sorted(niveaux, key=lambda n: altitude(n, echelle))
    dessous = [n for n in tries if altitude(n, echelle) <= z + TOL_NIVEAU]
    return dessous[-1] if dessous else tries[0]


def sommets_element(element):
    """Sommets (x, y, z) en mètres de la géométrie d'un élément et de celle de ses parties
    (un IfcStair n'a souvent pas de géométrie propre, ce sont ses volées qui en ont)."""
    parties = [element] + list(ifcopenshell.util.element.get_decomposition(element))
    sommets = []
    for partie in parties:
        if not partie.Representation:
            continue
        try:
            forme = ifcopenshell.geom.create_shape(settings, partie)
        except Exception:
            continue
        sommets.extend(ifcopenshell.util.shape.get_vertices(forme.geometry).tolist())
    return np.array(sommets) if sommets else None


def position_element(element, echelle):
    """Point (x, y, z_bas) en mètres d'un élément : centre de sa géométrie, sinon son placement."""
    sommets = sommets_element(element)
    if sommets is not None:
        xs, ys, zs = sommets.T
        return (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2, zs.min()
    if element.ObjectPlacement:
        x, y, z = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)[:3, 3] * echelle
        return x, y, z
    return None


def niveau_element(element, niveaux_ifc, echelle):
    """Niveau d'un élément : celui auquel l'IFC le rattache, sauf si sa géométrie dit autre chose.
    Retourne (niveau retenu, niveau déclaré dans l'IFC, z_bas) ; les deux niveaux diffèrent en cas d'incohérence."""
    declare = ifcopenshell.util.element.get_container(element)
    if declare is not None and not declare.is_a(IFCType.BUILDING_STOREY):
        declare = None
    point = position_element(element, echelle)
    if point is None or not niveaux_ifc:
        return declare, declare, None
    attendu = niveau_par_altitude(niveaux_ifc, point[2], echelle)
    if declare is None:
        return attendu, None, point[2]
    # Incohérent si le sol de l'élément n'est pas entre le niveau déclaré et le niveau au-dessus
    if (abs(altitude(declare, echelle) - altitude(attendu, echelle)) > TOL_NIVEAU
            and abs(point[2] - altitude(declare, echelle)) > TOL_NIVEAU):
        return attendu, declare, point[2]
    return declare, declare, point[2]


def emprises_escaliers(m):
    """(emprise au sol, z bas, z haut) de chaque escalier ou rampe de la maquette, d'après sa géométrie."""
    emprises = []
    for escalier in m.by_type(IFCType.STAIR) + m.by_type(IFCType.RAMP):
        sommets = sommets_element(escalier)
        if sommets is not None:
            xs, ys, zs = sommets.T
            emprises.append((box(xs.min(), ys.min(), xs.max(), ys.max()), zs.min(), zs.max()))
    return emprises
