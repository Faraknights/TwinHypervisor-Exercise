"""python -m twin.geometry maquette.ifc [geometry.json] : écrit geometry.json pour une maquette."""
import sys

import ifcopenshell

from twin.geometry import run

if len(sys.argv) < 2:
    sys.exit("Usage : python -m twin.geometry maquette.ifc [geometry.json]")
geometry = run(ifcopenshell.open(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "geometry.json")
print(f"{len(geometry['espaces'])} espaces, {len(geometry['liaisons'])} liaisons, {len(geometry['anomalies'])} anomalies")
