"""Paramètres de l'article IWCMC 2024 (Chambon et al.) : tableau I (WiFi 2,4 GHz) et tableau II."""

# --- Tableau I, colonne WiFi 2,4 GHz ---
PL0 = 37.15            # perte de trajet à 1 m [dB]
SIGMA = 3.26           # écart-type du terme aléatoire X_sigma [dB] (non utilisé, voir propagation.py)

# Perte de pénétration de chaque catégorie de matériau.
# Le tableau I écrit [dB/m] ; on l'applique par CENTIMÈTRE d'obstacle traversé (voir CM_PAR_M).
PERTE_MATERIAU = {
    "porte_bois": 0.23,
    "placo": 0.32,
    "mur_beton": 0.18,
    "mur_porteur": 0.22,
}
PLUS_ABSORBANT = max(PERTE_MATERIAU, key=PERTE_MATERIAU.get)   # "placo" à 2,4 GHz

# --- Tableau II ---
E_TX = 20.0            # puissance d'émission [dBm]
S_RX = -65.0           # sensibilité [dBm]
ALPHA, BETA = 1.0, 1.0 # poids du score de couverture
MUS = (0, 3)           # contrainte de mu-connexité
N_IT = 300             # nombre d'itérations
N_POP = 40             # taille de la population
N_MU = 160             # individus mutés par itération
GAMMA = 2.0            # rayon de déplacement d'un objet [m]

# --- Nos choix (absents de l'article) ---
# Unité : lu au pied de la lettre (dB par mètre), un mur de 10 cm coûte 0,03 dB et un seul appareil
# couvre 100 % du Duplex, ce qui contredit la figure 4b (~30 % pour 1 appareil). En dB par cm, on
# retrouve l'ordre de grandeur de la figure 4b.
CM_PAR_M = 100
N_MAX = 10             # nombre maximal d'appareils (les figures 4 et 5 s'arrêtent à 10)
PAS_RAYON = 0.1        # pas d'échantillonnage le long d'un rayon [m] (< plus petite arête de voxel)
GRAINE = 0             # graine aléatoire : les résultats doivent pouvoir être recalculés
TEMPS_MAX_S = 180      # temps réel maximal d'un scénario de PREP-NSGA [s] (chaîne lancée en direct)
