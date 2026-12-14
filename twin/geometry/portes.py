"""Portes : espaces reliés par chaque porte (chaîne de Pang, Fig. 3b) et sorties."""
import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.shape
from shapely.geometry import Point

from twin.geometry.anomalies import anomalie
from twin.geometry.distances import distance_evacuation
from twin.geometry.ifc import IFCType, settings
from twin.geometry.parametres import DIST_PORTE


def lire_portes(m, formes, gids, noms):
    """Lit les portes de la maquette. Retourne la liste écrite dans geometry.json, le centre de chaque
    porte (point de passage pour les distances) et les anomalies trouvées."""
    portes, centres, anomalies = [], {}, []

    for porte in m.by_type(IFCType.DOOR):
        espaces_mur = espaces_du_mur(porte, gids)
        centre = centre_porte(porte)
        espaces_porte = espaces_de_part_et_d_autre(porte, espaces_mur, centre, formes, noms, anomalies)
        verifier_porte(porte, espaces_porte, espaces_mur, gids, noms, anomalies)

        centres[porte.GlobalId] = centre
        sortie = len(espaces_porte) == 1   # un seul espace d'un côté : l'autre côté est l'extérieur

        portes.append({
            "globalId": porte.GlobalId,
            "largeur_m": round(porte.OverallWidth, 3) if porte.OverallWidth else None,
            "espaces": espaces_porte,
            "sortie": sortie,
            "centre_xy": [round(centre.x, 3), round(centre.y, 3)],
            # Pour une sortie : distance du point le plus défavorable de l'espace jusqu'à la porte
            "distance_sortie_m": distance_evacuation(formes[espaces_porte[0]]["contour"], centre) if sortie else None,
        })

    return portes, centres, anomalies


#Chaîne de Pang : porte -> ouverture -> mur -> espaces bordés par ce mur
def espaces_du_mur(porte, gids):
    espaces = set()
    for remplissage in porte.FillsVoids:
        for percement in remplissage.RelatingOpeningElement.VoidsElements:
            for limite in percement.RelatingBuildingElement.ProvidesBoundaries:
                espaces.add(gids[limite.RelatingSpace.id()])
    return espaces


#Centre de la porte : milieu de sa boîte englobante, vue de dessus
def centre_porte(porte):
    sommets = ifcopenshell.util.shape.get_vertices(ifcopenshell.geom.create_shape(settings, porte).geometry)
    return Point((sommets[:, :2].min(axis=0) + sommets[:, :2].max(axis=0)) / 2)


#Un mur peut border une multitude d'espaces : on ne garde que ceux qui sont à côté de la porte
def espaces_de_part_et_d_autre(porte, espaces_mur, centre, formes, noms, anomalies):
    proches = sorted(gid for gid in espaces_mur if formes[gid]["contour"].distance(centre) < DIST_PORTE)
    if len(proches) <= 2:
        return proches

    # ANOMALIE, une porte a deux côtés : plus de deux espaces à proximité (espaces qui se chevauchent,
    # ou porte au coin de plusieurs pièces). On garde les deux plus proches de son centre (F2).
    deux = sorted(proches, key=lambda gid: formes[gid]["contour"].distance(centre))[:2]
    anomalies.append(anomalie(
        porte.GlobalId,
        f"La porte {porte.Name} touche {len(proches)} espaces {[noms[g] for g in proches]} au lieu de deux au plus.",
        f"On garde les deux espaces les plus proches du centre de la porte : {[noms[g] for g in deux]}."))
    return sorted(deux)


#Anomalies d'une porte : sans niveau, sans espace, ou en désaccord avec ses limites d'espace
def verifier_porte(porte, espaces_porte, espaces_mur, gids, noms, anomalies):
    espaces_limites = sorted({gids[lim.RelatingSpace.id()] for lim in porte.ProvidesBoundaries})

    # Porte rattachée à aucun niveau (pas de IfcRelContainedInSpatialStructure)
    if not porte.ContainedInStructure and not ifcopenshell.util.element.get_aggregate(porte):
        murs = [p.RelatingBuildingElement for r in porte.FillsVoids for p in r.RelatingOpeningElement.VoidsElements]
        niveau_mur = next((ifcopenshell.util.element.get_container(mur) for mur in murs
                           if ifcopenshell.util.element.get_container(mur)), None)
        anomalies.append(anomalie(
            porte.GlobalId,
            f"La porte {porte.Name} n'est rattachée à aucun niveau "
            f"(aucune relation IfcRelContainedInSpatialStructure).",
            f"Niveau déduit du mur qu'elle perce : {niveau_mur.Name if niveau_mur else 'inconnu'} ; "
            f"ses espaces sont donnés par la chaîne mur -> ouverture -> porte."))

    # La porte ne touche aucun espace : ni la chaîne ni les limites ne la relient à quoi que ce soit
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
        anomalies.append(anomalie(
            porte.GlobalId,
            f"La porte {porte.Name} ne relie aucun espace : {cause}.",
            "Porte conservée dans geometry.json, mais ignorée pour les liaisons et le graphe."))

    # Les espaces trouvés diffèrent de ceux de la chaîne mur -> ouverture -> porte : on garde la chaîne
    elif espaces_limites != espaces_porte:
        anomalies.append(anomalie(
            porte.GlobalId,
            f"Les limites de la porte {porte.Name} donnent les espaces {[noms[g] for g in espaces_limites]}, "
            f"mais la chaîne mur -> ouverture -> porte et la position de la porte donnent "
            f"{[noms[g] for g in espaces_porte]}.",
            "On garde le résultat de la chaîne mur -> ouverture -> porte."))
