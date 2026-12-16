"""Appel du modèle local (Ollama) et journal de chaque appel : prompt, réponse, durée.

Chaque prompt est un fichier de prompts/. La sortie du modèle est contrainte à un JSON schema (paramètre
format d'Ollama) : le modèle ne peut produire que la commande attendue, sans texte libre.
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import ollama

MODELE = "qwen3:4b"
DOSSIER_PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
# Température 0 et graine fixe : les mêmes réponses d'une exécution à l'autre.
# CPU_SEUL (num_gpu 0) : comme sur la machine de l'entretien, pour que les durées mesurées soient les vraies.
# À False pendant la mise au point des prompts : toutes les couches sur GPU (999), pour aller plus vite.
CPU_SEUL = True
OPTIONS = {"temperature": 0, "seed": 0, "num_ctx": 8192, "num_gpu": 0 if CPU_SEUL else 999}


def prompt(nom):
    return (DOSSIER_PROMPTS / f"{nom}.md").read_text(encoding="utf-8")


def appeler(nom_prompt, echanges, schema, journal, temperature=0, graine=0):
    """Envoie le prompt système nom_prompt suivi des échanges (messages user / assistant).
    Ajoute l'appel au journal et renvoie (JSON produit ou None, jetons consommés)."""
    messages = [{"role": "system", "content": prompt(nom_prompt)}] + echanges
    debut = time.perf_counter()
    r = ollama.chat(model=MODELE, messages=messages, format=schema, think=False,
                    options={**OPTIONS, "temperature": temperature, "seed": graine})
    jetons = (r.prompt_eval_count or 0) + (r.eval_count or 0)
    journal.append({
        "horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "modele": MODELE,
        "prompt": f"prompts/{nom_prompt}.md",
        "temperature": temperature,
        "graine": graine,
        "messages": list(echanges),   # copie : la conversation continue après cet appel
        "reponse": r.message.content,
        "duree_s": round(time.perf_counter() - debut, 2),
        "jetons": jetons,
        # Détail donné par Ollama (en ns) : chargement du modèle, lecture du prompt, génération de la réponse
        "chargement_s": round((r.load_duration or 0) / 1e9, 2),
        "lecture_prompt_s": round((r.prompt_eval_duration or 0) / 1e9, 2),
        "jetons_prompt": r.prompt_eval_count or 0,
        "generation_s": round((r.eval_duration or 0) / 1e9, 2),
        "jetons_generes": r.eval_count or 0,
    })
    try:
        return json.loads(r.message.content), jetons
    except json.JSONDecodeError:
        return None, jetons


def ecrire_journal(journal, chemin):
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        for ligne in journal:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
