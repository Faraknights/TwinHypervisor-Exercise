"""Distance d'évacuation de Pang (§4.1.3, Fig. 4)."""
from shapely.geometry import LineString, Point


#Distance du point le plus défavorable de l'espace jusqu'au point de passage, en contournant les murs.
#On ne regarde que les coins du contour : le plus court chemin dans un polygone passe par ses coins.
def distance_evacuation(contour, passage):
    bord = contour.exterior
    porte = bord.interpolate(bord.project(passage))

    points = [Point(c) for c in bord.coords[:-1]] + [porte]
    interieur = contour.buffer(1e-6)   # pour qu'un segment le long d'un mur compte comme intérieur

    def visible(p, q):
        return interieur.covers(LineString([p, q]))

    # Dijkstra depuis la porte (dernier point) vers tous les coins
    dist = [float("inf")] * len(points)
    dist[-1] = 0.0
    restants = set(range(len(points)))
    while restants:
        i = min(restants, key=lambda k: dist[k])
        restants.remove(i)
        for j in restants:
            if visible(points[i], points[j]):
                dist[j] = min(dist[j], dist[i] + points[i].distance(points[j]))

    return round(max(dist[:-1]), 3)
