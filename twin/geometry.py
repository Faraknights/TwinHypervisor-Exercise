
import json
import uuid
import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.placement
from enum import StrEnum

import ifcopenshell.geom
import ifcopenshell.util.shape
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import unary_union

import ifcopenshell.util.unit
import ifcopenshell.guid

IFC_FILE = "duplex_TwinHypervisor.ifc"

settings = ifcopenshell.geom.settings()
settings.set("use-world-coords", True) 

class IFCType(StrEnum):
    BUILDING_STOREY = "IfcBuildingStorey"
    SPACE = "IfcSpace"
    DOOR = "IfcDoor"
    STAIR = "IfcStair"
    STAIR_FLIGHT = "IfcStairFlight"
    WALL = "IfcWall"
    OPENING_ELEMENT = "IfcOpeningElement"
    WINDOW = "IfcWindow"
    SLAB = "IfcSlab"
    COVERING = "IfcCovering"


class TypeLiaison(StrEnum):
    PORTE = "porte"
    OUVERTURE = "ouverture"
    ESCALIER = "escalier"


TOL_NIVEAU = 0.3
TOL_CONTACT = 0.05  
LARGEUR_MIN = 0.5
DIST_PORTE = 0.3 

"""
def show_geometry(m):
    # M1.1

    ## Afficher les étages et les espaces
    niveaux = m.by_type(IFCType.BUILDING_STOREY)
    espaces = m.by_type(IFCType.SPACE)

    for niveau in niveaux:
        print(f"\n{niveau.Name} (altitude : {niveau.Elevation} m)")

        espaces_niveau = []

        for espace in espaces:
            conteneur = ifcopenshell.util.element.get_aggregate(espace)

            if conteneur and conteneur.GlobalId == niveau.GlobalId:
                espaces_niveau.append(espace)

        if not espaces_niveau:
            print("Aucun espace trouvé.")
            continue

        for espace in espaces_niveau:
            psets = ifcopenshell.util.element.get_psets(espace)
            categorie = psets.get("PSet_Revit_Identity Data", {}).get("OmniClass Table 13 Category")
            print(f"  - {espace.Name} : [{categorie}] {espace.LongName}")

    ## Afficher les portes et les espaces qu'elles relient
    print("\n=== Portes ===")
    for porte in m.by_type(IFCType.DOOR):
        niveau = ifcopenshell.util.element.get_container(porte)

        espaces_porte = {}
        exterieur = False
        for limite in porte.ProvidesBoundaries:
            espaces_porte[limite.RelatingSpace.GlobalId] = limite.RelatingSpace
            if limite.InternalOrExternalBoundary == "EXTERNAL":
                exterieur = True

        noms = sorted(e.Name for e in espaces_porte.values())

        if len(noms) == 1 and exterieur:
            liaison = f"{noms[0]} <-> EXTÉRIEUR   (sortie)"
        elif len(noms) == 2:
            liaison = f"{noms[0]} <-> {noms[1]}"
        else:
            liaison = f"{' / '.join(noms)}   (!) {len(noms)} espaces"

        print(f"  [{niveau.Name}] {liaison:<40} largeur {porte.OverallWidth:.2f} m")
"""
#Distance d'évacuation de Pang (§4.1.3, Fig. 4)
def distance_evacuation(contour, passage):

    bord = contour.exterior
    porte = bord.interpolate(bord.project(passage))

    points = [Point(c) for c in bord.coords[:-1]] + [porte]
    interieur = contour.buffer(1e-6)  

    def visible(p, q):
        return interieur.covers(LineString([p, q]))

    #Djikstra
    dist = [float("inf")] * len(points)
    dist[-1] = 0.0
    restants = set(range(len(points)))
    while restants:
        i = min(restants, key=lambda k: dist[k])
        restants.remove(i)
        for j in restants:
            if visible(points[i], points[j]):
                dist[j] = min(dist[j], dist[i] + points[i].distance(points[j]))

    return round(max(dist[:-1]), 3)

def niveaux_espace(espace):
    return [r.RelatingObject for r in espace.Decomposes
            if r.RelatingObject.is_a(IFCType.BUILDING_STOREY)]


def niveau_par_altitude(niveaux, z, echelle):
    # Le niveau le plus haut dont l'altitude est sous le sol de l'espace, sinon le plus bas
    tries = sorted(niveaux, key=lambda n: (n.Elevation or 0) * echelle)
    dessous = [n for n in tries if (n.Elevation or 0) * echelle <= z + TOL_NIVEAU]
    return dessous[-1] if dessous else tries[0]


def position_element(element, echelle):
    """Point (x, y, z_bas) en mètres d'un élément : centre de sa géométrie et de celle de ses parties
    (un IfcStair n'a souvent pas de géométrie propre, ce sont ses volées qui en ont), sinon son placement."""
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
    if sommets:
        xs, ys, zs = zip(*sommets)
        return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, min(zs)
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
    altitude = (declare.Elevation or 0) * echelle
    if abs(altitude - (attendu.Elevation or 0) * echelle) > TOL_NIVEAU and abs(point[2] - altitude) > TOL_NIVEAU:
        return attendu, declare, point[2]
    return declare, declare, point[2]


def get_geometry(m):
    geometry = {
        "niveaux": [],
        "espaces": [],
        "portes": [],
        "liaisons": [],
        "anomalies": [],
    }

    # Niveaux
    for niveau in m.by_type(IFCType.BUILDING_STOREY):
        geometry["niveaux"].append({
            "globalId": niveau.GlobalId,
            "nom": niveau.Name,
            "altitude_m": round(niveau.Elevation, 3),
        })

    # Infos pour les liaisons
    contours = {} 
    a_virtuel = {}
    gids = {}   # id de l'entité IFC -> GlobalId retenu (différent de l'original si anomalie F1)
    echelle = ifcopenshell.util.unit.calculate_unit_scale(m)
    niveaux_ifc = m.by_type(IFCType.BUILDING_STOREY)

    # Espaces
    for espace in m.by_type(IFCType.SPACE):
        psets = ifcopenshell.util.element.get_psets(espace)
        categorie = psets.get("PSet_Revit_Identity Data", {}).get("OmniClass Table 13 Category")

        geo = ifcopenshell.geom.create_shape(settings, espace).geometry

        hauteur = ifcopenshell.util.shape.get_z(geo)

        sommets = ifcopenshell.util.shape.get_vertices(geo)
        faces = ifcopenshell.util.shape.get_faces(geo)

        # Pour récuperer le contour au sol, je regarde d'abord quels triangles sont au niveau le plus bas (z_min)
        # et je les transforme en polygones 2D, ensuite je fais l'union de tous ces polygones pour obtenir le contour de l'espace.
        z_bas = sommets[:, 2].min()

        # F1 : GlobalId unique et bien formé
        gid = espace.GlobalId
        if not gid or len(gid) != 22 or gid in contours:
            # GlobalId déterministe pour que la sortie soit identique d'une exécution à l'autre
            nouveau = ifcopenshell.guid.compress(uuid.uuid5(uuid.NAMESPACE_OID, f"{gid}-{espace.id()}").hex)
            geometry["anomalies"].append({
                "element_globalId": gid or "",
                "description": f"L'espace {espace.Name} a un GlobalId "
                               f"{'déjà utilisé par un autre espace' if gid in contours else 'manquant ou mal formé'} ({gid!r}).",
                "traitement": f"Nouveau GlobalId généré pour cet espace : {nouveau}.",
            })
            gid = nouveau
        gids[espace.id()] = gid

        # F1 : exactement un niveau
        rattaches = niveaux_espace(espace)
        if len(rattaches) == 1:
            niveau = rattaches[0]
        else:
            niveau = niveau_par_altitude(rattaches or niveaux_ifc, z_bas, echelle) if (rattaches or niveaux_ifc) else None
            geometry["anomalies"].append({
                "element_globalId": gid,
                "description": f"L'espace {espace.Name} est rattaché à {len(rattaches)} niveau(x) "
                               f"{[n.Name for n in rattaches]} au lieu d'exactement un.",
                "traitement": f"Niveau déduit de l'altitude du sol de l'espace ({z_bas:.2f} m) : "
                              f"{niveau.Name if niveau else 'aucun niveau dans la maquette'}.",
            })

        triangles_sol = []
        for f in faces:
            if np.allclose(sommets[f, 2], z_bas, atol=1e-3):
            
                triangles_sol.append(Polygon(sommets[f, :2]))

        contour = unary_union(triangles_sol)
        polygone = [[round(x, 3), round(y, 3)] for x, y in contour.exterior.coords]

        # get_footprint_area renvoyait 0 pour les couloirs A201/B201, je calcule donc la surface
        # directement sur le contour, j'imagine que ça doit être une des incohérence
        surface = contour.area

        #Je ne savais pas vraiment comment définir si un espace est occupable ou pas,
        #et comme F3 dans ontologie indique que chaque pièce occupable doit être équipé d'un capteur
        #Je préfère ne pas faire une règle trop stricte et je considère qu'un espace est occupable 
        # si sa hauteur est supérieure à 1.8m et sa surface supérieure à 2m² (on ne séjourne pas dans
        # un placard). Il doit aussi être relié au reste du bâtiment : vérifié après les liaisons.
        occupable = hauteur >= 1.8 and surface >= 2.0

        contours[gid] = contour
        a_virtuel[gid] = any(
            b.PhysicalOrVirtualBoundary == "VIRTUAL" for b in espace.BoundedBy
        )

        geometry["espaces"].append({
            "globalId": gid,
            "nom": espace.Name,
            "type": espace.LongName,
            "categorie": categorie,
            "niveau_globalId": niveau.GlobalId if niveau else None,
            "polygone_xy": polygone,
            "surface_m2": round(surface, 3),
            "hauteur_m": round(hauteur, 3),
            "occupable": occupable,
        })

    # ANOMALIE, deux espaces portent le même nom (le nom sert aux humains et aux réponses de l'agent,
    # l'identification se fait par GlobalId)
    par_nom = {}
    for e in geometry["espaces"]:
        par_nom.setdefault(e["nom"], []).append(e)
    for nom, homonymes in par_nom.items():
        if len(homonymes) > 1:
            for e in homonymes[1:]:
                geometry["anomalies"].append({
                    "element_globalId": e["globalId"],
                    "description": f"Le nom d'espace {nom} est porté par {len(homonymes)} espaces "
                                   f"({', '.join(h['type'] or '?' for h in homonymes)}).",
                    "traitement": "Nom conservé tel quel ; les espaces sont identifiés par leur GlobalId "
                                  "dans geometry.json et dans le graphe.",
                })

    # ANOMALIE, escalier rattaché à un niveau incompatible avec sa géométrie
    for escalier in m.by_type(IFCType.STAIR):
        retenu, declare, z_bas = niveau_element(escalier, niveaux_ifc, echelle)
        if declare is not None and retenu is not None and retenu != declare:
            geometry["anomalies"].append({
                "element_globalId": escalier.GlobalId,
                "description": f"L'escalier {escalier.Name} est rattaché au niveau {declare.Name} "
                               f"({(declare.Elevation or 0) * echelle:.2f} m) mais sa géométrie commence à "
                               f"{z_bas:.2f} m.",
                "traitement": f"Niveau déduit de la géométrie : {retenu.Name} (utilisé dans le graphe).",
            })

    # Portes : chaîne de Pang (Fig. 3b) porte -> ouverture -> mur -> espaces bordés par le mur
    noms = {e["globalId"]: e["nom"] for e in geometry["espaces"]}
    centres_porte = {}   # globalId de la porte -> centre (point de passage pour les distances)
    for porte in m.by_type(IFCType.DOOR):

        espaces_mur = set()
        for remplissage in porte.FillsVoids:
            ouverture = remplissage.RelatingOpeningElement
            for percement in ouverture.VoidsElements: 
                mur = percement.RelatingBuildingElement 
                for limite in mur.ProvidesBoundaries:
                    espaces_mur.add(gids[limite.RelatingSpace.id()])

        #Un mur peut border une multitude d'espaces: on ne garde que ceux qui sont à côté de la porte
        sommets_porte = ifcopenshell.util.shape.get_vertices(
            ifcopenshell.geom.create_shape(settings, porte).geometry)
        centre = Point((sommets_porte[:, :2].min(axis=0) + sommets_porte[:, :2].max(axis=0)) / 2)
        espaces_porte = sorted(gid for gid in espaces_mur
                               if contours[gid].distance(centre) < DIST_PORTE)

        # ANOMALIE, une porte a deux côtés : plus de deux espaces à proximité (espaces qui se chevauchent,
        # ou porte au coin de plusieurs pièces). On garde les deux plus proches de son centre (F2).
        if len(espaces_porte) > 2:
            proches = sorted(espaces_porte, key=lambda gid: contours[gid].distance(centre))[:2]
            geometry["anomalies"].append({
                "element_globalId": porte.GlobalId,
                "description": f"La porte {porte.Name} touche {len(espaces_porte)} espaces "
                               f"{[noms[g] for g in espaces_porte]} au lieu de deux au plus.",
                "traitement": f"On garde les deux espaces les plus proches du centre de la porte : "
                              f"{[noms[g] for g in proches]}.",
            })
            espaces_porte = sorted(proches)

        # ANOMALIE, si les espaces trouvé difèrent de ceux trouvés par la chaîne mur -> ouverture -> porte, on garde le résultat de la chaîne
        espaces_limites = sorted({gids[lim.RelatingSpace.id()] for lim in porte.ProvidesBoundaries})

        # ANOMALIE, porte rattachée à aucun niveau (pas de IfcRelContainedInSpatialStructure)
        if not porte.ContainedInStructure and not ifcopenshell.util.element.get_aggregate(porte):
            murs = [p.RelatingBuildingElement for r in porte.FillsVoids for p in r.RelatingOpeningElement.VoidsElements]
            niveau_mur = next((ifcopenshell.util.element.get_container(mur) for mur in murs
                               if ifcopenshell.util.element.get_container(mur)), None)
            geometry["anomalies"].append({
                "element_globalId": porte.GlobalId,
                "description": f"La porte {porte.Name} n'est rattachée à aucun niveau "
                               f"(aucune relation IfcRelContainedInSpatialStructure).",
                "traitement": f"Niveau déduit du mur qu'elle perce : {niveau_mur.Name if niveau_mur else 'inconnu'} ; "
                              f"ses espaces sont donnés par la chaîne mur -> ouverture -> porte.",
            })

        # ANOMALIE, la porte ne touche aucun espace : ni la chaîne ni les limites ne la relient à quoi que ce soit
        # (sans ce cas, deux listes vides sont "égales" et la porte disparaissait du graphe sans explication)
        if not espaces_porte:
            if not porte.FillsVoids:
                cause = "elle n'est insérée dans aucune ouverture (pas de IfcRelFillsElement)"
            elif not espaces_mur:
                cause = "le mur qui la porte ne borde aucun espace"
            else:
                cause = f"aucun espace bordé par son mur n'est à moins de {DIST_PORTE} m de la porte"
            if espaces_limites:
                cause += f" (ses limites d'espace donnent pourtant {[noms[g] for g in espaces_limites]})"
            geometry["anomalies"].append({
                "element_globalId": porte.GlobalId,
                "description": f"La porte {porte.Name} ne relie aucun espace : {cause}.",
                "traitement": "Porte conservée dans geometry.json, mais ignorée pour les liaisons et le graphe.",
            })
        elif espaces_limites != espaces_porte:
            geometry["anomalies"].append({
                "element_globalId": porte.GlobalId,
                "description": f"Les limites de la porte {porte.Name} donnent les espaces "
                               f"{[noms[g] for g in espaces_limites]}, mais la chaîne mur -> ouverture -> porte "
                               f"et la position de la porte donnent {[noms[g] for g in espaces_porte]}.",
                "traitement": "On garde le résultat de la chaîne mur -> ouverture -> porte.",
            })

        centres_porte[porte.GlobalId] = centre
        sortie = len(espaces_porte) == 1   # un seul espace d'un côté : l'autre côté est l'extérieur

        geometry["portes"].append({
            "globalId": porte.GlobalId,
            "largeur_m": round(porte.OverallWidth, 3) if porte.OverallWidth else None,
            "espaces": espaces_porte,
            "sortie": sortie,
            "centre_xy": [round(centre.x, 3), round(centre.y, 3)],
            # Pour une sortie : distance du point le plus défavorable de l'espace jusqu'à la porte
            "distance_sortie_m": distance_evacuation(contours[espaces_porte[0]], centre) if sortie else None,
        })
    
    # Liaisons
    paires = {}
    passages = {}   # paire -> point de passage (centre de la porte, ou milieu du bord commun)

    # Liaisons par portes
    for porte in geometry["portes"]:
        if len(porte["espaces"]) == 2:
            paire = frozenset(porte["espaces"])
            paires[paire] = TypeLiaison.PORTE
            passages[paire] = centres_porte[porte["globalId"]]

    # Liaisons par portes ouvertures et escaliers (limites virtuelles de Pang).
    # Contrairement a Pang j'ai l'impression que la maquette n'a pas d'IfcVirtualElement
    # donc je considère que deux espaces sont reliés s'ils ont une limite VIRTUAL et que
    # leurs contours se touchent sur au moins 0,5 m (entre deux pièces séparées par un mur, 
    # il y a l'épaisseur du mur, donc pas de contact).
    espaces = geometry["espaces"]
    for espace_a in espaces:
        if not a_virtuel[espace_a["globalId"]]:
            continue

        categorie = espace_a["categorie"] or ""
        espace_a_escalier = categorie.startswith("13-85 21 11") or "Stairway" in categorie

        for espace_b in espaces:
            if espace_b["globalId"] == espace_a["globalId"] or not a_virtuel[espace_b["globalId"]]:
                continue

            categorie = espace_b["categorie"] or ""
            espace_b_escalier = categorie.startswith("13-85 21 11") or "Stairway" in categorie

            # Même niveau obligatoire, sauf pour une cage d'escalier qui traverse les niveaux
            if espace_a["niveau_globalId"] != espace_b["niveau_globalId"] and not (espace_a_escalier or espace_b_escalier):
                continue

            # Longueur du contour de b qui passe à moins de LARGEUR_MIN du contour de a
            contact = contours[espace_a["globalId"]].buffer(TOL_CONTACT).intersection(
                contours[espace_b["globalId"]].exterior)
            if contact.length < LARGEUR_MIN:
                continue

            paire = frozenset((espace_a["globalId"], espace_b["globalId"]))
            if paire not in paires:
                paires[paire] = TypeLiaison.ESCALIER if (espace_a_escalier or espace_b_escalier) else TypeLiaison.OUVERTURE
                passages[paire] = contact.centroid   # milieu du bord commun = milieu de l'ouverture

    # Distance d'évacuation dans les deux sens (comme les EvacuationDistance from/to de Pang) :
    # elle part du point le plus défavorable de l'espace de départ, donc A -> B != B -> A
    for paire, type_liaison in paires.items():
        de, vers = sorted(paire)
        geometry["liaisons"].append({
            "de": de,
            "vers": vers,
            "type": type_liaison,
            "distance_de_vers_m": distance_evacuation(contours[de], passages[paire]),
            "distance_vers_de_m": distance_evacuation(contours[vers], passages[paire]),
        })

    # Un espace sans aucune liaison ni sortie n'est pas occupable : on ne peut ni y entrer, ni en évacuer
    relies = {gid for paire in paires for gid in paire}
    relies |= {porte["espaces"][0] for porte in geometry["portes"] if porte["sortie"]}
    for espace in espaces:
        if espace["globalId"] not in relies:
            espace["occupable"] = False

    return geometry

def run(m, chemin_sortie="geometry.json"):
    geometry = get_geometry(m)

    with open(chemin_sortie, "w", encoding="utf-8") as f:
        json.dump(geometry, f, ensure_ascii=False, indent=2)

    return geometry


if __name__ == "__main__":

    m = ifcopenshell.open(IFC_FILE)

    #show_geometry(m)

    run(m)