"""devices.json (schemas/devices.schema.json) : caméras (M4.1), détecteurs et déclencheurs manuels (M4.2),
relais du réseau SSI (M4.3)."""
import json
from pathlib import Path


#Équipements du M4.1 et du M4.2 au format devices.json. cameras : résultat de cameras.run ;
#detection : résultat de detection.run
def equipements(cameras, detection):
    liste = []
    for n, c in enumerate(cameras["cameras"]):
        liste.append({
            "id": f"CAM-{n + 1:03d}",
            "type": "Camera",
            "espace_globalId": c["espace_globalId"],
            **coordonnees(c["position_m"]),
            "orientation_deg": c["orientation_deg"],
            "inclinaison_deg": c["inclinaison_deg"],
        })
    for n, d in enumerate(detection["detecteurs"]):
        liste.append({
            "id": f"DF-{n + 1:03d}",
            "type": "SmokeDetector",
            "espace_globalId": d["espace_globalId"],
            **coordonnees(d["position_m"]),
            "zone_detection": d["zone"],
        })
    for n, d in enumerate(detection["declencheurs"]):
        liste.append({
            "id": f"DM-{n + 1:03d}",
            "type": "ManualCallPoint",
            "espace_globalId": d["espace_globalId"],
            **coordonnees(d["position_m"]),
            "zone_detection": d["zone"],
            "sortie_servie_globalId": d["sortie_globalId"],
        })
    return liste


#Relais du réseau SSI (résultat de reseau_ssi.run) au format devices.json
def relais(reseau):
    return [{
        "id": f"RL-{n + 1:03d}",
        "type": "IoTNode",
        "espace_globalId": r["espace_globalId"],
        **coordonnees(r["position_m"]),
    } for n, r in enumerate(reseau["relais"])]


#Écrit devices.json et le renvoie. temps_s : temps de calcul de tout le déploiement
def ecrire(liste, temps_s, chemin_parametres, fichier):
    devices = {
        "parametres": Path(chemin_parametres).name,
        "objectif": {
            "valeur": len(liste),   # nombre total d'équipements posés
            "statut_solveur": "glouton + suppression des redondances",
            "temps_s": round(temps_s, 2),
            "mode": "3D",
        },
        "equipements": liste,
    }
    with open(fichier, "w", encoding="utf-8") as f:
        json.dump(devices, f, indent=2, ensure_ascii=False)
    return devices


def coordonnees(position):
    return {"x": position[0], "y": position[1], "z": position[2]}
