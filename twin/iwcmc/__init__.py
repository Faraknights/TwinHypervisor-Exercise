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
"""
import json
import time

import numpy as np

from twin.iwcmc import connexite, materiaux, parametres, score
from twin.iwcmc.prep_nsga import PrepNsga, premier_front
from twin.iwcmc.propagation import Environnement


#Lance les 4 scénarios (avec / sans jumeau, mu = 0 / 3) et écrit pareto.json
def run(m, vox, fichier="pareto.json", n_it=parametres.N_IT):
    categories = materiaux.categories_elements(m, vox)
    environnements = {
        "avec jumeau": Environnement(vox, materiaux.carte_pertes(vox, categories, avec_jumeau=True)),
        "sans jumeau": Environnement(vox, materiaux.carte_pertes(vox, categories, avec_jumeau=False)),
    }
    reel = environnements["avec jumeau"]

    resultats = []
    for mu in parametres.MUS:
        for nom, env in environnements.items():
            debut = time.process_time()

            rng = np.random.default_rng(parametres.GRAINE)
            algo = PrepNsga(env, vox["positions_autorisees"], mu, rng)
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

            resultats.append({
                "scenario": f"{nom}, mu={mu}",
                "temps_cpu_s": round(time.process_time() - debut, 1),
                "front": front,
            })

    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(pareto(resultats, n_it), f, ensure_ascii=False, indent=2)
    return resultats, materiaux.repartition(vox, categories)


#pareto.json : le schéma décrit UN objet (scenario, parametres_algo, front). On y met les 4 scénarios :
#chaque point du front porte son "scenario", et le temps de chaque scénario est donné à part.
def pareto(resultats, n_it):
    return {
        "scenario": ", ".join(r["scenario"] for r in resultats),
        "parametres_algo": parametres_algo(n_it),
        "temps_cpu_s": round(sum(r["temps_cpu_s"] for r in resultats), 1),
        "temps_cpu_s_par_scenario": {r["scenario"]: r["temps_cpu_s"] for r in resultats},
        "front": [point for r in resultats for point in r["front"]],
    }


#Front de Pareto final, trié par nombre d'appareils (jugé dans l'environnement de l'optimisation)
def front_final(algo, population):
    objectifs = [(len(ind), algo.f_obj(ind)) for ind in population]
    front = premier_front(objectifs, range(len(population)))
    return sorted((population[i] for i in front), key=len)


#Paramètres recopiés dans pareto.json, pour qu'un lecteur puisse refaire le calcul
def parametres_algo(n_it):
    p = parametres
    return {
        "technologie": "WiFi 2,4 GHz", "PL0_dB": p.PL0, "pertes_dB_par_cm": p.PERTE_MATERIAU,
        "E_TX_dBm": p.E_TX, "S_RX_dBm": p.S_RX, "alpha": p.ALPHA, "beta": p.BETA, "mu": list(p.MUS),
        "N_it": n_it, "N_pop": p.N_POP, "N_mu": p.N_MU, "gamma_m": p.GAMMA, "N_max": p.N_MAX,
        "X_sigma": "omis (perte moyenne)", "graine": p.GRAINE,
    }
