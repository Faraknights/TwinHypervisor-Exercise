"""Outil shacl : validation du graphe de connaissances contre les formes SHACL publiques (M2.4).

Le graphe validé est kg.ttl, dans l'état du dernier instant du scénario. La validation (quelques secondes)
est faite une fois, au premier appel, puis gardée dans le contexte.
"""
from twin.graphe import validation
from twin.graphe.vocabulaire import SSI
from .commun import ErreurOutil


def violations(ctx):
    """[(forme, nœud en défaut, message)] ; forme vaut « F3 » pour le message « F3 : … »."""
    if getattr(ctx, "violations", None) is None:
        _, liste = validation.resultats(ctx.g)
        ctx.violations = [(message.split(" :")[0], noeud, message) for noeud, message in liste]
    return ctx.violations


def shacl(ctx, commande):
    demande, forme = commande.get("demande"), (commande.get("forme") or "").strip().upper()
    choisies = [v for v in violations(ctx) if not forme or v[0] == forme]
    reponses = {
        "formes_violees": lambda: sorted({f for f, _, _ in choisies}),
        # Un nœud du bâtiment est rendu par son GlobalId, un nœud créé par la chaîne (route, chemin) par son IRI
        "noeuds": lambda: sorted({str(ctx.g.value(n, SSI.ifcGlobalId) or n) for _, n, _ in choisies}),
        "nombre": lambda: len(choisies),
    }
    if demande not in reponses:
        raise ErreurOutil(f"demande inconnue : {demande} ; possibles : {', '.join(reponses)}")
    return reponses[demande](), []
