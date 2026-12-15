"""M5.1 – Mise à jour dynamique du graphe pendant l'incendie (algorithme 1 de [Pang], § 4.2.2 et 4.3).

Les observations du scénario sont déjà dans le graphe (M2.3, en SOSA). Comme chez Pang, on les relit
dans le graphe, instant par instant, et on applique ses règles :
  - alarme   : obscurcissement > 0,0328 /m -> ssi:alarmTime sur l'espace (§ 4.2.2) ;
  - danger   : température > 60 °C ou CO > 1 000 ppm -> l'espace passe à ssi:Dangerous (§ 4.3) ;
  - personnes : le comptage des caméras met à jour ssi:peopleCount (hasPeopleValue chez Pang).

Écart voulu à Pang : les distances d'évacuation ne sont PAS portées à 1 000 m. Le danger reste un état
de l'espace, et c'est la forme F8 qui interdit d'y faire passer une route (M5.3).
Un espace dangereux le reste : Pang ne prévoit pas de retour à Normal, et une baisse de température
ne rend pas praticable un espace qui a brûlé.

M5.3 : les routes d'évacuation (ssi:EvacuationRoute) et la garde symbolique F8, qui refuse toute route
passant par un espace Dangerous.
"""
from rdflib import RDF, XSD, Literal

from . import validation
from .vocabulaire import EX, SOSA, SSI, iri, nouveau_graphe

# Seuils de l'énoncé, repris de Pang (§ 4.2.2 et tableau 3), dans les unités du scénario
SEUIL_FUMEE = 0.0328        # 1/m
SEUIL_TEMPERATURE = 60      # degC
SEUIL_CO = 1000             # ppm

OBSERVATIONS = """
SELECT ?instant ?espace ?propriete ?valeur WHERE {
    ?obs a sosa:Observation ;
         sosa:resultTime ?instant ;
         sosa:hasFeatureOfInterest ?espace ;
         sosa:observedProperty ?propriete ;
         sosa:hasSimpleResult ?valeur .
}"""


#Observations du graphe regroupées par instant, dans l'ordre du temps : [(instant, [(espace, propriété, valeur)])]
def observations_par_instant(g):
    instants = {}
    for instant, espace, propriete, valeur in g.query(OBSERVATIONS, initNs={"sosa": SOSA}):
        instants.setdefault(instant, []).append((espace, propriete, float(valeur)))
    return sorted(instants.items(), key=lambda item: item[0].toPython())


#Règles de Pang sur les observations d'un instant : espaces en alarme, espaces dangereux, personnes par espace
def evaluer(observations):
    alarme, danger, personnes = set(), set(), {}
    for espace, propriete, valeur in observations:
        if propriete == SSI.SmokeObscuration and valeur > SEUIL_FUMEE:
            alarme.add(espace)
        elif propriete == SSI.Temperature and valeur > SEUIL_TEMPERATURE:
            danger.add(espace)
        elif propriete == SSI.COConcentration and valeur > SEUIL_CO:
            danger.add(espace)
        elif propriete == SSI.Occupancy:
            personnes[espace] = int(valeur)
    return alarme, danger, personnes


#Rejoue le scénario pas à pas et met le graphe à jour (il garde l'état du dernier instant).
#Retourne un état par instant, avec les GlobalId des espaces :
#  {"t_s", "horodatage", "alarme": [...], "dangereux": [...], "personnes": {globalId: n}}
#alarme et dangereux sont cumulés depuis le début ; personnes est le dernier comptage connu.
def rejouer(g):
    global_id = {espace: str(gid) for espace, gid in g.subject_objects(SSI.ifcGlobalId)}
    instants = observations_par_instant(g)
    if not instants:
        return []
    debut = instants[0][0].toPython()
    alarme, dangereux, personnes = set(), set(), {}
    etats = []

    for instant, observations in instants:
        nouvelle_alarme, danger, comptage = evaluer(observations)

        for espace in nouvelle_alarme - alarme:
            g.add((espace, SSI.alarmTime, instant))
        for espace in danger - dangereux:
            g.set((espace, SSI.hasStatus, SSI.Dangerous))
            g.set((espace, SSI.statusTime, instant))
        for espace, n in comptage.items():
            g.set((espace, SSI.peopleCount, Literal(n, datatype=XSD.integer)))

        alarme |= nouvelle_alarme
        dangereux |= danger
        personnes.update(comptage)
        etats.append({
            "t_s": int((instant.toPython() - debut).total_seconds()),
            "horodatage": str(instant),
            "alarme": sorted(global_id[e] for e in alarme),
            "dangereux": sorted(global_id[e] for e in dangereux),
            "personnes": {global_id[e]: n for e, n in personnes.items()},
        })
    return etats


# ---------- M5.3 : routes d'évacuation et garde F8 ----------

#Écrit une route d'évacuation, comme ex:route1 dans ontologie/exemple_minimal.ttl : pour quel espace
#(le départ), par quels espaces, vers quelle sortie, à quel instant (horodatage ISO du rejeu).
def ajouter_route(g, noeud, espaces, sortie, horodatage):
    g.add((noeud, RDF.type, SSI.EvacuationRoute))
    g.add((noeud, SSI.routeFor, iri("Espace", espaces[0])))
    for espace in espaces[1:]:
        g.add((noeud, SSI.passesThrough, iri("Espace", espace)))
    g.add((noeud, SSI.routeTo, iri("Porte", sortie)))
    g.add((noeud, SSI.validAt, Literal(horodatage, datatype=XSD.dateTime)))


#Garde symbolique : les routes candidates que la forme F8 refuse, dans l'état du bâtiment à un instant.
#routes : {clé: (espaces, sortie)} ; dangereux : GlobalId des espaces Dangerous à cet instant.
#On valide un petit graphe (états de l'instant + routes) et non kg, qui ne garde que l'état du dernier instant.
#Ses types (route, sortie) sont tous écrits : l'inférence RDFS, coûteuse à chaque pas, est inutile.
def refusees_par_f8(routes, dangereux, horodatage):
    g = nouveau_graphe()
    for gid in dangereux:
        g.add((iri("Espace", gid), SSI.hasStatus, SSI.Dangerous))
    noeuds = {}
    for cle, (espaces, sortie) in routes.items():
        noeud = EX[f"RouteCandidate_{len(noeuds)}"]
        noeuds[noeud] = cle
        g.add((iri("Porte", sortie), RDF.type, SSI.Exit))
        ajouter_route(g, noeud, espaces, sortie, horodatage)
    _, liste = validation.resultats(g, inference="none")
    return {noeuds[n] for n, message in liste if n in noeuds and message.startswith("F8")}
