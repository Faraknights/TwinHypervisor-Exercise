"""M2.2 – Graphe de connaissances (kg.ttl) généré depuis l'IFC.

Le graphe est construit en plusieurs étapes, chacune dans son module :
  1. structure du bâtiment, depuis geometry.json (ce fichier) : niveaux, espaces, portes, liaisons, distances
  2. éléments relus dans l'IFC (elements_ifc.py)              : escaliers, équipements SSI, largeur des
                                                                portes, surface GSA des espaces
  3. observations du scénario (observations.py)               : capteurs IoT, observations SOSA, état initial
  4. paramètres personnels (ce fichier)                       : nœud ssi:Parameters (F4, F5)
Le déploiement SSI du M4 (F3 à F6) est ajouté ensuite au même graphe, par deploiement.py (M4.4),
puis dynamique.py rejoue les observations et met à jour l'état des espaces (M5.1).
La validation SHACL (M2.4) est dans validation.py ; le point d'entrée est __init__.py.
"""

from rdflib import RDF, RDFS, Literal

from . import elements_ifc, observations
from .vocabulaire import BOT, EX, SOSA, SSI, decimal, iri, nouveau_graphe


# ---------- 1. Structure du bâtiment (depuis geometry.json) ----------

def ajouter_niveaux(g, geo):
    batiment = EX.Batiment
    g.add((batiment, RDF.type, BOT.Building))
    g.add((batiment, RDF.type, SOSA.Platform))   # il accueille les capteurs (cible des déploiements SSN)
    for niveau in geo["niveaux"]:
        n = iri("Niveau", niveau["globalId"])
        g.add((batiment, BOT.hasStorey, n))
        g.add((n, RDF.type, BOT.Storey))
        g.add((n, SSI.ifcGlobalId, Literal(niveau["globalId"])))
        g.add((n, RDFS.label, Literal(niveau["nom"])))


def ajouter_espaces(g, geo):
    for espace in geo["espaces"]:
        e = iri("Espace", espace["globalId"])
        g.add((e, RDF.type, BOT.Space))
        g.add((e, SSI.ifcGlobalId, Literal(espace["globalId"])))
        g.add((e, RDFS.label, Literal(f"{espace['nom']} – {espace.get('type') or ''}".strip(" –"))))
        # Les deux attributs IFC aussi séparément : Name identifie l'espace, LongName décrit le type de pièce
        if espace["nom"]:
            g.add((e, SSI.ifcName, Literal(espace["nom"])))
        if espace.get("type"):
            g.add((e, SSI.ifcLongName, Literal(espace["type"])))
        g.add((e, SSI.area, decimal(espace["surface_m2"])))
        g.add((e, SSI.occupiable, Literal(espace["occupable"])))
        if espace["niveau_globalId"]:   # F1 : exactement un niveau
            g.add((iri("Niveau", espace["niveau_globalId"]), BOT.hasSpace, e))


def ajouter_portes(g, geo):
    for porte in geo["portes"]:
        if not porte["espaces"]:   # porte qui ne touche aucun espace : signalée dans les anomalies
            continue
        p = iri("Porte", porte["globalId"])
        g.add((p, RDF.type, SSI.Exit if porte["sortie"] else SSI.Door))
        g.add((p, SSI.ifcGlobalId, Literal(porte["globalId"])))
        for espace_gid in porte["espaces"]:
            g.add((p, SSI.connects, iri("Espace", espace_gid)))


def ajouter_liaisons(g, geo):
    """Liaisons entre espaces, et une distance d'évacuation par sens (comme Pang)."""
    for liaison in geo["liaisons"]:
        de, vers = liaison["de"], liaison["vers"]
        g.add((iri("Espace", de), SSI.isConnectedTo, iri("Espace", vers)))
        g.add((iri("Espace", vers), SSI.isConnectedTo, iri("Espace", de)))
        for depart, arrivee, distance in [(de, vers, liaison["distance_de_vers_m"]),
                                          (vers, de, liaison["distance_vers_de_m"])]:
            d = EX[f"Distance_{depart}_{arrivee}"]
            g.add((d, RDF.type, SSI.EvacuationDistance))
            g.add((d, SSI["from"], iri("Espace", depart)))   # "from" est un mot réservé de Python
            g.add((d, SSI.to, iri("Espace", arrivee)))
            g.add((d, SSI.hasDistance, decimal(distance)))
            g.add((d, SSI.connectionType, Literal(liaison["type"])))


# ---------- 5. Paramètres (exactement un nœud ssi:Parameters, utilisé par F4 et F5) ----------

def ajouter_parametres(g, parametres):
    g.add((EX.Parametres, RDF.type, SSI.Parameters))
    g.add((EX.Parametres, SSI.maxCallPointDistance, decimal(parametres["declencheur_distance_max_m"])))
    g.add((EX.Parametres, SSI.minCameraCoverage, decimal(parametres["couverture_video_min"])))


# ---------- Assemblage ----------

def construire_graphe(geo, m, chemin_observations, parametres):
    """geo : résultat de geometry.py ; m : la maquette IFC ; parametres : parametres.json lu.
    Retourne le graphe et un bilan chiffré."""
    g = nouveau_graphe()
    bilan = {}

    ajouter_niveaux(g, geo)
    ajouter_espaces(g, geo)
    ajouter_portes(g, geo)
    ajouter_liaisons(g, geo)

    bilan["escaliers"] = elements_ifc.ajouter_escaliers(g, m, geo)
    bilan["equipements_ifc"], bilan["equipements_non_places"] = elements_ifc.ajouter_equipements_ifc(g, m, geo)
    bilan["portes_avec_largeur"], bilan["espaces_avec_surface_gsa"] = elements_ifc.ajouter_dimensions(g, m, geo)

    lignes = observations.lire(chemin_observations)
    bilan["observations"], bilan["espaces_inconnus"] = observations.ajouter_observations(g, geo, lignes)
    observations.ajouter_etat_initial(g, geo, lignes)

    ajouter_parametres(g, parametres)
    return g, bilan


def ecrire(g, chemin_sortie="kg.ttl"):
    g.serialize(chemin_sortie, format="turtle", encoding="utf-8")
