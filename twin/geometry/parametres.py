"""Seuils et tolérances du jumeau géométrique (longueurs en mètres, surfaces en m²)."""

# Niveaux
TOL_NIVEAU = 0.3              # écart d'altitude toléré entre un élément et le sol de son niveau

# Contour au sol d'un espace
TOL_SOL = 1e-3                # un triangle est au sol s'il est à moins de 1 mm du point le plus bas

# Occupabilité : on ne séjourne pas dans un placard ni sous un faux plafond
HAUTEUR_OCCUPABLE_MIN = 1.8
SURFACE_OCCUPABLE_MIN = 2.0

# Portes
DIST_PORTE = 0.3              # un espace est à côté d'une porte s'il est à moins de 30 cm de son centre

# Liaisons sans porte (limites VIRTUAL)
TOL_CONTACT = 0.05            # deux contours à moins de 5 cm l'un de l'autre se touchent
LARGEUR_MIN = 0.5             # longueur de contact minimale pour une ouverture

# Escaliers
RECOUVREMENT_MIN = 1.0        # surface minimale d'un espace sous l'emprise d'un escalier pour le relier
