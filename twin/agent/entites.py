"""Liaison d'entités : les identifiants d'espaces et de niveaux cités dans la question sont reconnus par le code.

Le dictionnaire est construit à partir des données du bâtiment, jamais écrit à la main. Il ne contient que
des identifiants : le nom IFC des espaces (Name, « A101 ») et le nom des niveaux. Les noms longs (LongName,
« Bedroom 2 ») n'y sont pas : ils décrivent un type de pièce, que plusieurs espaces partagent.
Chaque identifiant reconnu devient une variable SPARQL déjà liée (?espace_A101) : le modèle l'emploie dans sa
requête au lieu de filtrer sur un libellé ou de recopier un GlobalId, et le code ajoute
VALUES ?espace_A101 { <IRI> } avant d'exécuter la requête.
"""
import re

from twin.graphe.vocabulaire import iri


def dictionnaire(geo):
    """[(texte, sorte, {GlobalId})] ; un nom IFC porté par deux espaces (anomalie) en désigne deux."""
    entrees = {}
    for e in geo["espaces"]:
        if e.get("nom"):
            entrees.setdefault((e["nom"], "espace"), set()).add(e["globalId"])
    for n in geo["niveaux"]:
        entrees.setdefault((n["nom"], "niveau"), set()).add(n["globalId"])
    return [(texte, sorte, gids) for (texte, sorte), gids in entrees.items() if len(texte) >= 2]


def reconnaitre(dico, question):
    """Identifiants cités dans la question, des plus longs aux plus courts, sans chevauchement."""
    trouvees, pris = [], []
    for texte, sorte, gids in sorted(dico, key=lambda d: -len(d[0])):
        for m in re.finditer(rf"(?<!\w){re.escape(texte)}(?!\w)", question, re.IGNORECASE):
            if any(m.start() < fin and debut < m.end() for debut, fin in pris):
                continue
            pris.append((m.start(), m.end()))
            variable = f"?{sorte}_{re.sub(r'\W', '_', texte)}"
            trouvees.append({"texte": texte, "sorte": sorte, "gids": gids, "variable": variable})
            break
    return trouvees


def consigne(entites, noms):
    """Texte pour le modèle : la variable à employer pour chaque élément reconnu."""
    if not entites:
        return ""
    lignes = []
    for e in entites:
        designes = ", ".join(sorted(noms.get(g, g) for g in e["gids"]))
        quoi = f"le niveau {designes}" if e["sorte"] == "niveau" else (
            f"l'espace {designes}" if len(e["gids"]) == 1 else f"{len(e['gids'])} espaces : {designes}")
        lignes.append(f"- « {e['texte']} » : {e['variable']} = {quoi}")
    return ("Éléments de la question reconnus dans le graphe. Ces variables sont déjà liées : emploie-les "
            "telles quelles dans la requête, sans filtre sur leur nom :\n" + "\n".join(lignes))


def lier(requete, entites):
    """Ajoute VALUES pour chaque variable d'entité employée, au début du WHERE (avant tout regroupement)."""
    valeurs = ""
    for e in entites:
        if re.search(rf"{re.escape(e['variable'])}(?!\w)", requete):
            objets = " ".join(f"<{iri(e['sorte'].capitalize(), g)}>" for g in sorted(e["gids"]))
            valeurs += f"VALUES {e['variable']} {{ {objets} }} "
    if not valeurs:
        return requete
    m = re.search(r"\bWHERE\s*\{", requete, re.IGNORECASE) or re.search(r"\{", requete)
    if not m:
        return requete
    return requete[:m.end()] + " " + valeurs + requete[m.end():]
