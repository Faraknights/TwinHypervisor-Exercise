"""Ce que partagent les outils : l'erreur renvoyée au modèle, les préfixes SPARQL et le contexte
(sorties de la chaîne relues une fois pour toutes les questions)."""
import json
from pathlib import Path

from rdflib import Graph

from twin import evacuation, graphe
from .. import entites

PREFIXES = """PREFIX ssi: <https://ligm.univ-eiffel.fr/twinhypervisor/ssi#>
PREFIX bot: <https://w3id.org/bot#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""
LIGNES_MAX = 200   # au-delà, la requête est sans doute fausse (produit cartésien)


class ErreurOutil(Exception):
    pass


class Contexte:
    """Sorties de la chaîne (M1 à M5, M3) relues une fois pour toutes les questions."""

    def __init__(self, kg="livrables/kg.ttl", geometry="livrables/geometry.json", pareto="livrables/pareto.json"):
        self.g = Graph().parse(kg)
        with open(geometry, encoding="utf-8") as f:
            self.geo = json.load(f)
        copie = Graph()
        copie += self.g                      # rejouer modifie l'état des espaces : on rejoue sur une copie
        self.etats = graphe.rejouer(copie)   # kg.ttl ne garde que le dernier instant
        self.circulation = evacuation.graphe_circulation(self.geo)
        self.pareto = json.loads(Path(pareto).read_text(encoding="utf-8")) if Path(pareto).exists() else None
        self.noms = {str(gid): str(nom) for _, gid, nom in self.g.query(
            PREFIXES + "SELECT ?x ?gid ?nom WHERE { ?x ssi:ifcGlobalId ?gid ; rdfs:label ?nom }")}
        self.dico = entites.dictionnaire(self.geo)   # noms d'espaces et de niveaux reconnus dans les questions

    def presentation(self):
        """Ce que le modèle doit savoir du bâtiment pour écrire une requête : les noms de niveaux et d'espaces
        tels qu'ils sont écrits dans le graphe (souvent en anglais), pour qu'il ne les invente ni ne les traduise."""
        noms_longs = sorted({e["type"] for e in self.geo["espaces"] if e.get("type")})
        return (f"Niveaux du bâtiment : {', '.join(n['nom'] for n in self.geo['niveaux'])}\n"
                f"Types de pièces (ssi:ifcLongName) : {', '.join(noms_longs)}")
