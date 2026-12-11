
import json
import ifcopenshell
import ifcopenshell.util.element
from enum import StrEnum

import ifcopenshell.geom
import ifcopenshell.util.shape
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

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

    # Espaces
    for espace in m.by_type(IFCType.SPACE):
        niveau = ifcopenshell.util.element.get_aggregate(espace)
        psets = ifcopenshell.util.element.get_psets(espace)
        categorie = psets.get("PSet_Revit_Identity Data", {}).get("OmniClass Table 13 Category")

        geo = ifcopenshell.geom.create_shape(settings, espace).geometry

        hauteur = ifcopenshell.util.shape.get_z(geo)
        surface = ifcopenshell.util.shape.get_footprint_area(geo)

        sommets = ifcopenshell.util.shape.get_vertices(geo)
        faces = ifcopenshell.util.shape.get_faces(geo)

        # Pour récuperer le contour au sol, je regarde d'abord quels triangles sont au niveau le plus bas (z_min)
        # et je les transforme en polygones 2D, ensuite je fais l'union de tous ces polygones pour obtenir le contour de l'espace.
        z_bas = sommets[:, 2].min()
        triangles_sol = []
        for f in faces:
            if np.allclose(sommets[f, 2], z_bas, atol=1e-3):
            
                triangles_sol.append(Polygon(sommets[f, :2]))

        contour = unary_union(triangles_sol)
        polygone = [[round(x, 3), round(y, 3)] for x, y in contour.exterior.coords]

        #Je ne savais pas vraiment comment définir si un espace est occupable ou pas,
        #et comme F3 dans ontologie indique que chaque pièce occupable doit être équipé d'un capteur
        #Je préfère ne pas faire une règle trop stricte et je considère qu'un espace est occupable 
        # si sa hauteur est supérieure à 1.8m et sa surface supérieure à 1m².
        occupable = hauteur >= 1.8 and surface >= 1.0

        geometry["espaces"].append({
            "globalId": espace.GlobalId,
            "nom": espace.Name,
            "type": espace.LongName,
            "categorie": categorie,
            "niveau_globalId": niveau.GlobalId if niveau else None,
            "polygone_xy": polygone,
            "surface_m2": round(surface, 3),
            "hauteur_m": round(hauteur, 3),
            "occupable": occupable,
        })

    return geometry

if __name__ == "__main__":

    m = ifcopenshell.open(IFC_FILE)

    #show_geometry(m)

    with open("geometry.json", "w", encoding="utf-8") as f:
        json.dump(get_geometry(m), f, ensure_ascii=False, indent=2)
