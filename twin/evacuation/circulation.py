"""Graphe de circulation et chemin de chaque espace occupable vers la sortie la plus proche (Dijkstra).

Le graphe de circulation est construit à partir de geometry.json (M1.2) :
- un nœud par espace, plus un nœud EXTERIEUR ;
- deux arcs par liaison, car la distance d'évacuation n'est pas la même dans les deux sens (Pang) ;
- un arc espace -> EXTERIEUR pour chaque porte de sortie.
"""
import networkx as nx

EXTERIEUR = "EXTERIEUR"


#Graphe orienté de circulation, pondéré par les distances d'évacuation de geometry.json
def graphe_circulation(geo):
    graphe = nx.DiGraph()
    graphe.add_nodes_from(espace["globalId"] for espace in geo["espaces"])

    for liaison in geo["liaisons"]:
        graphe.add_edge(liaison["de"], liaison["vers"], poids=liaison["distance_de_vers_m"])
        graphe.add_edge(liaison["vers"], liaison["de"], poids=liaison["distance_vers_de_m"])

    for porte in geo["portes"]:
        if not porte["sortie"]:
            continue
        espace = porte["espaces"][0]
        # Si un espace a plusieurs sorties, on garde la plus proche
        if graphe.has_edge(espace, EXTERIEUR) and graphe[espace][EXTERIEUR]["poids"] <= porte["distance_sortie_m"]:
            continue
        graphe.add_edge(espace, EXTERIEUR, poids=porte["distance_sortie_m"], sortie=porte["globalId"])

    return graphe


#Chemin le plus court de chaque espace occupable vers l'extérieur.
#Renvoie {globalId de l'espace : {"espaces": [...], "sortie": globalId de la porte, "distance_m": ...}},
#avec None pour un espace occupable qui n'a aucun chemin vers une sortie.
def chemins_vers_sortie(geo):
    graphe = graphe_circulation(geo)

    # Un seul Dijkstra : on part de l'extérieur en remontant les arcs (graphe inversé)
    distances, chemins = nx.single_source_dijkstra(graphe.reverse(), EXTERIEUR, weight="poids")

    resultat = {}
    for espace in geo["espaces"]:
        gid = espace["globalId"]
        if not espace["occupable"]:
            continue
        if gid not in chemins:
            resultat[gid] = None
            continue

        # chemins[gid] va de l'extérieur à l'espace : on le remet dans le sens de la fuite
        espaces = list(reversed(chemins[gid]))[:-1]   # sans le nœud EXTERIEUR
        resultat[gid] = {
            "espaces": espaces,
            "sortie": graphe[espaces[-1]][EXTERIEUR]["sortie"],
            "distance_m": round(distances[gid], 3),
        }
    return resultat
