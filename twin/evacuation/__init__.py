"""Évacuation : graphe de circulation entre espaces et plus courts chemins vers les sorties.

  circulation.py  graphe de circulation (depuis geometry.json) et chemin statique vers la sortie la plus proche
  strategies.py   M5.2 : stratégies 1 (statique) et 2 (Dijkstra sur le graphe dynamique) à chaque pas du rejeu ;
                  M5.4 : écriture de evacuation_dynamique.jsonl
  contrainte.py   M5.3 : pénalité de 1 000 m de Pang contre contrainte dure (forme F8)
"""
from .circulation import EXTERIEUR, chemins_vers_sortie, graphe_circulation
from .contrainte import bilan_penalite, comparer_penalite, route_penalisee
from .strategies import bilan, comparer, ecrire, route_sure
