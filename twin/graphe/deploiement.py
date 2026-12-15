"""M4.4 – Déploiement SSI (devices.json) écrit dans le graphe, pour les formes F3 à F6.

  - chaque équipement : type, espace (ssi:isLocatedIn / bot:containsElement), niveau (ssi:onStorey) ;
  - détecteur (F3, F6)      : ssi:coversSpace son espace, ssi:inDetectionZone sa zone ;
  - déclencheur manuel (F4) : ssi:servesExit sa sortie, ssi:distanceToExit, ssi:inDetectionZone sa zone ;
  - caméra (F5)             : ssi:monitors les chemins d'évacuation dont elle voit au moins un voxel ;
  - chemin d'évacuation (F5): un par espace occupable relié à une sortie, ssi:pathFrom l'espace,
                              ssi:pathTo la sortie, ssi:coverageRatio = part de ses voxels vus ;
  - réseau (M4.3)           : ssi:communicatesWith entre deux équipements qui s'entendent ;
  - le tout réuni en un système SSI (SSN), déployé sur le bâtiment.
"""
import math

from rdflib import RDF, RDFS, Literal

from twin.evacuation import chemins_vers_sortie
from .elements_ifc import ecrire_equipement
from .vocabulaire import EX, SSI, SSN, decimal, iri

CLASSES = {
    "SmokeDetector": SSI.SmokeDetector,
    "HeatDetector": SSI.HeatDetector,
    "ManualCallPoint": SSI.ManualCallPoint,
    "Camera": SSI.Camera,
    "IoTNode": SSI.IoTNode,
}


def noeud_equipement(equipement):
    return iri("Equipement", equipement["id"])


#equipements : liste "equipements" de devices.json ; cellules : voxels de chemin (chemins_evacuation) ;
#vue_par_camera : voxels vus par chaque caméra, dans l'ordre des caméras de devices.json ;
#liens : liaisons radio [a, b, marge] du M4.3, numérotées dans l'ordre de devices.json ;
#chemins : evacuation.chemins_vers_sortie, recalculé s'il n'est pas donné.
#Retourne le nombre d'équipements et de chemins écrits.
def ajouter_deploiement(g, geo, equipements, cellules, vue_par_camera, liens, chemins=None):
    niveau_espace = {e["globalId"]: e["niveau_globalId"] for e in geo["espaces"]}
    portes = {p["globalId"]: p for p in geo["portes"]}

    systeme = EX.SystemeSSI
    g.add((systeme, RDF.type, SSI.FireSafetySystem))
    g.add((EX.Deploiement, RDF.type, SSI.DeviceDeployment))
    g.add((EX.Deploiement, SSN.deployedSystem, systeme))
    g.add((EX.Deploiement, SSN.deployedOnPlatform, EX.Batiment))

    for equipement in equipements:
        d, espace = noeud_equipement(equipement), equipement["espace_globalId"]
        ecrire_equipement(g, d, CLASSES[equipement["type"]], espace, niveau_espace[espace], equipement["id"])
        g.add((systeme, SSN.hasSubSystem, d))
        if "zone_detection" in equipement:
            zone = iri("ZoneDetection", equipement["zone_detection"])
            g.add((zone, RDF.type, SSI.DetectionZone))
            g.add((zone, RDFS.label, Literal(equipement["zone_detection"])))
            g.add((d, SSI.inDetectionZone, zone))
        if equipement["type"] in ("SmokeDetector", "HeatDetector"):
            g.add((d, SSI.coversSpace, iri("Espace", espace)))
        if equipement["type"] == "ManualCallPoint":
            sortie = equipement["sortie_servie_globalId"]
            x, y = portes[sortie]["centre_xy"]
            g.add((d, SSI.servesExit, iri("Porte", sortie)))
            g.add((d, SSI.distanceToExit, decimal(round(math.hypot(equipement["x"] - x, equipement["y"] - y), 3))))

    for a, b, _ in liens:
        g.add((noeud_equipement(equipements[a]), SSI.communicatesWith, noeud_equipement(equipements[b])))

    cameras = [noeud_equipement(e) for e in equipements if e["type"] == "Camera"]
    nb_chemins = ajouter_chemins(g, chemins or chemins_vers_sortie(geo), cellules, cameras, vue_par_camera)
    return len(equipements), nb_chemins


#Un chemin d'évacuation par espace occupable relié à une sortie. Ses voxels : les voxels de chemin des
#espaces qu'il traverse (cellules_de_chemin réunit les tracés de tous les espaces, on ne sait plus quel
#tracé a donné quel voxel ; un couloir partagé compte donc pour tous les chemins qui le traversent).
def ajouter_chemins(g, chemins, cellules, cameras, vue_par_camera):
    vus = set().union(*map(set, vue_par_camera)) if vue_par_camera else set()
    nb = 0
    for depart, chemin in chemins.items():
        if chemin is None:
            continue
        traverses = set(chemin["espaces"])
        voxels = {n for n, c in enumerate(cellules) if traverses.intersection(c["espaces"])}
        p = EX[f"Chemin_{depart}"]
        g.add((p, RDF.type, SSI.EvacuationPath))
        g.add((p, SSI.pathFrom, iri("Espace", depart)))
        g.add((p, SSI.pathTo, iri("Porte", chemin["sortie"])))
        if voxels:
            g.add((p, SSI.coverageRatio, decimal(round(len(voxels & vus) / len(voxels), 3))))
        for camera, vue in zip(cameras, vue_par_camera):
            if voxels.intersection(vue):
                g.add((camera, SSI.monitors, p))
        nb += 1
    return nb
