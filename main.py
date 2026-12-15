import argparse
import json

import ifcopenshell

from twin import cameras, chemins_evacuation, geometry, graphe, iwcmc, voxels


def main():
    parser = argparse.ArgumentParser(description="Chaîne BIM -> SSI neuro-symbolique")
    parser.add_argument("ifc", help="maquette IFC du bâtiment")
    parser.add_argument("--parametres", default="parametres.json", help="paramètres de l'exercice")
    parser.add_argument("--observations", default="observations.csv", help="scénario d'incendie")
    parser.add_argument("--sortie", default="output", help="dossier des sorties hors schéma")
    parser.add_argument("--iterations", type=int, default=iwcmc.parametres.N_IT,
                        help="itérations du PREP-NSGA (M3), 0 pour sauter le M3")
    args = parser.parse_args()

    m = ifcopenshell.open(args.ifc)
    with open(args.parametres, encoding="utf-8") as f:
        parametres = json.load(f)

    # M1.1 - M1.2 - M1.4
    geo = geometry.run(m, "geometry.json")
    print(f"geometry.json : {len(geo['espaces'])} espaces, {len(geo['liaisons'])} liaisons, "
          f"{len(geo['anomalies'])} anomalies")

    # M1.3
    vox, grille = voxels.run(m, geo, args.sortie, parametres["pas_grille_m"])
    nb_positions = sum(len(p) for p in vox["positions_autorisees"].values())
    print(f"{args.sortie}/voxels.json : grille {vox['dimensions']}, {nb_positions} positions autorisées")

    # M4 (préparation) - voxels des chemins d'évacuation, que les caméras devront voir
    cellules = chemins_evacuation.run(geo, vox, args.sortie)
    print(f"{args.sortie}/chemins_evacuation.json : {len(cellules)} voxels de chemin")

    # M4.1 - caméras sur les chemins d'évacuation
    deploiement = cameras.run(geo, vox, cellules, args.parametres, "devices.json", args.sortie)
    print(f"devices.json : {len(deploiement['cameras'])} caméras, voxels de chemin vus "
          f"{deploiement['couverture']:.1%}, full-view {deploiement['couverture_full_view']:.1%} "
          f"({len(deploiement['cellules_sans_full_view'])} voxels jamais vus de face), {deploiement['temps_s']} s")

    # M2.2 - M2.3
    kg, bilan = graphe.run(geo, m, args.observations, args.parametres, "kg.ttl")
    print(f"kg.ttl : {len(kg)} triplets, {bilan['escaliers']} escaliers, "
          f"{bilan['equipements_ifc']} équipements SSI lus dans l'IFC, {bilan['observations']} observations")
    if bilan["equipements_non_places"]:
        print(f"  ! {len(bilan['equipements_non_places'])} équipements IFC hors de tout espace, ignorés : "
              f"{bilan['equipements_non_places']}")
    if bilan["espaces_inconnus"]:
        print(f"  ! observations ignorées : espaces absents de la maquette {bilan['espaces_inconnus']}")

    # M2.4 - validation SHACL des formes publiques
    conforme, violations = graphe.valider(kg)
    print(f"SHACL (formes publiques) : {'conforme' if conforme else 'NON conforme'}")
    for message, nombre in violations.items():
        print(f"  - {nombre} x {message}")

    # M3 - reproduction IWCMC 2024
    if args.iterations > 0:
        scenarios, repartition = iwcmc.run(m, vox, geo, "pareto.json", args.iterations)
        print(f"pareto.json : matériaux des obstacles (part du volume) {repartition}")
        for s in scenarios:
            tailles = [f["n_equipements"] for f in s["front"]]
            plage = f"{min(tailles)} à {max(tailles)} appareils" if tailles else "aucune solution"
            limite = "" if s["iterations"] == args.iterations else f" (limite de temps : {s['iterations']} itérations)"
            print(f"  {s['scenario']} : {plage}, {s['temps_cpu_s']} s CPU{limite}")


if __name__ == "__main__":
    main()
