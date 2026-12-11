# Kit – Thèse CIFRE TwinHypervisor

Exercice « Du BIM au SSI neuro-symbolique ». L'énoncé complet est dans `Exercice_enonce.pdf`.

| Fichier | Contenu |
|---|---|
| `Exercice_enonce.pdf` / `.docx` | Énoncé, livrables, second entretien, barème |
| `duplex_TwinHypervisor.ifc` | Maquette IFC2x3 du Duplex (deux logements, deux niveaux), adaptée pour l'exercice |
| `parametres.json` | Paramètres de l'exercice |
| `observations.csv` | Scénario d'incendie : observations des capteurs, toutes les 10 s pendant 600 s |
| `articles/` | Chambon et al. IWCMC 2024, Chambon et al. PIMRC 2023, Pang et al. 2024 (accès libre, CC BY) |
| `ontologie/` | Ontologie socle obligatoire, 8 formes SHACL publiques, exemple de graphe conforme |
| `questions.json` | 20 questions pour l'agent |
| `demandes_modification.json` | 4 demandes de modification pour l'agent |
| `schemas/` | Schémas JSON des sorties imposées |

Vérification rapide : `pyshacl -s ontologie/formes_publiques.ttl -e ontologie/ssi_socle.ttl -i rdfs -a ontologie/exemple_minimal.ttl` doit renvoyer « Conforms: True ».

La maquette est issue des « Common Building Information Model Files » (NIBS / buildingSMART alliance) et a été modifiée pour cet exercice. Le scénario d'incendie est synthétique. Les règles SSI fournies sont des simplifications pédagogiques sans valeur réglementaire. Les articles de l'équipe sont transmis pour les seuls besoins de l'exercice : merci de ne pas les diffuser.
