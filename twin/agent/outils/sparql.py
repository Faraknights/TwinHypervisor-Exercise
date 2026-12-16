"""Outil sparql : exécute la requête écrite par le modèle sur le graphe de connaissances.

Avant l'exécution, deux erreurs de syntaxe fréquentes sont réparées (GROUP BY dans le WHERE, agrégat dans
un FILTER) et la variable du SELECT doit être liée. Après un résultat vide, diagnostic() dit au modèle
quel triplet ou quel FILTER vide le résultat.
"""
import re
from decimal import Decimal

from rdflib import URIRef, Variable
from rdflib.plugins.sparql import prepareQuery
from rdflib.plugins.sparql.parserutils import CompValue

from twin.graphe.vocabulaire import SSI
from .commun import LIGNES_MAX, PREFIXES, ErreurOutil


def valeur(ctx, terme):
    """Valeur d'une cellule du résultat : GlobalId pour un objet du graphe, nombre ou texte sinon."""
    if isinstance(terme, URIRef):
        gid = ctx.g.value(terme, SSI.ifcGlobalId)
        return str(gid) if gid is not None else str(terme)
    python = terme.toPython()
    if isinstance(python, (int, float, Decimal)) and not isinstance(python, bool):
        return round(float(python), 3)
    return str(python)


def replacer_regroupement(requete):
    """Erreur de syntaxe fréquente : GROUP BY / HAVING / ORDER BY écrit avant l'accolade qui ferme le WHERE.
    S'il est au premier niveau d'accolades (pas dans une sous-requête), on ferme le WHERE juste avant."""
    for m in re.finditer(r"\b(GROUP\s+BY|HAVING|ORDER\s+BY)\b", requete, re.IGNORECASE):
        niveau = requete[:m.start()].count("{") - requete[:m.start()].count("}")
        if niveau == 1 and requete.rstrip().endswith("}"):
            avant = requete[:m.start()].rstrip().rstrip(".").rstrip()
            return f"{avant} }} {requete.rstrip()[m.start():-1].rstrip()}"
        if niveau <= 1:
            break
    return requete


def filtre_agregat_en_having(requete):
    """Erreur fréquente : un agrégat dans un FILTER du WHERE (FILTER(COUNT(?p) = 1)), ce que SPARQL interdit.
    Il n'a qu'un sens : une condition sur chaque groupe de résultats. Le FILTER devient
    GROUP BY <variables du SELECT> HAVING (...). Seulement si la requête n'a pas de GROUP BY et que le SELECT
    ne contient que des variables."""
    m = re.search(r"\bSELECT\s+(?:DISTINCT\s+)?((?:\?\w+\s*)+)WHERE\b", requete, re.IGNORECASE)
    if not m or re.search(r"\bGROUP\s+BY\b", requete, re.IGNORECASE):
        return requete
    for debut, fin in filtres(requete):
        if requete[:debut].count("{") - requete[:debut].count("}") != 1:
            continue
        condition = requete[requete.index("(", debut) + 1:fin - 1]
        if re.search(r"\b(COUNT|SUM|MIN|MAX|AVG)\s*\(", condition, re.IGNORECASE) and requete.rstrip().endswith("}"):
            sans_filtre = (requete[:debut].rstrip().rstrip(".") + " " + requete[fin:].lstrip().lstrip(".")).rstrip()
            return f"{sans_filtre} GROUP BY {' '.join(m.group(1).split())} HAVING ({condition.strip()})"
    return requete


def executer(ctx, requete):
    try:
        lignes = list(ctx.g.query(PREFIXES + requete))
    except Exception as e:
        raise ErreurOutil(f"requête SPARQL invalide : {str(e)[:300]}")
    if len(lignes) > LIGNES_MAX:
        raise ErreurOutil(f"{len(lignes)} lignes : la requête est trop large")
    return [[valeur(ctx, t) if t is not None else None for t in ligne] for ligne in lignes]


def verifier_selection(requete):
    """La première variable du SELECT (la réponse) doit apparaître dans le WHERE : sinon elle n'est jamais liée
    et la requête renvoie des lignes vides, qu'on prendrait à tort pour « aucun élément »."""
    m = re.search(r"\bSELECT\b(.*?)\bWHERE\b(.*)", requete, re.IGNORECASE | re.DOTALL)
    variable = re.search(r"\?\w+", m.group(1)) if m else None
    if variable and not re.search(rf"{re.escape(variable.group())}(?!\w)", m.group(2)):
        raise ErreurOutil(f"la variable {variable.group()} du SELECT n'apparaît dans aucun triplet du WHERE, "
                          f"elle n'est jamais liée : ajoute le triplet qui la lie "
                          f"(par exemple ?e ssi:ifcGlobalId {variable.group()})")


def diagnostic(ctx, requete):
    """Pourquoi une requête ne renvoie rien : les triplets sont ajoutés un à un (sans les FILTER) ; le premier
    qui vide le résultat est signalé, et essayé à l'envers. Si tous passent, ce sont les FILTER.
    Renvoie un texte pour le modèle, vide si on ne trouve rien à signaler."""
    try:
        algebre = prepareQuery(PREFIXES + requete).algebra
    except Exception:
        return ""
    triplets = []

    def parcourir(noeud):
        if isinstance(noeud, CompValue):
            if noeud.name == "BGP":
                triplets.extend(noeud.triples)
            for v in noeud.values():
                parcourir(v)
        elif isinstance(noeud, (list, tuple)):
            for v in noeud:
                parcourir(v)

    parcourir(algebre)
    ecrire = lambda t: f"?{t}" if isinstance(t, Variable) else t.n3(ctx.g.namespace_manager)
    existe = lambda motif: bool(ctx.g.query(PREFIXES + f"ASK {{ {motif} }}").askAnswer)
    cumul = []
    for s, p, o in triplets:
        motif, inverse = f"{ecrire(s)} {ecrire(p)} {ecrire(o)}", f"{ecrire(o)} {ecrire(p)} {ecrire(s)}"
        if existe(" . ".join(cumul + [motif])):
            cumul.append(motif)
            continue
        if existe(" . ".join(cumul + [inverse])):
            return (f"Diagnostic : le triplet « {motif} » est à l'envers, rien dans le graphe ne lui correspond ; "
                    f"écris « {inverse} ».")
        avec = f", avec les triplets qui le précèdent ({' . '.join(cumul)})" if cumul else ""
        return f"Diagnostic : le triplet « {motif} » ne correspond à rien dans le graphe{avec}."
    if not cumul:
        return ""
    # Les triplets ont des résultats ensemble : un FILTER élimine tout. On cherche lequel en l'enlevant.
    for debut, fin in filtres(requete):
        sans = requete[:debut] + requete[fin:].lstrip().lstrip(".")
        try:
            if list(ctx.g.query(PREFIXES + sans)):
                return (f"Diagnostic : c'est le filtre « {requete[debut:fin]} » qui élimine tout : aucun élément du "
                        f"graphe ne le vérifie. Retire-le si la question ne le demande pas, sinon corrige sa valeur.")
        except Exception:
            continue
    return ("Diagnostic : les triplets ont des résultats ensemble : ce sont les FILTER qui éliminent tout ; "
            "vérifie chaque valeur filtrée et retire les filtres que la question ne demande pas.")


def filtres(requete):
    """Positions (début, fin) de chaque FILTER(...) de la requête, parenthèses équilibrées."""
    positions = []
    for f in re.finditer(r"\bFILTER\s*\(", requete, re.IGNORECASE):
        profondeur, fin = 1, f.end()
        while fin < len(requete) and profondeur:
            profondeur += {"(": 1, ")": -1}.get(requete[fin], 0)
            fin += 1
        positions.append((f.start(), fin))
    return positions


def sparql(ctx, commande):
    """Première colonne du résultat : un nombre s'il n'y a qu'une valeur numérique, une liste sinon."""
    requete = filtre_agregat_en_having(replacer_regroupement(commande.get("requete") or ""))
    verifier_selection(requete)
    lignes = executer(ctx, requete)
    if len(lignes) == 1 and len(lignes[0]) >= 1 and isinstance(lignes[0][0], float):
        return lignes[0][0], [requete]
    return [l[0] for l in lignes if l and l[0] is not None], [requete]
