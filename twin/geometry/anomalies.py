"""Incohérences de la maquette, écrites dans geometry.json avec le traitement appliqué."""
from twin.geometry.ifc import IFCType, altitude, niveau_element


#Une anomalie : l'élément concerné, ce qui ne va pas, et ce qu'on en a fait
def anomalie(globalid, description, traitement):
    return {"element_globalId": globalid, "description": description, "traitement": traitement}


#Deux espaces portent le même nom (le nom sert aux humains et aux réponses de l'agent,
#l'identification se fait par GlobalId)
def homonymes(espaces):
    par_nom = {}
    for e in espaces:
        par_nom.setdefault(e["nom"], []).append(e)

    anomalies = []
    for nom, memes_noms in par_nom.items():
        for e in memes_noms[1:]:
            anomalies.append(anomalie(
                e["globalId"],
                f"Le nom d'espace {nom} est porté par {len(memes_noms)} espaces "
                f"({', '.join(h['type'] or '?' for h in memes_noms)}).",
                "Nom conservé tel quel ; les espaces sont identifiés par leur GlobalId "
                "dans geometry.json et dans le graphe."))
    return anomalies


#Escalier rattaché à un niveau incompatible avec sa géométrie
def escaliers_mal_rattaches(m, niveaux_ifc, echelle):
    anomalies = []
    for escalier in m.by_type(IFCType.STAIR):
        retenu, declare, z_bas = niveau_element(escalier, niveaux_ifc, echelle)
        if declare is not None and retenu is not None and retenu != declare:
            anomalies.append(anomalie(
                escalier.GlobalId,
                f"L'escalier {escalier.Name} est rattaché au niveau {declare.Name} "
                f"({altitude(declare, echelle):.2f} m) mais sa géométrie commence à {z_bas:.2f} m.",
                f"Niveau déduit de la géométrie : {retenu.Name} (utilisé dans le graphe)."))
    return anomalies
