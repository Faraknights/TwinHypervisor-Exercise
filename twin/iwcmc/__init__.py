"""M3 - Reproduction de IWCMC 2024 (Chambon et al.) sur la grille de voxels du M1.3.

    parametres  tableaux I et II de l'article, et nos choix
    materiaux   catégorie du tableau I de chaque obstacle IFC
    propagation modèle multi-murs (éq. 2)
    score       couverture (éq. 1, 3, 4) et mesures des figures 4 et 5
    connexite   contrainte de mu-connexité
    prep_nsga   algorithme génétique PREP-NSGA (algorithme 1)

Quatre scénarios : avec / sans jumeau, mu = 0 / 3. Sans jumeau, l'optimisation voit tous les obstacles
dans le matériau le plus absorbant ; ses solutions sont ensuite mesurées dans l'environnement avec
jumeau (section V.C de l'article).

Les 4 scénarios sont indépendants : ils tournent en parallèle, un par cœur du processeur. Chacun a sa
propre graine, les résultats sont donc les mêmes qu'en les lançant l'un après l'autre.
Chaque scénario s'arrête au bout de TEMPS_MAX_S secondes (temps réel), même si les N_IT itérations ne
sont pas finies : la chaîne se termine toujours, même sur un grand bâtiment. pareto.json indique le
nombre d'itérations faites ; sur le Duplex, les 300 itérations tiennent largement dans cette limite.
"""
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from twin import voxels
from twin.iwcmc import connexite, materiaux, parametres, score
from twin.iwcmc.prep_nsga import PrepNsga, premier_front
from twin.iwcmc.propagation import Environnement


#Lance les 4 scénarios (avec / sans jumeau, mu = 0 / 3) en parallèle et écrit pareto.json
#categories, pertes_jumeau : materiaux.categories_elements et la carte des pertes avec jumeau, si elles
#sont déjà calculées (main.py les partage avec le M4.3) ; sinon calculées ici
def run(m, vox, geo, fichier="pareto.json", n_it=parametres.N_IT, categories=None, pertes_jumeau=None):
    debut = time.perf_counter()
    if categories is None:
        categories = materiaux.categories_elements(m, vox)
    if pertes_jumeau is None:
        pertes_jumeau = materiaux.carte_pertes(vox, categories, avec_jumeau=True)
    a_couvrir = zone_a_couvrir(vox, geo)
    environnements = {
        "avec jumeau": Environnement(vox, pertes_jumeau, a_couvrir),
        "sans jumeau": Environnement(vox, materiaux.carte_pertes(vox, categories, avec_jumeau=False), a_couvrir),
    }
    reel = environnements["avec jumeau"]

    taches = [(nom, env, reel, vox["positions_autorisees"], mu, n_it)
              for mu in parametres.MUS for nom, env in environnements.items()]
    with ProcessPoolExecutor(max_workers=min(len(taches), os.cpu_count() or 1)) as processus:
        resultats = list(processus.map(scenario, *zip(*taches)))

    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(pareto(resultats, n_it, time.perf_counter() - debut), f, ensure_ascii=False, indent=2)
    return resultats, materiaux.repartition(vox, categories)


#Un scénario : PREP-NSGA dans `env`, puis mesure du front dans l'environnement réel (avec jumeau)
def scenario(nom, env, reel, positions_par_etage, mu, n_it):
    debut = time.process_time()
    rng = np.random.default_rng(parametres.GRAINE)
    algo = PrepNsga(env, positions_par_etage, mu, rng)
    population = algo.lancer(n_it)

    front = []
    for individu in front_final(algo, population):
        positions = algo.coordonnees(individu)
        couverture, qualite = score.mesures(reel, positions)
        front.append({
            "scenario": f"{nom}, mu={mu}",
            "n_equipements": len(individu),
            "couverture": round(couverture, 4),
            "qualite_lien_moyenne_dBm": round(qualite, 2),
            "connectivite": connexite.connectivite(connexite.graphe_liaisons(reel, positions)),
            "f_obj_optimisation": round(algo.f_obj(individu), 1),
            "positions_m": positions,
        })

    return {"scenario": f"{nom}, mu={mu}", "temps_cpu_s": round(time.process_time() - debut, 1),
            "iterations": algo.iterations_faites, "front": front}


#pareto.json : le schéma décrit UN objet (scenario, parametres_algo, front). On y met les 4 scénarios :
#chaque point du front porte son "scenario", et le temps de chaque scénario est donné à part.
#temps_cpu_s additionne les 4 scénarios ; temps_reel_s est la durée mesurée, scénarios en parallèle.
def pareto(resultats, n_it, temps_reel=None):
    sortie = {
        "scenario": ", ".join(r["scenario"] for r in resultats),
        "parametres_algo": parametres_algo(n_it),
        "temps_cpu_s": round(sum(r["temps_cpu_s"] for r in resultats), 1),
        "temps_cpu_s_par_scenario": {r["scenario"]: r["temps_cpu_s"] for r in resultats},
        # Itérations faites dans la limite de temps (N_it si elle n'a pas été atteinte)
        "iterations_par_scenario": {r["scenario"]: r.get("iterations", n_it) for r in resultats},
        "front": [point for r in resultats for point in r["front"]],
    }
    if temps_reel is not None:
        sortie["temps_reel_s"] = round(temps_reel, 1)
    return sortie


#Front de Pareto final, trié par nombre d'appareils (jugé dans l'environnement de l'optimisation)
def front_final(algo, population):
    objectifs = [(len(ind), algo.f_obj(ind)) for ind in population]
    front = premier_front(objectifs, range(len(population)))
    return sorted((population[i] for i in front), key=len)


#Zone à couvrir : l'air des espaces occupables (c'est là que se trouvent les personnes et les équipements),
#plus le voxel de chaque position autorisée, où il faut connaître le signal pour les liaisons entre appareils
def zone_a_couvrir(vox, geo):
    zone = voxels.voxels_dans_espaces_occupables(vox, geo)
    origine, taille = np.array(vox["origine_m"]), np.array(vox["taille_voxel_m"])
    for positions in vox["positions_autorisees"].values():
        for p in positions:
            i, j, k = np.clip(np.floor((np.array(p) - origine) / taille).astype(int), 0, np.array(zone.shape) - 1)
            zone[i, j, k] = True
    return zone


#Paramètres recopiés dans pareto.json, pour qu'un lecteur puisse refaire le calcul
def parametres_algo(n_it):
    p = parametres
    return {
        "technologie": "WiFi 2,4 GHz", "PL0_dB": p.PL0, "pertes_dB_par_cm": p.PERTE_MATERIAU,
        "E_TX_dBm": p.E_TX, "S_RX_dBm": p.S_RX, "alpha": p.ALPHA, "beta": p.BETA, "mu": list(p.MUS),
        "N_it": n_it, "N_pop": p.N_POP, "N_mu": p.N_MU, "gamma_m": p.GAMMA, "N_max": p.N_MAX,
        "temps_max_s_par_scenario": p.TEMPS_MAX_S, "X_sigma": "omis (perte moyenne)", "graine": p.GRAINE,
    }
