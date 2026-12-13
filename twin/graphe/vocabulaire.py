"""Espaces de noms RDF et petits outils communs à tous les modules qui écrivent le graphe."""
from decimal import Decimal

from rdflib import XSD, Graph, Literal, Namespace

SSI = Namespace("https://ligm.univ-eiffel.fr/twinhypervisor/ssi#")   # socle + notre extension
BOT = Namespace("https://w3id.org/bot#")                             # bâtiment
SOSA = Namespace("http://www.w3.org/ns/sosa/")                       # capteurs et observations
SSN = Namespace("http://www.w3.org/ns/ssn/")                         # systèmes et déploiements
SAREF = Namespace("https://saref.etsi.org/core/")                    # appareils connectés
EX = Namespace("https://ligm.univ-eiffel.fr/twinhypervisor/kg#")     # les objets de notre bâtiment


def iri(prefixe, global_id):
    """Nom d'un objet du graphe à partir de son GlobalId IFC (unique, contrairement aux noms)."""
    return EX[f"{prefixe}_{global_id}"]


def decimal(valeur):
    # str() d'abord pour garder 15.591 et non 15.5909999999...
    return Literal(Decimal(str(valeur)), datatype=XSD.decimal)


def nouveau_graphe():
    g = Graph()
    for prefixe, ns in [("ssi", SSI), ("bot", BOT), ("sosa", SOSA), ("ssn", SSN), ("saref", SAREF), ("ex", EX)]:
        g.bind(prefixe, ns)
    return g
