"""M2.4 – Validation du graphe contre les formes SHACL publiques."""
from pathlib import Path

from rdflib import RDF, Graph, Namespace

RACINE = Path(__file__).resolve().parents[2]  # pour lancer la chaîne depuis n'importe quel dossier
SH = Namespace("http://www.w3.org/ns/shacl#")


def valider(g, formes=RACINE / "ontologie" / "formes_publiques.ttl"):
    """Valide avec l'inférence RDFS, comme la commande du LISEZMOI.
    Retourne (conforme, {message: nombre de violations})."""
    from pyshacl import validate   # import local : pyshacl est lent à charger

    ontologie = Graph().parse(str(RACINE / "ontologie" / "ssi_socle.ttl"))
    ontologie.parse(str(RACINE / "ontology.ttl"))
    conforme, resultats, _ = validate(g, shacl_graph=Graph().parse(str(formes)), ont_graph=ontologie,
                                      inference="rdfs")
    violations = {}
    for resultat in resultats.subjects(RDF.type, SH.ValidationResult):
        message = str(resultats.value(resultat, SH.resultMessage))
        violations[message] = violations.get(message, 0) + 1
    return conforme, violations
