"""Outil pareto : lecture du front de Pareto de la reproduction IWCMC 2024 (M3, pareto.json)."""
from .commun import ErreurOutil


def pareto(ctx, commande):
    if ctx.pareto is None:
        raise ErreurOutil("pas de pareto.json : le M3 n'a pas été lancé")
    nom = f"{'avec' if commande.get('jumeau') else 'sans'} jumeau, mu={commande.get('mu')}"
    solutions = [s for s in ctx.pareto["front"] if s["scenario"] == nom]
    if not solutions:
        connus = sorted({s["scenario"] for s in ctx.pareto["front"]})
        raise ErreurOutil(f"scénario inconnu : {nom} ; scénarios du front : {connus}")

    demande = commande.get("demande")
    if demande == "noeuds_min":
        seuil = commande.get("couverture_min")
        if not isinstance(seuil, (int, float)):
            raise ErreurOutil("couverture_min doit être un nombre entre 0 et 1")
        seuil = seuil / 100 if seuil > 1 else seuil   # 90 au lieu de 0.9
        return min((s["n_equipements"] for s in solutions if s["couverture"] >= seuil), default=None), []
    if demande == "couverture":
        noeuds = [s["couverture"] for s in solutions if s["n_equipements"] == commande.get("noeuds")]
        return (max(noeuds) if noeuds else None), []
    raise ErreurOutil(f"demande inconnue : {demande} ; possibles : noeuds_min, couverture")
