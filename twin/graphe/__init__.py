"""M2 – Graphe de connaissances.

  construction.py  assemble le graphe : structure du bâtiment (depuis geometry.json) + étapes ci-dessous
  deploiement.py   déploiement SSI du M4 ajouté au graphe (M4.4)
  dynamique.py     rejeu des observations, alarme et états Dangerous (M5.1, algorithme 1 de Pang),
                   routes d'évacuation et garde F8 (M5.3)
  elements_ifc.py  escaliers et équipements SSI relus dans l'IFC
  observations.py  capteurs IoT du scénario, observations SOSA, état initial des espaces
  validation.py    validation SHACL des formes publiques (M2.4)
  vocabulaire.py   espaces de noms RDF et outils communs
"""
from .construction import construire_graphe, ecrire
from .deploiement import ajouter_deploiement
from .dynamique import ajouter_route, refusees_par_f8, rejouer
from .validation import valider
