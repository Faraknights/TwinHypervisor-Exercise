"""M6 – Agent neuro-symbolique : un LLM local (Ollama) choisit l'outil et écrit la commande,
les outils symboliques calculent la réponse.

  llm.py        appel du modèle (sortie contrainte en JSON) et journal de chaque appel
  outils/       outils : sparql, scenario (rejeu M5.1), evacuation (Dijkstra M5.2), pareto (M3), shacl (M2.4), un module chacun
  questions.py  routeur -> prompt de l'outil -> outil -> rédaction ; answers.jsonl
  demandes.py   demande de modification -> commande -> copie du graphe -> garde SHACL -> décision ; audit_log.jsonl
Les prompts sont dans prompts/, un fichier par étape.
"""
from .outils import Contexte
from .demandes import traiter_demandes
from .questions import repondre, rediger, traiter_questions
