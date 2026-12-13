import argparse

import ifcopenshell

from twin import geometry, graphe, voxels


def main():
    parser = argparse.ArgumentParser(description="Chaîne BIM -> SSI neuro-symbolique")
    parser.add_argument("ifc", help="maquette IFC du bâtiment")
    parser.add_argument("--parametres", default="parametres.json", help="paramètres de l'exercice")
    parser.add_argument("--observations", default="observations.csv", help="scénario d'incendie")
    parser.add_argument("--sortie", default="output", help="dossier des sorties hors schéma")
    args = parser.parse_args()

    m = ifcopenshell.open(args.ifc)

    # M1.1 - M1.2 - M1.4
    geo = geometry.run(m, "geometry.json")
    print(f"geometry.json : {len(geo['espaces'])} espaces, {len(geo['liaisons'])} liaisons, "
          f"{len(geo['anomalies'])} anomalies")

    # M1.3
    vox, grille = voxels.run(m, geo, args.sortie)
    nb_positions = sum(len(p) for p in vox["positions_autorisees"].values())
    print(f"{args.sortie}/voxels.json : grille {vox['dimensions']}, {nb_positions} positions autorisées")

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


if __name__ == "__main__":
    main()
