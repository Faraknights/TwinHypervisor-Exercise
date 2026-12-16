"""Chaîne complète : IFC -> géométrie (M1) -> graphe (M2) -> déploiement SSI (M4) -> évacuation (M5) -> M3.

Ordre :
  1. M1     géométrie, puis M2 : structure du graphe (ne dépend que de la géométrie)
  2. M1.3   voxels, chemins d'évacuation (Dijkstra) et carte des pertes radio, calculés une fois pour tous
  3. M4     caméras, détecteurs et déclencheurs, réseau (+ relais), devices.json, ajout au graphe (M4.4)
  4. M5.1   rejeu des observations : alarme et espaces Dangerous dans le graphe (algorithme 1 de Pang)
     M5.2   à chaque pas, stratégie 1 (sortie la plus proche) et stratégie 2 (Dijkstra sur le graphe dynamique)
     M5.3   pénalité de 1 000 m de Pang contre contrainte dure (F8) ; routes du dernier instant dans le graphe
     M5.4   routes des deux stratégies, pas par pas, dans evacuation_dynamique.jsonl
  5. M2.4   validation SHACL et écriture de kg.ttl
  6. M3     reproduction IWCMC : le plus long, sauté avec --iterations 0 (l'agent lit alors le pareto.json existant)
  7. M6     agent : questions -> answers.jsonl, demandes -> audit_log.jsonl (modèle local par Ollama),
            sauté avec --sans-agent
Si le M4 échoue sur une maquette, l'erreur est affichée et le graphe est tout de même validé et écrit.
"""
import argparse
import json
import os
import sys
import traceback

import ifcopenshell

from twin import evacuation, geometry, graphe, iwcmc, ssi, voxels
from twin.graphe.vocabulaire import EX
from twin.iwcmc import materiaux


def main():
    parser = argparse.ArgumentParser(description="Chaîne BIM -> SSI neuro-symbolique")
    parser.add_argument("ifc", help="maquette IFC du bâtiment")
    parser.add_argument("--parametres", default="parametres.json", help="paramètres de l'exercice")
    parser.add_argument("--observations", default="observations.csv", help="scénario d'incendie")
    parser.add_argument("--livrables", default="livrables", help="dossier des sorties imposées (schémas)")
    parser.add_argument("--sortie", default="output", help="dossier des sorties hors schéma")
    parser.add_argument("--iterations", type=int, default=iwcmc.parametres.N_IT,
                        help="itérations du PREP-NSGA (M3), 0 pour sauter le M3")
    parser.add_argument("--questions", default="questions.json", help="questions pour l'agent (M6)")
    parser.add_argument("--demandes", default="demandes_modification.json", help="demandes pour l'agent (M6)")
    parser.add_argument("--sans-agent", action="store_true", help="ne pas lancer l'agent (M6)")
    args = parser.parse_args()
    # Une console Windows en cp1252 ne sait pas écrire certains caractères (Γ, µ) : remplacés au lieu de planter
    sys.stdout.reconfigure(errors="replace")

    m = ifcopenshell.open(args.ifc)
    os.makedirs(args.livrables, exist_ok=True)
    livrable = lambda nom: os.path.join(args.livrables, nom)
    with open(args.parametres, encoding="utf-8") as f:
        parametres = json.load(f)

    # 1. M1.1 - M1.2 - M1.4, puis M2.2 - M2.3 : structure du graphe
    geo = geometry.run(m, livrable("geometry.json"))
    print(f"{livrable('geometry.json')} : {len(geo['espaces'])} espaces, {len(geo['liaisons'])} liaisons, "
          f"{len(geo['anomalies'])} anomalies")
    kg = construire_graphe(geo, m, args.observations, parametres)

    # 2. M1.3, et ce que plusieurs modules partagent
    vox, _ = voxels.run(m, geo, args.sortie, parametres["pas_grille_m"])
    nb_positions = sum(len(p) for p in vox["positions_autorisees"].values())
    print(f"{args.sortie}/voxels.json : grille {vox['dimensions']}, {nb_positions} positions autorisées")
    chemins = evacuation.chemins_vers_sortie(geo)        # chemins des caméras (M4.1) et du graphe (M4.4)
    categories = materiaux.categories_elements(m, vox)   # matériaux du jumeau : M4.3 et M3
    pertes = materiaux.carte_pertes(vox, categories, avec_jumeau=True)

    # 3. M4
    try:
        deployer_ssi(geo, vox, chemins, pertes, parametres, args, kg)
    except Exception:
        traceback.print_exc()
        print("  ! M4 interrompu : le graphe est validé et écrit sans le déploiement SSI")

    # 4. M5.1 à M5.4
    etats = rejouer_scenario(kg, geo)
    lignes = comparer_strategies(geo, etats)
    comparer_penalite(geo, etats)
    ajouter_routes_actuelles(kg, etats, lignes)
    evacuation.ecrire(lignes, livrable("evacuation_dynamique.jsonl"))
    print(f"{livrable('evacuation_dynamique.jsonl')} : {len(lignes)} lignes")

    # 5. M2.4 - validation SHACL des formes publiques
    conforme, violations = graphe.valider(kg)
    print(f"SHACL (formes publiques) : {'conforme' if conforme else 'NON conforme'}")
    for message, nombre in violations.items():
        print(f"  - {nombre} x {message}")
    graphe.ecrire(kg, livrable("kg.ttl"))
    print(f"{livrable('kg.ttl')} : {len(kg)} triplets")

    # 6. M3 - reproduction IWCMC 2024
    if args.iterations > 0:
        scenarios, repartition = iwcmc.run(m, vox, geo, livrable("pareto.json"), args.iterations, categories, pertes)
        print(f"{livrable('pareto.json')} : matériaux des obstacles (part du volume) {repartition}")
        for s in scenarios:
            tailles = [f["n_equipements"] for f in s["front"]]
            plage = f"{min(tailles)} à {max(tailles)} appareils" if tailles else "aucune solution"
            limite = "" if s["iterations"] == args.iterations else f" (limite de temps : {s['iterations']} itérations)"
            print(f"  {s['scenario']} : {plage}, {s['temps_cpu_s']} s CPU{limite}")

    # 7. M6 - agent neuro-symbolique, sur les sorties qui viennent d'être écrites
    if not args.sans_agent:
        try:
            lancer_agent(args, livrable)
        except Exception:
            traceback.print_exc()
            print("  ! M6 interrompu (Ollama est-il lancé, le modèle installé ?) : les sorties M1 à M5 sont écrites")


#M2.2 - M2.3 : niveaux, espaces, portes, liaisons, éléments de l'IFC, observations, paramètres
def construire_graphe(geo, m, chemin_observations, parametres):
    kg, bilan = graphe.construire_graphe(geo, m, chemin_observations, parametres)
    print(f"graphe : {len(kg)} triplets, {bilan['escaliers']} escaliers, "
          f"{bilan['equipements_ifc']} équipements SSI lus dans l'IFC, {bilan['observations']} observations, "
          f"largeur de {bilan['portes_avec_largeur']} portes, surface GSA de {bilan['espaces_avec_surface_gsa']} espaces")
    if bilan["equipements_non_places"]:
        print(f"  ! {len(bilan['equipements_non_places'])} équipements IFC hors de tout espace, ignorés : "
              f"{bilan['equipements_non_places']}")
    if bilan["espaces_inconnus"]:
        print(f"  ! observations ignorées : espaces absents de la maquette {bilan['espaces_inconnus']}")
    return kg


#M4.1 à M4.4 : écrit devices.json (twin/ssi) et ajoute le déploiement au graphe kg
def deployer_ssi(geo, vox, chemins, pertes, parametres, args, kg):
    r = ssi.run(geo, vox, chemins, pertes, parametres, args.parametres, args.sortie,
                os.path.join(args.livrables, "devices.json"))
    cameras, detection, reseau = r["cameras"], r["detection"], r["reseau"]
    print(f"{args.sortie}/chemins_evacuation.json : {len(r['cellules'])} voxels de chemin")
    print(f"caméras : {len(cameras['cameras'])}, voxels de chemin vus "
          f"{cameras['couverture']:.1%}, full-view {cameras['couverture_full_view']:.1%} "
          f"({len(cameras['cellules_sans_full_view'])} voxels jamais vus de face), {cameras['temps_s']} s")
    print(f"détecteurs : {len(detection['detecteurs'])}, déclencheurs manuels : "
          f"{len(detection['declencheurs'])}, zones de détection : {len(detection['zones'])}, {detection['temps_s']} s")
    for d in detection["declencheurs_trop_loin"]:
        print(f"  ! déclencheur à {d['distance_sortie_m']} m de la sortie {d['sortie_globalId']}")
    sans_plafond = {d["espace_globalId"] for d in detection["detecteurs"] if d["sans_position_autorisee"]}
    if sans_plafond:
        print(f"  ! espaces sans position autorisée, détecteur placé au centre : {sorted(sans_plafond)}")
    print(f"{args.sortie}/reseau_ssi.json : {len(reseau['liens'])} liaisons, Γ = {reseau['gamma_initial']} sans relais, "
          f"{len(reseau['relais'])} relais ajoutés -> Γ = {reseau['gamma']} (mu = {reseau['mu']} "
          f"{'respecté' if reseau['respecte'] else 'NON respecté'}), {reseau['temps_s']} s")
    print(f"{args.livrables}/devices.json : {r['devices']['objectif']['valeur']} équipements")

    # M4.4 - le déploiement dans le graphe
    nb_equipements, nb_chemins = graphe.ajouter_deploiement(
        kg, geo, r["devices"]["equipements"], r["cellules"], cameras["vue_par_camera"], reseau["liens"], chemins)
    print(f"graphe : {nb_equipements} équipements du M4 et {nb_chemins} chemins d'évacuation ajoutés")


#M5.1 : rejoue les observations dans le graphe kg et affiche quand chaque espace passe en alarme ou en danger
def rejouer_scenario(kg, geo):
    etats = graphe.rejouer(kg)
    if not etats:
        print("M5.1 : aucune observation à rejouer")
        return etats
    noms = {e["globalId"]: e["nom"] for e in geo["espaces"]}
    debut_alarme, debut_danger = {}, {}
    for etat in etats:
        for gid in etat["alarme"]:
            debut_alarme.setdefault(gid, etat["t_s"])
        for gid in etat["dangereux"]:
            debut_danger.setdefault(gid, etat["t_s"])
    print(f"M5.1 : {len(etats)} pas rejoués, de {etats[0]['t_s']} à {etats[-1]['t_s']} s")
    print("  alarme    : " + (", ".join(f"{noms[g]} {t} s" for g, t in debut_alarme.items()) or "aucune"))
    print("  Dangerous : " + (", ".join(f"{noms[g]} {t} s" for g, t in debut_danger.items()) or "aucun"))
    return etats


#M5.2 : les deux stratégies à chaque pas, et ce qui les distingue
def comparer_strategies(geo, etats):
    lignes = evacuation.comparer(geo, etats)
    b = evacuation.bilan(lignes)
    noms = {e["globalId"]: e["nom"] for e in geo["espaces"]}
    print(f"M5.2 : {len(lignes) // 2} couples (pas, espace occupé) évalués avec les deux stratégies")
    for cle, texte in [("dans_le_feu", "stratégie 1 à travers un espace Dangerous"),
                       ("sans_route_sure", "stratégie 2 sans route sûre"),
                       ("detours", "stratégie 2 en détour")]:
        cas = b[cle]
        if not cas:
            print(f"  {texte} : jamais")
            continue
        espaces = sorted({noms[c["espace_globalId"]] for c in cas})
        print(f"  {texte} : dès {cas[0]['t_s']} s, {len(cas)} pas x espace, espaces {', '.join(espaces)}")
    return lignes


#M5.3 : ce que change la contrainte dure (F8) par rapport à la pénalité de 1 000 m de Pang
def comparer_penalite(geo, etats):
    b = evacuation.bilan_penalite(evacuation.comparer_penalite(geo, etats))
    print(f"M5.3 : pénalité de Pang ({evacuation.contrainte.PENALITE_M} m) contre contrainte dure (F8), "
          f"{b['cas']} cas (pas x espace occupé)")
    print(f"  même route : {b['identiques']} cas")
    print(f"  route de Pang refusée par F8 (traverse un espace Dangerous) : {b['pang_dans_le_feu']} cas, "
          f"dont {b['avec_route_sure']} alors qu'une route sûre existait")
    distances = b["distances_pang_sans_route_sure"]
    if b["sans_route_sure"]:
        plage = f"Pang annonce {min(distances)} à {max(distances)} m" if distances else "Pang non plus"
        print(f"  aucune route sûre : {b['sans_route_sure']} cas -> confinement et secours ({plage})")
    print(f"  routes de la contrainte dure refusées par F8 : {b['contrainte_refusee']}")
    return b


#M5.3 : le graphe garde l'état du dernier instant ; on y écrit les routes sûres recommandées à cet instant
def ajouter_routes_actuelles(kg, etats, lignes):
    if not etats:
        return
    dernier = etats[-1]
    routes = [l for l in lignes if l["t_s"] == dernier["t_s"] and l["strategie"] == 2 and l["route"]]
    for l in routes:
        graphe.ajouter_route(kg, EX[f"Route_{l['espace_globalId']}"], l["route"], l["sortie_globalId"],
                             dernier["horodatage"])
    print(f"graphe : {len(routes)} routes d'évacuation valides à {dernier['t_s']} s ajoutées")


#M6 : les questions puis les demandes, un seul journal des appels au modèle
def lancer_agent(args, livrable):
    from twin.agent import Contexte, llm, traiter_demandes, traiter_questions   # import local : ollama n'est utile qu'ici

    ctx = Contexte(livrable("kg.ttl"), livrable("geometry.json"), livrable("pareto.json"))
    journal = []
    with open(args.questions, encoding="utf-8") as f:
        reponses = traiter_questions(ctx, json.load(f)["questions"], journal)
    ecrire_jsonl(reponses, livrable("answers.jsonl"))
    print(f"{livrable('answers.jsonl')} : {len(reponses)} réponses")
    with open(args.demandes, encoding="utf-8") as f:
        audit, _ = traiter_demandes(ctx, json.load(f)["demandes"], journal)
    ecrire_jsonl(audit, livrable("audit_log.jsonl"))
    for ligne in audit:
        print(f"  {ligne['demande_id']} : {ligne['decision']} ({ligne['source']}) {ligne['formes_violees']}")
    print(f"{livrable('audit_log.jsonl')} : {len(audit)} lignes")
    llm.ecrire_journal(journal, livrable("journal_llm.jsonl"))
    print(f"{livrable('journal_llm.jsonl')} : {len(journal)} appels au modèle ({llm.MODELE}), "
          f"{sum(a['duree_s'] for a in journal):.0f} s de modèle")


def ecrire_jsonl(lignes, chemin):
    with open(chemin, "w", encoding="utf-8") as f:
        for ligne in lignes:
            f.write(json.dumps(ligne, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
