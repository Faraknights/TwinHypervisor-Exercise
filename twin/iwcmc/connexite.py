"""Contrainte de mu-connexité (IWCMC, section IV.B).

Deux appareils sont voisins si chacun reçoit l'autre (E_TX - PL > S_RX dans les deux sens).
Gamma = nombre minimal de liaisons à couper pour séparer le réseau en deux. On veut Gamma >= mu.
"""
import networkx as nx

from twin.iwcmc.parametres import E_TX, S_RX


#Graphe des liaisons : un nœud par appareil, une arête quand les deux appareils s'entendent
def graphe_liaisons(env, positions):
    voxels = [env.voxel_de(p) for p in positions]

    # Le signal émis par a arrive-t-il chez b au-dessus de la sensibilité ?
    def entend(a, b):
        return E_TX - env.perte_trajet(positions[a])[voxels[b]] > S_RX

    graphe = nx.Graph()
    graphe.add_nodes_from(range(len(positions)))
    for a in range(len(positions)):
        for b in range(a + 1, len(positions)):
            # Les liaisons à sens unique sont retirées
            if entend(a, b) and entend(b, a):
                graphe.add_edge(a, b)
    return graphe


#Gamma(G) : connexité en arêtes du graphe (0 s'il a un seul appareil ou s'il est déjà coupé)
def connectivite(graphe):
    if graphe.number_of_nodes() < 2:
        return 0
    return nx.edge_connectivity(graphe)


#Le déploiement respecte-t-il Gamma >= mu ?
def respecte(env, positions, mu):
    if mu == 0:
        return True
    graphe = graphe_liaisons(env, positions)
    # Test rapide : couper les liaisons de l'appareil le moins relié suffit à l'isoler
    if min(degre for _, degre in graphe.degree) < mu:
        return False
    return connectivite(graphe) >= mu
