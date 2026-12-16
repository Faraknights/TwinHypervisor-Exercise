"""Outil scenario : état du rejeu des observations (M5.1) à un instant donné."""
from twin.graphe.dynamique import OBSERVATIONS
from .commun import ErreurOutil


def etat_a(ctx, t_s):
    """État du rejeu à l'instant t_s : le dernier pas qui ne le dépasse pas."""
    if not isinstance(t_s, (int, float)):
        raise ErreurOutil("t_s doit être un nombre de secondes")
    avant = [e for e in ctx.etats if e["t_s"] <= t_s]
    if not avant:
        raise ErreurOutil(f"le scénario commence à {ctx.etats[0]['t_s']} s" if ctx.etats else "aucune observation")
    return avant[-1]


def premiere_alarme(ctx):
    return next((e["t_s"] for e in ctx.etats if e["alarme"]), None)


def scenario(ctx, commande):
    demande, t_s = commande.get("demande"), commande.get("t_s")
    if demande == "premiere_alarme":
        return premiere_alarme(ctx), [OBSERVATIONS]
    etat = etat_a(ctx, t_s)
    reponses = {
        "alarme": lambda: sorted(etat["alarme"]),
        "dangereux": lambda: sorted(etat["dangereux"]),
        "occupes": lambda: sorted(gid for gid, n in etat["personnes"].items() if n > 0),
        "personnes": lambda: sum(etat["personnes"].values()),
    }
    if demande not in reponses:
        raise ErreurOutil(f"demande inconnue : {demande} ; possibles : premiere_alarme, {', '.join(reponses)}")
    return reponses[demande](), [OBSERVATIONS]
