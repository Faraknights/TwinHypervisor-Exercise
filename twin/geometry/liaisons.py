"""Liaisons entre espaces (M1.2) : par une porte, par une ouverture sans porte, ou par un escalier.

Chaque liaison porte la distance d'évacuation dans les deux sens (comme les EvacuationDistance
from/to de Pang) : elle part du point le plus défavorable de l'espace de départ, donc A -> B != B -> A.
"""
from enum import StrEnum

from twin.geometry.distances import distance_evacuation
from twin.geometry.ifc import altitude, emprises_escaliers
from twin.geometry.parametres import LARGEUR_MIN, RECOUVREMENT_MIN, TOL_CONTACT, TOL_NIVEAU


class TypeLiaison(StrEnum):
    PORTE = "porte"
    OUVERTURE = "ouverture"
    ESCALIER = "escalier"


def trouver_liaisons(m, espaces, formes, portes, centres, niveaux_ifc, echelle):
    """Liste des liaisons écrite dans geometry.json."""
    altitudes = {n.GlobalId: altitude(n, echelle) for n in niveaux_ifc}
    escaliers = emprises_escaliers(m)

    # Paire d'espaces -> (type, point de passage). Les portes d'abord ; une paire déjà reliée par
    # une porte ne l'est pas une seconde fois par une ouverture ou un escalier.
    passages = {}
    for paire, point in par_portes(portes, centres):
        passages[paire] = (TypeLiaison.PORTE, point)
    for paire, type_liaison, point in (par_ouvertures(espaces, formes, escaliers, altitudes)
                                       + par_escaliers(espaces, formes, escaliers, niveaux_ifc, altitudes)):
        passages.setdefault(paire, (type_liaison, point))

    liaisons = []
    for paire, (type_liaison, point) in passages.items():
        de, vers = sorted(paire)
        liaisons.append({
            "de": de,
            "vers": vers,
            "type": type_liaison,
            "point_xy": [round(point.x, 3), round(point.y, 3)],   # point de passage (centre de porte, ouverture, escalier)
            "distance_de_vers_m": distance_evacuation(formes[de]["contour"], point),
            "distance_vers_de_m": distance_evacuation(formes[vers]["contour"], point),
        })
    return liaisons


#Liaisons par portes : le point de passage est le centre de la porte
def par_portes(portes, centres):
    return [(frozenset(porte["espaces"]), centres[porte["globalId"]])
            for porte in portes if len(porte["espaces"]) == 2]


#Liaisons par ouvertures (limites virtuelles de Pang).
#Contrairement à Pang j'ai l'impression que la maquette n'a pas d'IfcVirtualElement, donc je considère
#que deux espaces sont reliés s'ils ont une limite VIRTUAL et que leurs contours se touchent sur au
#moins LARGEUR_MIN (entre deux pièces séparées par un mur, il y a l'épaisseur du mur, donc pas de contact).
def par_ouvertures(espaces, formes, escaliers, altitudes):
    cages = cages_escalier(espaces, formes, escaliers)

    # Une cage d'escalier monte-t-elle jusqu'au sol du niveau de l'espace b ?
    def atteint(cage, b):
        z_bas, z_haut = formes[cage["globalId"]]["etendue"]
        return z_bas - TOL_NIVEAU <= altitudes.get(b["niveau_globalId"], 0) <= z_haut - TOL_NIVEAU

    liaisons = []
    for a in espaces:
        if not formes[a["globalId"]]["virtuel"]:
            continue
        for b in espaces:
            if b["globalId"] == a["globalId"] or not formes[b["globalId"]]["virtuel"]:
                continue
            a_cage, b_cage = a["globalId"] in cages, b["globalId"] in cages

            # Même niveau obligatoire, sauf si une cage d'escalier monte jusqu'au niveau de l'autre espace
            if a["niveau_globalId"] != b["niveau_globalId"] and not (
                    (a_cage and atteint(a, b)) or (b_cage and atteint(b, a))):
                continue

            # Longueur du contour de b qui passe à moins de TOL_CONTACT du contour de a
            contact = formes[a["globalId"]]["contour"].buffer(TOL_CONTACT).intersection(
                formes[b["globalId"]]["contour"].exterior)
            if contact.length < LARGEUR_MIN:
                continue

            type_liaison = TypeLiaison.ESCALIER if (a_cage or b_cage) else TypeLiaison.OUVERTURE
            # Point de passage : milieu du bord commun = milieu de l'ouverture
            liaisons.append((frozenset((a["globalId"], b["globalId"])), type_liaison, contact.centroid))
    return liaisons


#Cages d'escalier : espaces qui contiennent un escalier ou une rampe de la maquette, en plan et en hauteur
#(et pas un nom ou une catégorie propre à un logiciel). Une gaine d'ascenseur ou un volume de toit,
#même hauts, n'en sont pas.
def cages_escalier(espaces, formes, escaliers):
    def contient(espace, emprise, z_min, z_max):
        forme = formes[espace["globalId"]]
        z_bas, z_haut = forme["etendue"]
        return (forme["contour"].intersection(emprise).area >= RECOUVREMENT_MIN
                and z_min < z_haut - TOL_NIVEAU and z_max > z_bas + TOL_NIVEAU)

    return {e["globalId"] for e in espaces if any(contient(e, *escalier) for escalier in escaliers)}


#Liaisons par les escaliers et rampes de la maquette (IfcStair, IfcRamp), utiles quand l'escalier est
#découpé en un espace par niveau, sans limite VIRTUAL (maquette Office par exemple).
#On se fie à la géométrie de l'escalier et pas au niveau auquel l'IFC le rattache (faux dans le Duplex).
def par_escaliers(espaces, formes, escaliers, niveaux_ifc, altitudes):
    niveaux_tries = sorted(niveaux_ifc, key=lambda n: altitudes[n.GlobalId])
    liaisons = []
    for emprise, z_min, z_max in escaliers:
        # Sur chaque niveau traversé, l'espace qui recouvre le plus l'emprise de l'escalier
        traverses = []
        for niveau in niveaux_tries:
            if not z_min - TOL_NIVEAU <= altitudes[niveau.GlobalId] <= z_max + TOL_NIVEAU:
                continue
            recouvrements = [(formes[e["globalId"]]["contour"].intersection(emprise).area, e["globalId"])
                             for e in espaces if e["niveau_globalId"] == niveau.GlobalId]
            surface, gid = max(recouvrements, default=(0, None))
            if surface >= RECOUVREMENT_MIN:
                traverses.append(gid)

        # Les espaces trouvés sont reliés d'un niveau au suivant
        for bas, haut in zip(traverses, traverses[1:]):
            if bas == haut:
                continue
            commun = formes[bas]["contour"].intersection(formes[haut]["contour"])
            point = commun.centroid if not commun.is_empty else emprise.centroid
            liaisons.append((frozenset((bas, haut)), TypeLiaison.ESCALIER, point))
    return liaisons
