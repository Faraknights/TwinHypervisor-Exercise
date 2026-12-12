import argparse

import ifcopenshell

from twin import geometry, voxels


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


if __name__ == "__main__":
    main()
