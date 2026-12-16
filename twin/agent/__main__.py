"""Agent du M6, à lancer à la racine du projet : il lit les sorties de main.py dans livrables/ (kg.ttl, geometry.json, pareto.json).

  python -m twin.agent "Quels espaces sont au niveau Level 2 ?"   une question, réponse rédigée
  python -m twin.agent --questions questions.json                  toutes les questions -> livrables/answers.jsonl
  python -m twin.agent --demandes demandes_modification.json       demandes D1… -> livrables/audit_log.jsonl
Chaque appel au modèle est journalisé dans livrables/journal_llm.jsonl (journal_demandes.jsonl pour les demandes).
"""
import argparse
import json
import sys
import time

from twin.agent import Contexte, llm, rediger, repondre, traiter_demandes, traiter_questions

parser = argparse.ArgumentParser(description="Agent neuro-symbolique (M6)")
parser.add_argument("question", nargs="?", help="une question posée à l'agent")
parser.add_argument("--questions", help="fichier de questions (questions.json) à traiter")
parser.add_argument("--demandes", help="fichier de demandes de modification (demandes_modification.json)")
parser.add_argument("--sortie", default="livrables/answers.jsonl")
parser.add_argument("--audit", default="livrables/audit_log.jsonl")
parser.add_argument("--journal", help="journal des appels au modèle (par défaut dans livrables/)")
args = parser.parse_args()
sys.stdout.reconfigure(errors="replace")   # console Windows en cp1252 : remplacer au lieu de planter
if not args.question and not args.questions and not args.demandes:
    parser.error("donner une question, --questions ou --demandes")
if not args.journal:
    args.journal = "livrables/journal_demandes.jsonl" if args.demandes else "livrables/journal_llm.jsonl"

debut = time.perf_counter()
ctx = Contexte()
journal = []
if args.question:
    bilan = repondre(ctx, args.question, journal)
    print(rediger(ctx, args.question, bilan, journal))
    print(f"(outil {bilan['outil']}, réponse exacte {bilan['reponse']}, requêtes {bilan['requetes_sparql']})")
elif args.demandes:
    with open(args.demandes, encoding="utf-8") as f:
        lignes, _ = traiter_demandes(ctx, json.load(f)["demandes"], journal)
    with open(args.audit, "w", encoding="utf-8") as f:
        for ligne in lignes:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    for ligne in lignes:
        print(f"{ligne['demande_id']} : {ligne['decision']} ({ligne['source']}) {ligne['formes_violees']}")
    print(f"{args.audit} : {len(lignes)} lignes")
else:
    with open(args.questions, encoding="utf-8") as f:
        lignes = traiter_questions(ctx, json.load(f)["questions"], journal)
    with open(args.sortie, "w", encoding="utf-8") as f:
        for ligne in lignes:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
    print(f"{args.sortie} : {len(lignes)} réponses")
llm.ecrire_journal(journal, args.journal)
print(f"{args.journal} : {len(journal)} appels au modèle ({llm.MODELE}), "
      f"{sum(a['duree_s'] for a in journal):.0f} s de modèle, {time.perf_counter() - debut:.0f} s au total")
