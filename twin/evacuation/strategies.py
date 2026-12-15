"""M5.2 – Stratégies d'évacuation pendant l'incendie, recalculées à chaque pas du rejeu (M5.1).

  stratégie 1 : sortie la plus proche sur le plan, sans tenir compte du feu (le plan affiché au mur) ;
  stratégie 2 : Dijkstra sur le graphe dynamique de [Pang] : les espaces Dangerous ne sont pas traversés.

Pour rendre un espace dangereux impraticable, on le retire du graphe (contrainte dure, celle de F8) au lieu
de porter sa distance à 1 000 m comme Pang : s'il n'existe plus de route sûre, la stratégie 2 renvoie None
au lieu d'une route à travers le feu (comparaison détaillée en M5.3).

Les lignes produites suivent le schéma de evacuation_dynamique.jsonl : une par pas de temps,
par espace occupé (personnes > 0 d'après les caméras) et par stratégie. ecrire() les écrit (M5.4).
"""
import json

import networkx as nx

from .circulation import EXTERIEUR, graphe_circulation


#Plus court chemin de depart vers une sortie sans traverser d'espace dangereux, ou None s'il n'y en a pas.
#Un espace de départ lui-même dangereux n'a pas de route sûre (F8 interdit ssi:routeFor vers un tel espace).
def route_sure(graphe, depart, dangereux):
    if depart in dangereux or depart not in graphe:
        return None
    praticable = graphe.subgraph(n for n in graphe if n not in dangereux)
    try:
        distance, chemin = nx.single_source_dijkstra(praticable, depart, EXTERIEUR, weight="poids")
    except nx.NetworkXNoPath:
        return None
    espaces = chemin[:-1]   # sans le nœud EXTERIEUR
    return {"espaces": espaces, "sortie": graphe[espaces[-1]][EXTERIEUR]["sortie"], "distance_m": round(distance, 3)}


#Consigne donnée aux occupants, en clair
def action(route, alarme, personnes, noms):
    if not alarme:
        return "Pas d'alarme : aucune évacuation en cours"
    if route is None:
        return f"Aucune route sûre : rester confiné porte fermée, signaler {personnes} personne(s) aux secours"
    return "Évacuer : " + " → ".join(noms.get(e, e) for e in route["espaces"]) + f" → sortie ({route['distance_m']} m)"


#Une ligne par pas du rejeu, par espace occupé et par stratégie (champs de evacuation_dynamique.jsonl).
#etats : résultat de graphe.rejouer (M5.1).
def comparer(geo, etats):
    graphe = graphe_circulation(geo)
    noms = {e["globalId"]: e.get("nom") or e["globalId"] for e in geo["espaces"]}
    statiques = {}   # stratégie 1 : ne dépend pas du temps, calculée une fois par espace
    lignes = []
    for etat in etats:
        dangereux = set(etat["dangereux"])
        for espace, personnes in sorted(etat["personnes"].items()):
            if personnes == 0:
                continue
            if espace not in statiques:
                statiques[espace] = route_sure(graphe, espace, set())
            for strategie, route in [(1, statiques[espace]), (2, route_sure(graphe, espace, dangereux))]:
                lignes.append({
                    "t_s": etat["t_s"],
                    "espace_globalId": espace,
                    "strategie": strategie,
                    "route": route["espaces"] if route else None,
                    "sortie_globalId": route["sortie"] if route else None,
                    "distance_m": route["distance_m"] if route else None,
                    "personnes": personnes,
                    "espaces_dangereux": sorted(dangereux),
                    "action_recommandee": action(route, etat["alarme"], personnes, noms),
                })
    return lignes


#Ce qui distingue les deux stratégies, pas par pas : listes de {"t_s", "espace_globalId", "personnes", ...}
#  dans_le_feu     : la stratégie 1 fait traverser (ou partir d') un espace dangereux
#  sans_route_sure : la stratégie 2 ne trouve aucune route
#  detours         : la stratégie 2 prend une autre route, plus longue de "detour_m"
def bilan(lignes):
    par_pas = {}
    for l in lignes:
        par_pas.setdefault((l["t_s"], l["espace_globalId"]), {})[l["strategie"]] = l
    resultat = {"dans_le_feu": [], "sans_route_sure": [], "detours": []}
    for (t, espace), s in sorted(par_pas.items()):
        cas = {"t_s": t, "espace_globalId": espace, "personnes": s[1]["personnes"]}
        dangereux = set(s[1]["espaces_dangereux"])
        if s[1]["route"] and dangereux & set(s[1]["route"]):
            resultat["dans_le_feu"].append(cas)
        if s[2]["route"] is None:
            resultat["sans_route_sure"].append(cas)
        elif s[1]["route"] != s[2]["route"]:
            resultat["detours"].append({**cas, "detour_m": round(s[2]["distance_m"] - s[1]["distance_m"], 3)})
    return resultat


#M5.4 : une ligne JSON par élément de lignes (résultat de comparer), dans l'ordre du temps
def ecrire(lignes, chemin="evacuation_dynamique.jsonl"):
    with open(chemin, "w", encoding="utf-8") as f:
        for ligne in lignes:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
