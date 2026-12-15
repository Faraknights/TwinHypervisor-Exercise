"""PREP-NSGA (IWCMC, algorithme 1) : NSGA-II dont la population part des positions autorisées A_i.

Un individu est un déploiement : un tuple trié de numéros de positions autorisées.
Objectifs : minimiser F_cost = nombre d'appareils, maximiser F_obj. Contrainte : Gamma >= mu.
"""
import time

import numpy as np

from twin.iwcmc import connexite, score
from twin.iwcmc.parametres import GAMMA, N_IT, N_MAX, N_MU, N_POP, TEMPS_MAX_S


class PrepNsga:

    def __init__(self, env, positions_par_etage, mu, rng):
        self.env = env
        self.mu = mu
        self.rng = rng

        # Toutes les positions de A à la suite, avec la liste des numéros de chaque étage (A_i)
        self.positions = [p for positions in positions_par_etage.values() for p in positions]
        self.etages = []
        debut = 0
        for positions in positions_par_etage.values():
            if positions:
                self.etages.append(list(range(debut, debut + len(positions))))
            debut += len(positions)

        # Pour la mutation "déplacer" : positions du même étage à moins de GAMMA à l'horizontale
        self.proches = {}
        for etage in self.etages:
            xy = np.array([self.positions[n][:2] for n in etage])
            for a, n in enumerate(etage):
                distances = np.linalg.norm(xy - xy[a], axis=1)
                self.proches[n] = [etage[b] for b in np.flatnonzero(distances <= GAMMA) if b != a]

        # Scores et validités déjà calculés
        self.scores = {}
        self.valides = {}

        # Limite de temps : fin (horloge) au-delà de laquelle on s'arrête, itérations faites
        self.fin = None
        self.iterations_faites = 0

    #Coordonnées [x, y, z] des appareils d'un individu
    def coordonnees(self, individu):
        return [self.positions[n] for n in individu]

    #F_obj de l'individu, calculé une seule fois
    def f_obj(self, individu):
        if individu not in self.scores:
            self.scores[individu] = score.f_obj(self.env, self.coordonnees(individu))
        return self.scores[individu]

    #L'individu respecte-t-il la mu-connexité ? (calculé une seule fois)
    def est_valide(self, individu):
        if individu not in self.valides:
            self.valides[individu] = connexite.respecte(self.env, self.coordonnees(individu), self.mu)
        return self.valides[individu]

    #Le temps alloué est-il écoulé ?
    def temps_ecoule(self):
        return time.perf_counter() > self.fin

    #Algorithme 1, arrêté au bout de temps_max secondes même si les n_it itérations ne sont pas finies.
    #Le temps est vérifié avant chaque mutation, pas seulement à chaque itération : sur un grand bâtiment,
    #avec mu > 0, une seule itération (n_mu vérifications de connexité) peut durer plusieurs minutes.
    def lancer(self, n_it=N_IT, n_pop=N_POP, n_mu=N_MU, temps_max=TEMPS_MAX_S):
        self.fin = time.perf_counter() + temps_max
        self.iterations_faites = 0
        population = self.population_initiale(n_pop)
        if not population:
            return []

        for _ in range(n_it):
            if self.temps_ecoule():
                break
            self.iterations_faites += 1
            for _ in range(n_mu):
                if self.temps_ecoule():
                    break   # dernière itération incomplète : on garde les enfants déjà produits
                parent = population[self.rng.integers(len(population))]
                enfant = self.muter(parent)
                # Les individus qui ne respectent pas la contrainte sont écartés
                if enfant is not None and enfant not in population and self.est_valide(enfant):
                    # Score calculé tout de suite, sous le contrôle du temps : sinon garder_les_meilleurs
                    # calculerait ensuite les scores de tous les enfants d'un coup, sans pouvoir s'arrêter
                    self.f_obj(enfant)
                    population.append(enfant)
            population = self.garder_les_meilleurs(population, n_pop)

        return population

    #Ligne 1 : chaque individu prend ses appareils à tour de rôle dans chaque étage A_i
    def population_initiale(self, n_pop):
        population = []
        for _ in range(100 * n_pop):
            if len(population) == n_pop or self.temps_ecoule():
                break
            # Avec mu > 0, il faut au moins mu + 1 appareils pour que chacun ait mu voisins
            taille = self.rng.integers(self.mu + 1, N_MAX + 1)
            individu = {self.rng.choice(self.etages[k % len(self.etages)]) for k in range(taille)}
            individu = tuple(sorted(int(n) for n in individu))
            if individu not in population and self.est_valide(individu):
                self.f_obj(individu)   # même raison que dans lancer : score sous le contrôle du temps
                population.append(individu)
        return population

    #Une des trois mutations, tirée au hasard ; None si elle est impossible
    def muter(self, individu):
        enfant = list(individu)
        mutation = self.rng.integers(3)

        if mutation == 0:
            # Déplacer un appareil dans un cercle de rayon GAMMA
            k = self.rng.integers(len(enfant))
            proches = self.proches[enfant[k]]
            if not proches:
                return None
            enfant[k] = proches[self.rng.integers(len(proches))]
        elif mutation == 1:
            # Retirer un appareil
            if len(enfant) == 1:
                return None
            enfant.pop(self.rng.integers(len(enfant)))
        else:
            # Ajouter un appareil n'importe où dans A
            if len(enfant) == N_MAX:
                return None
            enfant.append(int(self.rng.integers(len(self.positions))))

        enfant = tuple(sorted(set(enfant)))
        return enfant if enfant != individu else None

    #Lignes 9 à 11 : classement par fronts de Pareto puis distance de foule (NSGA-II)
    def garder_les_meilleurs(self, population, n_pop):
        objectifs = [(len(ind), self.f_obj(ind)) for ind in population]
        gardes = []
        for front in fronts_pareto(objectifs):
            if len(gardes) + len(front) > n_pop:
                # Le dernier front ne rentre pas en entier : on garde les plus isolés (diversité)
                distances = distance_de_foule([objectifs[i] for i in front])
                front = [front[i] for i in sorted(range(len(front)), key=lambda i: -distances[i])]
            gardes += front[:n_pop - len(gardes)]
            if len(gardes) == n_pop:
                break
        return [population[i] for i in gardes]


#Découpe en fronts successifs : le front 1 n'est dominé par personne, le front 2 seulement par le front 1, etc.
def fronts_pareto(objectifs):
    restants = list(range(len(objectifs)))
    fronts = []
    while restants:
        front = premier_front(objectifs, restants)
        fronts.append(front)
        restants = [i for i in restants if i not in front]
    return fronts

#Individus non dominés parmi `indices`, pour les objectifs (n appareils à minimiser, F_obj à maximiser)
def premier_front(objectifs, indices):
    # Par nombre d'appareils croissant : un individu est non dominé s'il fait mieux que tous ceux
    # qui ont moins d'appareils (ou autant d'appareils, déjà vus car mieux classés)
    front = []
    meilleur = -np.inf
    for i in sorted(indices, key=lambda i: (objectifs[i][0], -objectifs[i][1])):
        if objectifs[i][1] > meilleur:
            front.append(i)
            meilleur = objectifs[i][1]
    return front

#Distance de foule de NSGA-II : plus un point est isolé de ses voisins sur le front, plus il est précieux
def distance_de_foule(objectifs):
    n = len(objectifs)
    distances = [0.0] * n
    for o in range(2):   # objectif 0 = nombre d'appareils, objectif 1 = F_obj
        ordre = sorted(range(n), key=lambda i: objectifs[i][o])
        plus_petit, plus_grand = objectifs[ordre[0]][o], objectifs[ordre[-1]][o]

        # Les deux bouts du front sont toujours gardés
        distances[ordre[0]] = distances[ordre[-1]] = float("inf")
        if plus_grand == plus_petit:
            continue

        # Pour les autres : écart entre le voisin d'avant et celui d'après, ramené à l'étendue
        for rang in range(1, n - 1):
            avant = objectifs[ordre[rang - 1]][o]
            apres = objectifs[ordre[rang + 1]][o]
            distances[ordre[rang]] += (apres - avant) / (plus_grand - plus_petit)
    return distances
