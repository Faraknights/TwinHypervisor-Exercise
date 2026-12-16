"""M2.4 – Validation du graphe contre les formes SHACL publiques."""
from functools import lru_cache
from pathlib import Path

from rdflib import RDF, Graph, Namespace

RACINE = Path(__file__).resolve().parents[2]  # pour lancer la chaîne depuis n'importe quel dossier
SH = Namespace("http://www.w3.org/ns/shacl#")
FORMES = RACINE / "ontologie" / "formes_publiques.ttl"


#Ontologie (socle + extension) et formes, lues une seule fois : le M5.3 valide à chaque pas du rejeu
@lru_cache(maxsize=None)
def charger(formes):
    ontologie = Graph().parse(str(RACINE / "ontologie" / "ssi_socle.ttl"))
    ontologie.parse(str(RACINE / "livrables" / "ontology.ttl"))
    return ontologie, Graph().parse(str(formes))


def resultats(g, formes=FORMES, inference="rdfs"):
    """Valide avec l'inférence RDFS, comme la commande du LISEZMOI (inference="none" pour un graphe
    dont tous les types sont écrits). Retourne (conforme, [(nœud en défaut, message)])."""
    from pyshacl import validate   # import local : pyshacl est lent à charger

    ontologie, shacl = charger(str(formes))
    conforme, rapport, _ = validate(g, shacl_graph=shacl, ont_graph=ontologie, inference=inference)
    return conforme, [(rapport.value(r, SH.focusNode), str(rapport.value(r, SH.resultMessage)))
                      for r in rapport.subjects(RDF.type, SH.ValidationResult)]


def valider(g, formes=FORMES):
    """Retourne (conforme, {message: nombre de violations})."""
    conforme, liste = resultats(g, formes)
    violations = {}
    for _, message in liste:
        violations[message] = violations.get(message, 0) + 1
    return conforme, violations
