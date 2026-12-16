"""Réponse à une question : routeur -> prompt de l'outil -> outil -> (rédaction).

  1. le routeur (prompts/routeur.md) dit si le message est une question, une demande ou autre chose,
     et quel outil y répond ;
  2. le prompt de l'outil (prompts/<outil>.md) traduit la question en commande JSON ;
  3. notre code exécute l'outil : la réponse vient de l'outil, jamais du modèle. Si la commande est
     inutilisable, l'erreur est renvoyée au modèle, qui la corrige (ESSAIS_MAX fois au plus) ;
  4. le prompt de rédaction (prompts/reponse.md) formule une réponse en français, pour l'utilisateur.
answers.jsonl reprend la réponse exacte de l'étape 3, pas la phrase de l'étape 4.
"""
import json

from . import entites, llm
from .outils import OUTILS, ErreurOutil, diagnostic

ESSAIS_MAX = 1   # un seul essai : en cas d'échec, pas de relance (temps de calcul sur CPU)
TEMPERATURE_NOUVEL_ESSAI = 0.7
AVEC_NOMS = ("sparql", "evacuation")
RESULTAT_VIDE = ("La requête ne renvoie aucune ligne. Vérifie le sens des relations, que chaque variable du FILTER "
                 "est liée par un triplet et les noms filtrés, puis renvoie une requête corrigée. Si aucun élément "
                 "ne répond vraiment à la question, renvoie {\"requete\": \"\"}.")

NOMBRE_OU_NUL = {"type": ["number", "null"]}
SCHEMAS = {
    "routeur": {"type": "object", "required": ["type", "outil"], "properties": {
        "type": {"enum": ["question", "demande", "autre"]},
        "outil": {"enum": [*OUTILS, "aucun"]}}},
    "sparql": {"type": "object", "required": ["requete"], "properties": {"requete": {"type": "string"}}},
    "scenario": {"type": "object", "required": ["demande", "t_s"], "properties": {
        "demande": {"enum": ["premiere_alarme", "alarme", "dangereux", "occupes", "personnes"]},
        "t_s": NOMBRE_OU_NUL}},
    "evacuation": {"type": "object", "required": ["requete_espace", "instant", "demande"], "properties": {
        "requete_espace": {"type": "string"},
        "instant": {"anyOf": [{"type": "number"}, {"type": "null"}, {"enum": ["alarme"]}]},
        "demande": {"enum": ["espaces", "espaces_traverses", "portes", "largeur_min_porte", "distance", "sortie",
                             "instant_sans_route"]}}},
    "pareto": {"type": "object", "required": ["jumeau", "mu", "demande", "couverture_min", "noeuds"], "properties": {
        "jumeau": {"type": "boolean"}, "mu": {"type": "integer"},
        "demande": {"enum": ["noeuds_min", "couverture"]},
        "couverture_min": NOMBRE_OU_NUL, "noeuds": NOMBRE_OU_NUL}},
    "shacl": {"type": "object", "required": ["demande", "forme"], "properties": {
        "demande": {"enum": ["formes_violees", "noeuds", "nombre"]}, "forme": {"type": "string"}}},
    "reponse": {"type": "object", "required": ["texte"], "properties": {"texte": {"type": "string"}}},
}


def repondre(ctx, question, journal):
    """Renvoie {type, outil, reponse, requetes_sparql, iterations, jetons, erreur}."""
    route, jetons = llm.appeler("routeur", [{"role": "user", "content": question}], SCHEMAS["routeur"], journal)
    bilan = {"type": (route or {}).get("type", "autre"), "outil": (route or {}).get("outil"), "reponse": None,
             "requetes_sparql": [], "iterations": 1, "jetons": jetons, "erreur": None}
    if bilan["type"] != "question" or bilan["outil"] not in OUTILS:
        return bilan

    # Les outils qui écrivent du SPARQL reçoivent les noms du bâtiment et les éléments reconnus dans la question
    reconnues = entites.reconnaitre(ctx.dico, question) if bilan["outil"] in AVEC_NOMS else []
    contenu = question
    if bilan["outil"] in AVEC_NOMS:
        contenu = "\n\n".join(filter(None, [ctx.presentation(), entites.consigne(reconnues, ctx.noms),
                                            f"Question : {question}"]))
    echanges = [{"role": "user", "content": contenu}]
    for essai in range(ESSAIS_MAX):
        # À température 0 et graine fixe, le modèle répéterait la même commande fausse : un nouvel essai relève
        # la température et change de graine (0, 1, 2 : les résultats restent reproductibles)
        commande, jetons = llm.appeler(bilan["outil"], echanges, SCHEMAS[bilan["outil"]], journal,
                                       temperature=0 if essai == 0 else TEMPERATURE_NOUVEL_ESSAI, graine=essai)
        bilan["iterations"] += 1
        bilan["jetons"] += jetons
        if bilan["outil"] == "sparql" and (commande or {}).get("requete") == "" and essai > 0:
            bilan["reponse"], bilan["erreur"] = [], None   # le modèle confirme qu'aucun élément ne répond
            return bilan
        try:
            liee = {cle: entites.lier(v, reconnues) if cle.startswith("requete") and isinstance(v, str) else v
                    for cle, v in (commande or {}).items()}
            bilan["reponse"], requetes = OUTILS[bilan["outil"]](ctx, liee)
            bilan["requetes_sparql"] += requetes
            bilan["erreur"] = None
            # Un résultat vide est souvent une requête fausse (relation à l'envers, variable non liée) :
            # le modèle corrige, ou confirme qu'aucun élément ne répond
            if bilan["outil"] == "sparql" and bilan["reponse"] == [] and essai < ESSAIS_MAX - 1:
                echanges += [{"role": "assistant", "content": json.dumps(commande, ensure_ascii=False)},
                             {"role": "user", "content": " ".join(filter(None, [diagnostic(ctx, requetes[-1]), RESULTAT_VIDE]))}]
                continue
            return bilan
        except ErreurOutil as e:
            bilan["erreur"] = str(e)
            if liee.get("requete"):
                bilan["requetes_sparql"].append(liee["requete"])
            echanges += [{"role": "assistant", "content": json.dumps(commande, ensure_ascii=False)},
                         {"role": "user", "content": f"Erreur de l'outil : {e}. Corrige la commande."}]
    return bilan


def rediger(ctx, question, bilan, journal):
    """Réponse en français à partir du résultat exact (GlobalId remplacés par les noms)."""
    if bilan["type"] == "demande":
        return "C'est une demande de modification : elle est traitée par la chaîne des demandes."
    if bilan["type"] != "question":
        return "Je ne peux répondre qu'aux questions sur le bâtiment, le scénario d'incendie et les résultats calculés."
    if bilan["erreur"]:
        return f"Je n'ai pas pu répondre : {bilan['erreur']}"
    reponse = bilan["reponse"]
    lisible = [ctx.noms.get(x, x) for x in reponse] if isinstance(reponse, list) else reponse
    message = f"Question : {question}\nRésultat de l'outil {bilan['outil']} : {json.dumps(lisible, ensure_ascii=False)}"
    texte, _ = llm.appeler("reponse", [{"role": "user", "content": message}], SCHEMAS["reponse"], journal)
    return (texte or {}).get("texte", str(lisible))


def forme(reponse, type_attendu):
    """Réponse au format d'answers.jsonl : liste de chaînes pour un ensemble, nombre pour une valeur.
    Une valeur introuvable devient une liste vide : le schéma n'accepte qu'une liste ou un nombre."""
    if type_attendu == "valeur":
        if isinstance(reponse, list) and len(reponse) == 1:
            reponse = reponse[0]
        return reponse if isinstance(reponse, (int, float)) else []
    if reponse is None:
        return []
    return [str(x) for x in reponse] if isinstance(reponse, list) else [str(reponse)]


def traiter_questions(ctx, questions, journal):
    """Une ligne d'answers.jsonl par question de questions.json."""
    lignes = []
    for q in questions:
        bilan = repondre(ctx, q["question"], journal)
        lignes.append({"id": q["id"], "reponse": forme(bilan["reponse"], q["type"]),
                       "requetes_sparql": bilan["requetes_sparql"],
                       "iterations": bilan["iterations"], "jetons": bilan["jetons"]})
        print(f"{q['id']} : {bilan['outil']}, {bilan['iterations']} appels, réponse {lignes[-1]['reponse']}"
              + (f"  ! {bilan['erreur']}" if bilan["erreur"] else ""), flush=True)
    return lignes
