"""Tests du M1 (geometry.json) sur le Duplex de l'exercice. Lancer avec : python -m unittest discover tests"""
import json
import unittest
from pathlib import Path

import ifcopenshell

from tests.test_iwcmc import erreurs_schema
from twin import geometry

RACINE = Path(__file__).resolve().parent.parent


class TestGeometryDuplex(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.geo = geometry.get_geometry(ifcopenshell.open(str(RACINE / "duplex_TwinHypervisor.ifc")))

    def test_conforme_au_schema(self):
        schema = json.loads((RACINE / "schemas" / "geometry.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(erreurs_schema(self.geo, schema), [])

    def test_liaisons_entre_espaces_connus(self):
        espaces = {e["globalId"] for e in self.geo["espaces"]}
        for l in self.geo["liaisons"]:
            self.assertIn(l["de"], espaces)
            self.assertIn(l["vers"], espaces)
            self.assertGreater(l["distance_de_vers_m"], 0)
            self.assertGreater(l["distance_vers_de_m"], 0)

    def test_anomalies_trouvees_par_comparaison_avec_le_duplex_d_origine(self):
        # Différences entre le Duplex du kit et l'original WBDG : escalier B rattaché à Roof, B203 renommé B202
        descriptions = " ".join(a["description"] for a in self.geo["anomalies"])
        self.assertIn("198878 est rattaché au niveau Roof", descriptions)
        self.assertIn("Le nom d'espace B202 est porté par 2 espaces", descriptions)
        self.assertIn("159834 n'est rattachée à aucun niveau", descriptions)


if __name__ == "__main__":
    unittest.main()
