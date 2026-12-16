"""M2.2 – Éléments que geometry.json ne transporte pas, relus dans l'IFC : escaliers, équipements SSI,
largeur des portes et surface GSA des espaces.

Chaque élément est placé dans un espace de geometry.json à partir de sa position, et à un niveau
(celui de l'IFC, corrigé par la géométrie s'ils se contredisent, cf. escalier B du Duplex).
"""
import re

import ifcopenshell.util.element
import ifcopenshell.util.unit
from rdflib import RDF, RDFS, Literal
from shapely.geometry import Point, Polygon

from twin.geometry import niveau_element, position_element
from .vocabulaire import BOT, SSI, decimal, iri

TOL_ESPACE = 0.05   # m : un point posé sur un mur compte encore pour l'espace voisin

# Les classes IFC ne sont pas fiables : dans la maquette électrique du Duplex (WBDG), Revit exporte les
# détecteurs de fumée en IfcFlowController. On reconnaît donc un équipement par son type prédéfini IFC
# quand il existe, sinon par son nom (le premier motif reconnu l'emporte).
TYPES_PREDEFINIS = {
    "SMOKESENSOR": SSI.SmokeDetector,
    "HEATSENSOR": SSI.HeatDetector,
    "MANUALPULLBOX": SSI.ManualCallPoint,
    "BREAKGLASSBUTTON": SSI.ManualCallPoint,
}
MOTIFS_NOM = [
    (r"smoke\s*detector|d[ée]tecteur\s*(optique|de\s*fum[ée]e)", SSI.SmokeDetector),
    (r"heat\s*detector|d[ée]tecteur\s*(de\s*chaleur|thermique)", SSI.HeatDetector),
    (r"manual\s*call|pull\s*station|break\s*glass|d[ée]clencheur\s*manuel", SSI.ManualCallPoint),
    (r"\bcamera\b|cam[ée]ra|cctv", SSI.Camera),
    (r"fire\s*alarm|alarme\s*incendie|\bsounder\b|sir[eè]ne|\bstrobe\b", SSI.SafetyDevice),
]


# ---------- Placement dans les espaces ----------

def espace_contenant(geo, point, niveau_gid=None, preferer=None):
    """GlobalId de l'espace dont le contour contient le point (de préférence sur le niveau donné)."""
    candidats = [e for e in geo["espaces"]
                 if Polygon(e["polygone_xy"]).buffer(TOL_ESPACE).contains(Point(point[0], point[1]))]
    if niveau_gid:
        candidats = [e for e in candidats if e["niveau_globalId"] == niveau_gid] or candidats
    if preferer:
        candidats = [e for e in candidats if preferer(e)] or candidats
    if not candidats:
        return None
    # Espaces superposés sur plusieurs niveaux : le plus haut dont le sol est sous le point
    altitude = {n["globalId"]: n["altitude_m"] for n in geo["niveaux"]}
    sous = [e for e in candidats if altitude.get(e["niveau_globalId"], 0) <= point[2] + 0.3] or candidats
    return max(sous, key=lambda e: altitude.get(e["niveau_globalId"], 0))["globalId"]


def placer(element, m, geo, preferer=None):
    """(niveau, espace) d'un élément IFC, en GlobalId, ou None s'il est hors de tout espace."""
    echelle = ifcopenshell.util.unit.calculate_unit_scale(m)
    point = position_element(element, echelle)
    retenu, _, _ = niveau_element(element, m.by_type("IfcBuildingStorey"), echelle)
    niveau = retenu.GlobalId if retenu is not None and retenu.GlobalId in {n["globalId"] for n in geo["niveaux"]} else None
    espace = espace_contenant(geo, point, niveau, preferer) if point else None
    return niveau, espace


# ---------- Écriture d'un équipement ----------

def ecrire_equipement(g, noeud, classe, espace_gid, niveau_gid, nom):
    """Type, nom et localisation d'un équipement. Zones de détection et couverture : traitées en M4."""
    g.add((noeud, RDF.type, classe))
    g.add((noeud, RDFS.label, Literal(nom)))
    g.add((noeud, SSI.isLocatedIn, iri("Espace", espace_gid)))
    g.add((iri("Espace", espace_gid), BOT.containsElement, noeud))   # le même lien, vu par BOT
    g.add((noeud, SSI.onStorey, iri("Niveau", niveau_gid)))          # écrit : pyshacl -i rdfs ne le déduit pas


# ---------- Escaliers ----------

def est_cage_escalier(espace):
    texte = f"{espace.get('categorie') or ''} {espace.get('type') or ''}".lower()
    return texte.startswith("13-85 21 11") or "stair" in texte


def ajouter_escaliers(g, m, geo):
    niveau_espace = {e["globalId"]: e["niveau_globalId"] for e in geo["espaces"]}
    for escalier in m.by_type("IfcStair"):
        s = iri("Escalier", escalier.GlobalId)
        g.add((s, RDF.type, SSI.Stair))
        g.add((s, SSI.ifcGlobalId, Literal(escalier.GlobalId)))
        g.add((s, RDFS.label, Literal(escalier.Name or "Escalier")))

        niveau, espace = placer(escalier, m, geo, preferer=est_cage_escalier)
        if espace:
            # bot:containsElement et non ssi:isLocatedIn : le domaine de ce dernier (ssi:SafetyDevice)
            # ferait déduire qu'un escalier est un équipement SSI
            g.add((iri("Espace", espace), BOT.containsElement, s))
            niveau = niveau or niveau_espace[espace]
        if niveau:
            g.add((s, SSI.onStorey, iri("Niveau", niveau)))
    return len(m.by_type("IfcStair"))


# ---------- Équipements SSI de l'IFC (aucun dans le Duplex de l'exercice) ----------

def classe_equipement(element):
    type_ifc = ifcopenshell.util.element.get_type(element)
    for source in (element, type_ifc):
        predefini = getattr(source, "PredefinedType", None)
        if predefini in TYPES_PREDEFINIS:
            return TYPES_PREDEFINIS[predefini]
    texte = " ".join(filter(None, [element.Name, element.ObjectType, getattr(type_ifc, "Name", None)]))
    return next((classe for motif, classe in MOTIFS_NOM if re.search(motif, texte, re.IGNORECASE)), None)


def ajouter_equipements_ifc(g, m, geo):
    """Retourne le nombre d'équipements écrits et les GlobalId de ceux hors de tout espace."""
    niveau_espace = {e["globalId"]: e["niveau_globalId"] for e in geo["espaces"]}
    ecrits, non_places = 0, []
    for element in m.by_type("IfcElement"):
        classe = classe_equipement(element)
        if classe is None:
            continue
        _, espace = placer(element, m, geo)
        if not espace or not niveau_espace[espace]:
            non_places.append(element.GlobalId)
            continue
        d = iri("Equipement", element.GlobalId)
        ecrire_equipement(g, d, classe, espace, niveau_espace[espace], element.Name or "")
        g.add((d, SSI.ifcGlobalId, Literal(element.GlobalId)))
        ecrits += 1
    return ecrits, non_places


# ---------- Dimensions déclarées dans l'IFC ----------

# Surface du guide BIM de la GSA. Elle diffère de ssi:area, la surface que le M1 calcule sur le contour.
PSET_GSA, SURFACE_GSA = "GSA Space Areas", "GSA BIM Area"


def entite(m, gid):
    """Entité IFC d'un GlobalId, ou None (GlobalId régénéré au M1 après une anomalie F1)."""
    try:
        return m.by_guid(gid)
    except RuntimeError:
        return None


def ajouter_dimensions(g, m, geo):
    """Largeur des portes (attribut IFC OverallWidth) et surface GSA des espaces, quand la maquette les
    donne, convertis en m et m². Retourne le nombre de portes et d'espaces renseignés."""
    echelle_longueur = ifcopenshell.util.unit.calculate_unit_scale(m)
    echelle_surface = ifcopenshell.util.unit.calculate_unit_scale(m, "AREAUNIT")

    portes = 0
    for porte in geo["portes"]:
        largeur = getattr(entite(m, porte["globalId"]), "OverallWidth", None)
        if porte["espaces"] and largeur:   # mêmes portes que dans le graphe (construction.ajouter_portes)
            g.add((iri("Porte", porte["globalId"]), SSI.width, decimal(round(largeur * echelle_longueur, 3))))
            portes += 1

    espaces = 0
    for espace in geo["espaces"]:
        element = entite(m, espace["globalId"])
        surface = ifcopenshell.util.element.get_pset(element, PSET_GSA, SURFACE_GSA) if element else None
        if surface:
            g.add((iri("Espace", espace["globalId"]), SSI.gsaBimArea, decimal(round(surface * echelle_surface, 3))))
            espaces += 1
    return portes, espaces
