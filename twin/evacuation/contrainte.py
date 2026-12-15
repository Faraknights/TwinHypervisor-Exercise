"""M5.3 – Pénalité de 1 000 m de [Pang] contre contrainte dure (forme F8).

Pang (§ 4.3) rend un espace dangereux impraticable en portant à 1 000 m la distance d'évacuation
des espaces voisins vers lui : Dijkstra l'évite tant qu'un autre chemin coûte moins de 1 000 m,
mais renvoie toujours une route, même quand toutes passent par le feu.

Contrainte dure : les espaces Dangerous sont retirés du graphe (route_sure, stratégie 2 du M5.2), et
chaque route est soumise à la forme F8 du jury, qui refuse toute route traversant un espace Dangerous.
S'il n'y a plus de route sûre, on ne propose pas de route : on le dit (confinement, secours).

Ici, à chaque pas, les routes des deux méthodes passent par F8 : on voit celles de Pang qu'elle refuse,
et on vérifie qu'elle accepte toutes celles de la contrainte dure.
"""
import networkx as nx

from twin.graphe.dynamique import refusees_par_f8

from .circulation import EXTERIEUR, graphe_circulation
from .strategies import route_sure

PENALITE_M = 1000   # distance d'évacuation vers un espace dangereux chez Pang


#Route de Pang : Dijkstra où les arcs qui entrent dans un espace dangereux valent 1 000 m
def route_penalisee(graphe, depart, dangereux):
    penalise = graphe.copy()
    for _, vers, donnees in penalise.edges(data=True):
        if vers in dangereux:
            donnees["poids"] = PENALITE_M
    try:
        distance, chemin = nx.single_source_dijkstra(penalise, depart, EXTERIEUR, weight="poids")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return None
    espaces = chemin[:-1]
    return {"espaces": espaces, "sortie": graphe[espaces[-1]][EXTERIEUR]["sortie"], "distance_m": round(distance, 3)}


#Pour chaque pas du rejeu et chaque espace occupé : route de Pang, route sûre, et verdict de F8 sur chacune.
#etats : résultat de graphe.rejouer (M5.1)
def comparer_penalite(geo, etats):
    graphe = graphe_circulation(geo)
    cas = []
    for etat in etats:
        dangereux = set(etat["dangereux"])
        occupes = [espace for espace, n in sorted(etat["personnes"].items()) if n]
        if not occupes:
            continue
        routes = {(methode, espace): calcul(graphe, espace, dangereux)
                  for espace in occupes for methode, calcul in [("pang", route_penalisee), ("contrainte", route_sure)]}
        candidates = {cle: (r["espaces"], r["sortie"]) for cle, r in routes.items() if r}
        refusees = refusees_par_f8(candidates, dangereux, etat["horodatage"])
        for espace in occupes:
            cas.append({
                "t_s": etat["t_s"],
                "espace_globalId": espace,
                "personnes": etat["personnes"][espace],
                "pang": routes["pang", espace],
                "pang_refusee_par_f8": ("pang", espace) in refusees,
                "contrainte": routes["contrainte", espace],
                "contrainte_refusee_par_f8": ("contrainte", espace) in refusees,
            })
    return cas


#Ce que change la contrainte dure, en nombre de cas (pas x espace occupé) :
#  identiques            : même route (aucun danger sur le chemin)
#  pang_dans_le_feu      : Pang propose une route refusée par F8
#     dont avec_route_sure : alors qu'une route sûre existait (détour réel de plus de 1 000 m)
#     dont sans_route_sure : faute de route sûre ; la contrainte dure dit « aucune route sûre »
#  distances_pang_sans_route_sure : distances annoncées par Pang dans ce dernier cas (pénalités comprises)
#  contrainte_refusee    : routes de la contrainte dure refusées par F8 (doit rester à 0)
def bilan_penalite(cas):
    b = {"cas": len(cas), "identiques": 0, "pang_dans_le_feu": 0, "avec_route_sure": 0, "sans_route_sure": 0,
         "distances_pang_sans_route_sure": [], "contrainte_refusee": 0}
    for c in cas:
        pang, sure = c["pang"], c["contrainte"]
        if pang and sure and pang["espaces"] == sure["espaces"]:
            b["identiques"] += 1
        if c["pang_refusee_par_f8"]:
            b["pang_dans_le_feu"] += 1
            if sure:
                b["avec_route_sure"] += 1
        if c["contrainte_refusee_par_f8"]:
            b["contrainte_refusee"] += 1
        if sure is None:
            b["sans_route_sure"] += 1
            if pang:
                b["distances_pang_sans_route_sure"].append(pang["distance_m"])
    return b
