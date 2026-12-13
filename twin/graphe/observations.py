"""M2.3 – Capteurs du scénario (observations.csv) et leurs observations, en SOSA ; état initial des espaces."""
import csv

from rdflib import RDF, XSD, Literal

from .vocabulaire import BOT, EX, SAREF, SOSA, SSI, SSN, decimal, iri

# Type de capteur dans observations.csv -> (classe dans ontology.ttl, propriété observée du socle).
# Ce sont des capteurs IoT, pas des équipements SSI : s'ils étaient des ssi:Detector,
# les formes F3 et F6 les compteraient comme le déploiement SSI.
CAPTEURS = {
    "SmokeAlarm":        (SSI.SmokeSensor,       SSI.SmokeObscuration),
    "TemperatureSensor": (SSI.TemperatureSensor, SSI.Temperature),
    "COSensor":          (SSI.COSensor,          SSI.COConcentration),
    "Camera":            (SSI.OccupancyCamera,   SSI.Occupancy),
}


def lire(chemin_observations):
    with open(chemin_observations, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ajouter_capteur(g, ligne, niveau_gid):
    classe, propriete = CAPTEURS[ligne["type"]]
    capteur, espace = EX[ligne["capteur"]], iri("Espace", ligne["espace_globalId"])
    g.add((capteur, RDF.type, classe))
    g.add((capteur, SSI.isLocatedIn, espace))
    g.add((espace, BOT.containsElement, capteur))
    if niveau_gid:
        g.add((capteur, SSI.onStorey, iri("Niveau", niveau_gid)))
    g.add((capteur, SOSA.observes, propriete))            # ce qu'il mesure, en SOSA...
    g.add((capteur, SAREF.measuresProperty, propriete))   # ... et en SAREF
    g.add((espace, SSN.hasProperty, propriete))           # SSN : l'espace « a » cette propriété
    return capteur, propriete


def ajouter_observation(g, ligne, capteur, propriete):
    obs = EX[f"Obs_{ligne['capteur']}_{ligne['t_s']}"]
    g.add((obs, RDF.type, SOSA.Observation))
    g.add((obs, SOSA.madeBySensor, capteur))
    g.add((capteur, SOSA.madeObservation, obs))
    g.add((obs, SOSA.observedProperty, propriete))
    g.add((obs, SOSA.hasFeatureOfInterest, iri("Espace", ligne["espace_globalId"])))
    g.add((obs, SOSA.hasSimpleResult, decimal(ligne["valeur"])))
    g.add((obs, SOSA.resultTime, Literal(ligne["horodatage"], datatype=XSD.dateTime)))
    g.add((obs, SSI.unit, Literal(ligne["unite"])))


def ajouter_observations(g, geo, lignes):
    """Retourne le nombre d'observations écrites et les espaces du CSV absents de geometry.json."""
    niveau_espace = {e["globalId"]: e["niveau_globalId"] for e in geo["espaces"]}
    nb, inconnus = 0, set()
    for ligne in lignes:
        if ligne["type"] not in CAPTEURS:
            continue
        if ligne["espace_globalId"] not in niveau_espace:
            # Sinon on créerait un espace fantôme, sans niveau
            inconnus.add(ligne["espace_globalId"])
            continue
        capteur, propriete = ajouter_capteur(g, ligne, niveau_espace[ligne["espace_globalId"]])
        ajouter_observation(g, ligne, capteur, propriete)
        nb += 1
    return nb, sorted(inconnus)


def ajouter_etat_initial(g, geo, lignes):
    """Initialisation de l'algorithme 1 de Pang (mis à jour pas à pas en M5) : tous les espaces sont
    Normal au premier instant ; nombre de personnes = premier comptage des caméras."""
    if not lignes:
        return
    t0 = min(int(l["t_s"]) for l in lignes)
    premieres = [l for l in lignes if int(l["t_s"]) == t0]
    instant = premieres[0]["horodatage"]
    personnes = {l["espace_globalId"]: int(float(l["valeur"])) for l in premieres if l["type"] == "Camera"}

    for espace in geo["espaces"]:
        e = iri("Espace", espace["globalId"])
        g.add((e, SSI.hasStatus, SSI.Normal))
        g.add((e, SSI.statusTime, Literal(instant, datatype=XSD.dateTime)))
        if espace["globalId"] in personnes:
            g.add((e, SSI.peopleCount, Literal(personnes[espace["globalId"]], datatype=XSD.integer)))
