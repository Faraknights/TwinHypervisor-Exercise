"""Outil evacuation : trajet d'un espace vers une sortie (Dijkstra de la stratégie 2, M5.2),
dans le bâtiment sans incendie ou à un instant du scénario."""
from twin import evacuation
from twin.graphe.dynamique import OBSERVATIONS
from twin.graphe.vocabulaire import SSI, iri
from .commun import ErreurOutil
from .scenario import etat_a, premiere_alarme
from .sparql import sparql


def portes_franchies(ctx, route):
    """Portes du trajet dans l'ordre, porte de sortie incluse (une ouverture ou un escalier n'en a pas)."""
    portes = []
    for a, b in zip(route["espaces"], route["espaces"][1:]):
        liaison = next(l for l in ctx.geo["liaisons"] if {l["de"], l["vers"]} == {a, b})
        if liaison["type"] != "porte":
            continue
        candidates = [p for p in ctx.geo["portes"] if set(p["espaces"]) == {a, b}]
        # Deux espaces peuvent avoir plusieurs portes communes : celle de la liaison est la plus proche de son point
        x, y = liaison["point_xy"]
        porte = min(candidates, key=lambda p: (p["centre_xy"][0] - x) ** 2 + (p["centre_xy"][1] - y) ** 2)
        portes.append(porte["globalId"])
    return portes + [route["sortie"]]


def evacuation_(ctx, commande):
    requete = commande.get("requete_espace") or ""
    departs = [gid for gid in sparql(ctx, {"requete": requete})[0] if isinstance(gid, str)]
    if len(departs) != 1:
        noms = [ctx.noms.get(g, g) for g in departs]
        raise ErreurOutil(f"requete_espace doit trouver exactement un espace ; elle en trouve {len(departs)} : {noms}")
    depart, instant, demande = departs[0], commande.get("instant"), commande.get("demande")

    if demande == "instant_sans_route":
        sans = (e["t_s"] for e in ctx.etats
                if evacuation.route_sure(ctx.circulation, depart, set(e["dangereux"])) is None)
        return next(sans, None), [requete, OBSERVATIONS]

    if instant == "alarme":
        instant = premiere_alarme(ctx)
    dangereux = set() if instant is None else set(etat_a(ctx, instant)["dangereux"])
    route = evacuation.route_sure(ctx.circulation, depart, dangereux)
    requetes = [requete] + ([] if instant is None else [OBSERVATIONS])
    if route is None:   # aucune route sûre : ensemble vide, pas de valeur
        return ([] if demande in ("espaces", "espaces_traverses", "portes", "sortie") else None), requetes

    reponses = {
        "espaces": lambda: route["espaces"],
        "espaces_traverses": lambda: route["espaces"][1:],
        "portes": lambda: portes_franchies(ctx, route),
        "largeur_min_porte": lambda: min(float(ctx.g.value(iri("Porte", p), SSI.width))
                                         for p in portes_franchies(ctx, route)),
        "distance": lambda: route["distance_m"],
        "sortie": lambda: [route["sortie"]],
    }
    if demande not in reponses:
        raise ErreurOutil(f"demande inconnue : {demande} ; possibles : instant_sans_route, {', '.join(reponses)}")
    return reponses[demande](), requetes
