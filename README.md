# TwinHypervisor – Du BIM au SSI neuro-symbolique

Chaîne complète de l'exercice: maquette IFC → jumeau géométrique (M1) → graphe de connaissances (M2) → déploiement des équipements (M3, M4) → évacuation dynamique (M5) → agent LLM sous contrôle symbolique (M6).

- Rapport: `livrables/rapport.pdf` (source LaTeX dans `rapport/`)
- Carnet de bord et déclaration d'usage de l'IA: `Carnet_de_bord.md`

## Installation

Testé avec Python 3.13 sous Windows. L'agent (M6) utilise un modèle local via [Ollama](https://ollama.com).

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
ollama pull qwen3:4b
```

## Lancer la chaîne

Une seule commande rejoue toute la chaîne:

```
python main.py batiment.ifc --parametres parametres.json --observations observations.csv
```

Sur le Duplex du kit, les paramètres et observations par défaut suffisent:

```
python main.py duplex_TwinHypervisor.ifc
```

Les sorties imposées sont écrites dans `livrables/` et les sorties intermédiaires dans `output/`. Ajouter `--iterations 0` pour sauter le M3 et `--sans-agent` pour sauter le M6 (`python main.py -h` pour toutes les options).

Sur un ordinateur portable (i7 240H, 32 Go, CPU seul), la chaîne complète prend environ 4 min 15, dont la plus grande partie pour l'agent.

## Tests

```
python -m unittest discover tests
```