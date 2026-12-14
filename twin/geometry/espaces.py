"""Espaces : contour au sol, hauteur, niveau et occupabilité (M1.1), avec les anomalies F1."""
import uuid

import ifcopenshell.geom
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.util.shape
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from twin.geometry.anomalies import anomalie
from twin.geometry.ifc import IFCType, niveau_par_altitude, niveaux_espace, settings
from twin.geometry.parametres import HAUTEUR_OCCUPABLE_MIN, SURFACE_OCCUPABLE_MIN, TOL_SOL


def lire_espaces(m, niveaux_ifc, echelle):
    """Lit les espaces de la maquette. Retourne :
    - espaces   : la liste écrite dans geometry.json ;
    - formes    : GlobalId -> {"contour", "etendue" (z bas, z haut), "virtuel"}, pour les portes et les liaisons ;
    - gids      : id de l'entité IFC -> GlobalId retenu (différent de l'original si anomalie F1) ;
    - anomalies : les anomalies F1 trouvées."""
    espaces, formes, gids, anomalies = [], {}, {}, []

    for espace in m.by_type(IFCType.SPACE):
        geo = ifcopenshell.geom.create_shape(settings, espace).geometry
        sommets = ifcopenshell.util.shape.get_vertices(geo)
        hauteur = ifcopenshell.util.shape.get_z(geo)
        z_bas = sommets[:, 2].min()

        gid = globalid_valide(espace, formes, anomalies)
        gids[espace.id()] = gid
        niveau = niveau_de_l_espace(espace, gid, z_bas, niveaux_ifc, echelle, anomalies)

        contour = contour_au_sol(sommets, ifcopenshell.util.shape.get_faces(geo), z_bas)
        # get_footprint_area renvoyait 0 pour les couloirs A201/B201, je calcule donc la surface
        # directement sur le contour, j'imagine que ça doit être une des incohérences
        surface = contour.area

        formes[gid] = {
            "contour": contour,
            "etendue": (z_bas, z_bas + hauteur),
            "virtuel": any(b.PhysicalOrVirtualBoundary == "VIRTUAL" for b in espace.BoundedBy),
        }

        psets = ifcopenshell.util.element.get_psets(espace)
        espaces.append({
            "globalId": gid,
            "nom": espace.Name,
            "type": espace.LongName,
            "categorie": psets.get("PSet_Revit_Identity Data", {}).get("OmniClass Table 13 Category"),
            "niveau_globalId": niveau.GlobalId if niveau else None,
            "polygone_xy": [[round(x, 3), round(y, 3)] for x, y in contour.exterior.coords],
            "surface_m2": round(surface, 3),
            "hauteur_m": round(hauteur, 3),
            # Je ne savais pas vraiment comment définir si un espace est occupable ou pas, et comme F3
            # indique que chaque pièce occupable doit être équipée d'un capteur, je préfère ne pas faire
            # une règle trop stricte : un espace est occupable s'il est assez haut et assez grand (on ne
            # séjourne pas dans un placard). Il doit aussi être relié au reste du bâtiment :
            # vérifié après les liaisons (marquer_non_occupables).
            "occupable": hauteur >= HAUTEUR_OCCUPABLE_MIN and surface >= SURFACE_OCCUPABLE_MIN,
        })

    return espaces, formes, gids, anomalies


#F1 : GlobalId unique et bien formé, sinon un GlobalId déterministe (pour que la sortie soit
#identique d'une exécution à l'autre)
def globalid_valide(espace, deja_pris, anomalies):
    gid = espace.GlobalId
    if gid and len(gid) == 22 and gid not in deja_pris:
        return gid

    nouveau = ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_OID, f"{gid}-{espace.id()}").hex)
    probleme = "déjà utilisé par un autre espace" if gid in deja_pris else "manquant ou mal formé"
    anomalies.append(anomalie(
        gid or "",
        f"L'espace {espace.Name} a un GlobalId {probleme} ({gid!r}).",
        f"Nouveau GlobalId généré pour cet espace : {nouveau}."))
    return nouveau


#F1 : exactement un niveau, sinon celui qui correspond à l'altitude du sol de l'espace
def niveau_de_l_espace(espace, gid, z_bas, niveaux_ifc, echelle, anomalies):
    rattaches = niveaux_espace(espace)
    if len(rattaches) == 1:
        return rattaches[0]

    candidats = rattaches or niveaux_ifc
    niveau = niveau_par_altitude(candidats, z_bas, echelle) if candidats else None
    anomalies.append(anomalie(
        gid,
        f"L'espace {espace.Name} est rattaché à {len(rattaches)} niveau(x) "
        f"{[n.Name for n in rattaches]} au lieu d'exactement un.",
        f"Niveau déduit de l'altitude du sol de l'espace ({z_bas:.2f} m) : "
        f"{niveau.Name if niveau else 'aucun niveau dans la maquette'}."))
    return niveau


#Contour au sol : je garde les triangles de la géométrie qui sont au niveau le plus bas (z_bas),
#je les transforme en polygones 2D, et l'union de ces polygones donne le contour de l'espace
def contour_au_sol(sommets, faces, z_bas):
    triangles_sol = [Polygon(sommets[f, :2]) for f in faces
                     if np.allclose(sommets[f, 2], z_bas, atol=TOL_SOL)]
    return unary_union(triangles_sol)


#Un espace sans aucune liaison ni sortie n'est pas occupable : on ne peut ni y entrer, ni en évacuer
def marquer_non_occupables(espaces, liaisons, portes):
    relies = {gid for liaison in liaisons for gid in (liaison["de"], liaison["vers"])}
    relies |= {porte["espaces"][0] for porte in portes if porte["sortie"]}
    for espace in espaces:
        if espace["globalId"] not in relies:
            espace["occupable"] = False
