"""M4.3 - Connectivité du réseau SSI avec le modèle du M3 (IWCMC 2024).

Tous les équipements placés au M4.1 et au M4.2 (caméras, détecteurs, déclencheurs manuels) communiquent sans
fil, avec les paramètres radio du M3 : WiFi 2,4 GHz, modèle multi-murs selon les matériaux IFC (tableau I),
E_TX = 20 dBm, S_RX = -65 dBm. Comme au M3 :
- deux équipements sont reliés si chacun reçoit l'autre (E_TX - PL > S_RX dans les deux sens) ;
- Gamma est la connexité en arêtes du réseau : le nombre minimal de liaisons à couper pour le séparer en deux.

On veut Gamma >= mu (mu = 3 par défaut, comme dans l'article ; clé "mu_reseau_ssi" de parametres.json).
Si les équipements ne suffisent pas, on ajoute des relais (type IoTNode de devices.json) sur les positions
autorisées du M1.3, par un glouton : à chaque étape, le relais qui réduit le plus le manque de liaisons ;
puis on retire les relais devenus inutiles.
"""
import json
import time
from pathlib import Path

import networkx as nx
import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon

from twin.iwcmc import connexite
from twin.iwcmc.parametres import E_TX, S_RX
from twin.iwcmc.propagation import Environnement
from .grille import voxel_de

MU_DEFAUT = 3          # connexité exigée par défaut (mu = 3 de l'article IWCMC)
RELAIS_MAX = 30        # garde-fou : on n'ajoute jamais plus de relais que cela
RECHERCHE_AIR = 3      # voxels explorés autour d'un équipement posé dans un obstacle (plafond, dalle, porte)


#Réseau des équipements (liste au format devices.json, sans relais). Écrit dossier/reseau_ssi.json pour le
#visualiseur et renvoie un dictionnaire : mu, Gamma avant et après relais, relais ajoutés, liaisons.
#pertes : carte des pertes du M3 (materiaux.carte_pertes), calculée une fois dans main.py et partagée avec
#le M3 ; environnement : son nom ("avec jumeau" ou "sans jumeau") ; parametres : parametres.json lu.
def run(vox, geo, equipements, pertes, parametres, dossier, environnement="avec jumeau"):
    mu = parametres.get("mu_reseau_ssi", MU_DEFAUT)
    debut = time.perf_counter()
    resultat = construire_reseau(vox, geo, pertes, equipements, mu)
    resultat["environnement"] = environnement
    resultat["temps_s"] = round(time.perf_counter() - debut, 2)

    Path(dossier).mkdir(parents=True, exist_ok=True)
    with open(Path(dossier) / "reseau_ssi.json", "w", encoding="utf-8") as f:
        json.dump(resultat, f, ensure_ascii=False)
    return resultat


#Graphe des équipements, puis relais jusqu'à Gamma >= mu
def construire_reseau(vox, geo, pertes, equipements, mu):
    appareils = [position_radio(vox, pertes, [e["x"], e["y"], e["z"]]) for e in equipements]
    candidats, espaces_candidats = candidats_relais(vox, geo, pertes)

    # Environnement du M3, restreint aux voxels des équipements et des relais possibles : on n'a besoin du
    # signal que là (les ondes traversent toujours tout le bâtiment)
    zone = np.zeros(pertes.shape, dtype=bool)
    for p in appareils + candidats:
        zone[tuple(voxel_de(vox, p))] = True
    env = Environnement(vox, pertes, zone)

    graphe = connexite.graphe_liaisons(env, appareils)
    gamma_initial = connexite.connectivite(graphe)
    relais = ajouter_relais(env, graphe, appareils, candidats, mu)

    positions = appareils + [candidats[c] for c in relais]
    graphe = connexite.graphe_liaisons(env, positions)
    gamma = connexite.connectivite(graphe)
    return {
        "mu": mu,
        "gamma_initial": gamma_initial,
        "gamma": gamma,
        "respecte": gamma >= mu,
        "nb_equipements": len(equipements),
        "relais": [{"position_m": [round(float(c), 3) for c in candidats[c]],
                    "espace_globalId": espaces_candidats[c]} for c in relais],
        "positions_radio_m": [[round(float(c), 3) for c in p] for p in positions],
        "liens": [[int(a), int(b), round(marge(env, positions, a, b), 1)] for a, b in graphe.edges],
        "degres": [int(d) for _, d in sorted(graphe.degree)],
    }


#Marge de la liaison a <-> b [dB] : de combien le plus faible des deux sens dépasse la sensibilité
def marge(env, positions, a, b):
    va, vb = env.voxel_de(positions[a]), env.voxel_de(positions[b])
    pire = max(env.perte_trajet(positions[a])[vb], env.perte_trajet(positions[b])[va])
    return E_TX - pire - S_RX


#Position d'émission d'un équipement : sa position s'il est dans un voxel d'air ; sinon (détecteur contre la
#dalle, déclencheur dont le voxel de 50 cm touche la porte), le centre du voxel d'air le plus proche, cherché
#jusqu'à RECHERCHE_AIR voxels autour
def position_radio(vox, pertes, position):
    centre = voxel_de(vox, position)
    if pertes[tuple(centre)] == 0:
        return [float(c) for c in position]
    d = np.arange(-RECHERCHE_AIR, RECHERCHE_AIR + 1)
    voisins = centre + np.stack(np.meshgrid(d, d, d, indexing="ij"), axis=-1).reshape(-1, 3)
    voisins = voisins[np.all((voisins >= 0) & (voisins < np.array(pertes.shape)), axis=1)]
    voisins = voisins[pertes[voisins[:, 0], voisins[:, 1], voisins[:, 2]] == 0]
    if len(voisins) == 0:
        raise ValueError(f"aucun voxel d'air à moins de {RECHERCHE_AIR} voxels de l'équipement en {position}")
    centres = np.array(vox["origine_m"]) + (voisins + 0.5) * np.array(vox["taille_voxel_m"])
    return [float(c) for c in centres[np.argmin(np.linalg.norm(centres - np.array(position), axis=1))]]


#Relais possibles : les positions autorisées (M1.3) dans l'air et dans un espace, avec l'espace qui les contient
def candidats_relais(vox, geo, pertes):
    noms_niveaux = {n.get("nom"): n["globalId"] for n in geo["niveaux"]}
    candidats, espaces = [], []
    for nom, liste in vox["positions_autorisees"].items():
        if not liste:
            continue
        positions = np.array(liste, dtype=float)
        espace_de = np.full(len(positions), None, dtype=object)
        for e in geo["espaces"]:
            if e["niveau_globalId"] != noms_niveaux.get(nom) or len(e["polygone_xy"]) < 3:
                continue
            dedans = contains_xy(Polygon(e["polygone_xy"]).buffer(0), positions[:, 0], positions[:, 1])
            espace_de[dedans & (espace_de == None)] = e["globalId"]  # noqa: E711 (comparaison élément par élément)
        for p, espace in zip(positions, espace_de):
            if espace is not None and pertes[tuple(voxel_de(vox, p))] == 0:
                candidats.append([float(c) for c in p])
                espaces.append(espace)
    return candidats, espaces


#Glouton : ajoute des relais jusqu'à Gamma >= mu ; renvoie les numéros des candidats retenus
def ajouter_relais(env, graphe, appareils, candidats, mu):
    if mu == 0 or connexite.connectivite(graphe) >= mu or not candidats:
        return []
    graphe = graphe.copy()
    choisis = []

    # Liaisons possibles entre chaque relais candidat et chaque nœud (équipement ou autre candidat)
    tous = appareils + candidats
    voxels = [env.voxel_de(p) for p in tous]

    def entend(a, b):
        return E_TX - env.perte_trajet(tous[a])[voxels[b]] > S_RX

    def voisins(c, liste_noeuds):
        n = len(appareils) + c
        return [x for x in liste_noeuds if entend(n, x) and entend(x, n)]

    while connexite.connectivite(graphe) < mu and len(choisis) < RELAIS_MAX:
        presents = list(range(len(appareils))) + [len(appareils) + c for c in choisis]
        actuel = manque(graphe, mu)
        meilleur, meilleur_score = None, actuel
        for c in range(len(candidats)):
            if c in choisis:
                continue
            v = voisins(c, presents)
            if not v:
                continue
            essai = graphe.copy()
            essai.add_edges_from((len(appareils) + c, x) for x in v)
            score = manque(essai, mu)
            if score < meilleur_score:
                meilleur, meilleur_score = c, score
        if meilleur is None:
            break   # aucun relais n'améliore le réseau : on garde ce qu'on a
        choisis.append(meilleur)
        graphe.add_edges_from((len(appareils) + meilleur, x) for x in voisins(meilleur, presents))

    # Retrait des relais devenus inutiles (en commençant par les derniers ajoutés)
    for c in reversed(list(choisis)):
        essai = graphe.copy()
        essai.remove_node(len(appareils) + c)
        if connexite.connectivite(essai) >= mu:
            graphe = essai
            choisis.remove(c)
    return choisis


#Manque de liaisons d'un réseau, à minimiser (ordre lexicographique) :
#1. le nombre de morceaux du réseau ; 2. les liaisons qui manquent aux nœuds de degré < mu ;
#3. -Gamma (à morceaux et degrés égaux, on préfère le réseau le plus robuste)
def manque(graphe, mu):
    morceaux = nx.number_connected_components(graphe)
    deficit = sum(max(0, mu - d) for _, d in graphe.degree)
    gamma = connexite.connectivite(graphe) if morceaux == 1 and deficit == 0 else 0
    return (morceaux, deficit, -gamma)
