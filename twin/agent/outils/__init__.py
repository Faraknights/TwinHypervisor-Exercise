"""Outils de l'agent : chacun reçoit la commande JSON produite par le modèle et calcule la réponse.

Le modèle ne recopie jamais un résultat : la réponse vient toujours d'un outil symbolique
(graphe de connaissances, rejeu du scénario, Dijkstra, front de Pareto, validation SHACL). Chaque outil renvoie
(réponse, requêtes SPARQL exécutées) ; une commande inutilisable lève ErreurOutil, dont le message
est renvoyé au modèle pour qu'il la corrige.

  commun.py      ErreurOutil, préfixes SPARQL, Contexte (sorties de la chaîne)
  sparql.py      requête SPARQL du modèle : réparations, vérification, diagnostic d'un résultat vide
  scenario.py    rejeu des observations (M5.1)
  evacuation.py  trajet vers une sortie (Dijkstra, M5.2)
  pareto.py      front de Pareto (M3)
  shacl.py       validation du graphe contre les formes SHACL (M2.4)
"""
from .commun import Contexte, ErreurOutil
from .evacuation import evacuation_
from .pareto import pareto
from .scenario import scenario
from .shacl import shacl
from .sparql import diagnostic, sparql

OUTILS = {"sparql": sparql, "scenario": scenario, "evacuation": evacuation_, "pareto": pareto, "shacl": shacl}
