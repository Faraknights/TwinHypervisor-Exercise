"""M4 - Déploiement SSI sur le bâtiment.

    chemins_evacuation  voxels des chemins d'évacuation, que les caméras doivent voir
    cameras             M4.1 caméras, modèle de [PIMRC] en 3D (couverture et full-view)
    detection           M4.2 détecteurs automatiques, déclencheurs manuels, zones de détection
    reseau              M4.3 connectivité du réseau avec le modèle du M3, relais si besoin
    devices             M4.4 devices.json (l'écriture dans le graphe est dans twin/graphe/deploiement.py)
    grille              outils communs sur la grille de voxels
    recouvrement        recouvrement d'ensembles glouton (caméras et détecteurs)
"""
from . import cameras, chemins_evacuation, detection, devices, reseau


#Déploiement complet. chemins : evacuation.chemins_vers_sortie ; pertes : carte des pertes radio du M3
#(materiaux.carte_pertes, avec jumeau) ; parametres : parametres.json lu, depuis chemin_parametres ;
#dossier : sorties hors schéma ; fichier_devices : devices.json.
#Renvoie les résultats de chaque étape : cellules, cameras, detection, reseau, devices.
def run(geo, vox, chemins, pertes, parametres, chemin_parametres, dossier, fichier_devices="devices.json"):
    cellules = chemins_evacuation.run(geo, vox, dossier, chemins)
    resultat_cameras = cameras.run(geo, vox, cellules, parametres, dossier)
    resultat_detection = detection.run(geo, vox, parametres)
    equipements = devices.equipements(resultat_cameras, resultat_detection)
    resultat_reseau = reseau.run(vox, geo, equipements, pertes, parametres, dossier)
    temps = resultat_cameras["temps_s"] + resultat_detection["temps_s"] + resultat_reseau["temps_s"]
    tous = devices.ecrire(equipements + devices.relais(resultat_reseau), temps, chemin_parametres, fichier_devices)
    return {"cellules": cellules, "cameras": resultat_cameras, "detection": resultat_detection,
            "reseau": resultat_reseau, "devices": tous}
