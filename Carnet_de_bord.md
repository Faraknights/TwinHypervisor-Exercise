# Carnet de bord – Exercice TwinHypervisor

## Matériel utilisé
Ordinateur fixe :
- Processeur : i9 14900k
- Ram : 64Go DDR5
- OS : Windows 11
- GPU : RTX5080 (même si celui-ci devrait ne pas être utilisé durant ce projet)

Ordinateur portable :
- Processeur : i7 240H
- Ram : 32Go DDR5
- OS : Windows 11
- GPU : RTX5060 (Le GPU sera totalement désactivé  durant la présentation.)


Python 3.13.5, venv
Pour l'instant la libraire IfcOpenShell 0.9.0

En LLM local je j'utilise Ollama avec le modèle Qwen3:4b

## Temps de calcul sur l'ordinateur portable
Run complet du 16/12/2026 sur l'ordinateur portable qui servira pour la présentation, avec `python main.py duplex_TwinHypervisor.ifc`, Python 3.13.14, Ollama 0.33.3.

 M1 (géométrie) - 0,8 s 
 M2 (graphe) - 1,0 s 
 M1.3 (voxels) - 0,3 s 
 M4 (chemins, caméras, détecteurs, réseau) - 1,4 s 
 M5 (rejeu et stratégies) - 2,2 s 
 M2.4 (SHACL et kg.ttl) - 3,8 s 
 M3 (IWCMC, 4 scénarios en parallèle) - 19,1 s réels, 62,1 s CPU 
 M6 questions (20 questions, 40 appels au modèle) - 150,3 s 
 M6 demandes (4 demandes, 4 appels au modèle) - 75,2 s 
 environ 4min 16s

Tests unitaires : 149 tests réussis en 1 min 59 s.

Reproduction : pareto.json identique à celui du dépôt (mêmes 34 solutions du front), ainsi que geometry.json, kg.ttl, evacuation_dynamique.jsonl, devices.json (à un temps de calcul près) et les décisions D1 à D4 de audit_log.jsonl. Seul answers.jsonl change un peu (Q02 devient juste, Q06 devient fausse) car le modèle ne répond pas exactement pareil d'une machine à l'autre, même à température 0...

## 11/12/2026 (vendredi)
11h-11h30 entretien
16h reception des fichiers et premier aperçu des fichiers
17h lecture des papier
19h30 création du github, rédaction du carnet de bord et début du M1
~21h, j'ai affiché les différents espaces du fichier IFC et l'étage dans lequel ils se trouvent. J'ai remarqué qu'il n'y avait qu'un seul escalier, or j'avais précédemment utilisé un visionneur pour voir visuellement l'environnement et j'avais repéré 2 escaliers. J'ai alors regardé plus en détail et j'ai remarqué que l'espace de LongName 'Room' a dans son PSET 'OmniClass Table 13 Category': '13-85 21 11: Stairway'. J'ai donc ajouté le document 'omniclass table 13.pdf' dans doc_utilitaire, qui me permet d'avoir la liste de chaque catégorie. Les LongName étant entrés manuellement, je ferais mieux d'aussi afficher le PSET.
24h Je m'arrête pour ce soir, j'ai commencé à réaliser la sortie de geometry.json et ai pour l'instant fait  la partie sur les niveaux et les espaces

globalement ce que j'ai appris pour l'isntant c'est surtout comment "lire" les fichiers IFC, les différentes informations importantes pour les differents types d'element et comment retrouver les informations qui nous interessent, comment récuperer la géométries des différents éléments.

## 12/12/2026 (samedi)

12h De ce que je vois le papier de Pang parle de IFC4, hors le fichier IFC que j'ai est en IFC2x3 donc là où le parametre IfcVirtualElement est obligatoire en IFC4, il ne l'est pas pour ce fichier et je me retrouve donc sans ce paramètre, or je vois que c'est ce qu'utilise Pang pour calculer les liaison OUVERTURE, je vais devoir utiliser les limites virtuelles et vérifier quel espace s'y trouve.
16h je viens de finir le calcul de distance avec djikstra, et je pense que je suis bon pour le M1.2, je commence le M1.3

20h fin du M1.3 et du fichier voxels.py, création aussi du fichier main.py et du fichier output/voxels.json. J'ai d'abord essayé geom.tree d'IfcOpenShell pour le lancer de rayons vers les plafonds, mais c'était trop lent (~25s) pour la maquette plus grosse de l'entretien, je l'ai donc refait avec numpy c'est plus rapide. Avec un visualiseur 3D, j'ai repéré des positions dans les murs et d'autres qui passaient par la trémie de l'escalier jusqu'au plafond de l'étage du dessus, que j'ai corrigées.

21h j'ai telechargé des ifc autre que j'ai trouvé sur internet et j'ai remarqué qu'ils n'avaient pas forcément de plafond et donc le code des voxel ne trouvait pas de position, j'ai donc fait en sorte que si c'est aussi un sol alors on considère que ça soit le sol de l'étage supérieur

## 13/12/2026 (dimanche)
12h Reprise du M2, pour cette partie j'ai plus utilisé l'assistant que durant le M1 afin d'accelerer le processus de dévloppement, j'ai passé la plus grosse partie du developpement a guider et comprendre le bon fonctionnement de la mise en graphe.
J'ai bien étendu le socle donné pour qu'il soit aligné avec l'ontologie BOT, SOSA, SSN et SAREF, j'écris la comparaison avec Pang plus tard. 
J'ai ajouté la detection des annomalies de l'iFC dont deux espaces nommés B202 ou l'escalier rattaché au toit, donc elles sont maintenant placé en anomalie, je réfléchie encore comment faire une détéction de façon modulable de l'anomalie de l'escalier qui s'appelle 'Room', je pense que lorsque j'aurais mis en place les modèles locaux, une comparaison du nom avec l'omnicalasse sera une bonne solution, a faire plus tard mais ça devra rester une avrtissement etant donné que le resultat d'un modele ne peux jamais etre sûr.
Un autre problème que j'ai est le fait que on n'est pas confirme a F3 et F4 étant donné que les equipements seront ajouté durant le M4.

19h Fin du M3. Encore une fois bien aidé par l'assistant. Je dirais que mon plus gros frein pour l'instant est que ce n'est pas mon domaine d'expertise : on se retrouve plus vers de l'IoT et du networking, qui sont des domaines que je connais mais dont je ne prétends pas avoir l'expertise. Je pense avoir réussi ce module, mais l'aide de l'assistant a été plus que nécessaire.
J'ai bien placé les différents émetteurs en fonction des emplacements disponibles indiqués par voxels.json. Les matériaux des murs sont classés en fonction des règles génériques IFC. Un problème que j'avais était qu'avec les pertes du tableau en dB/m, un seul émetteur couvrait 100 % du Duplex. en les passant en dB/cm, je retrouve les mêmes ordres de grandeur que dans l'article. Comme dans l'article, je remarque que le jumeau améliore surtout la couverture avec peu d'appareils et que l'écart disparaît au-delà de 4 appareils (sur un bâtiment de la taille du Duplex, c'est en toute logique proportionnel, et sur un bâtiment plus grand, il faudrait plus d'appareils avant que l'écart disparaisse). J'ai aussi utilisé un visualiseur qui m'a permis de bien vérifier le bon placement des émetteurs et l'évolution des optimisations en fonction du nombre d'émetteurs.

## 14/12/2026 (lundi)
12h Je commence la journée en me rendant compte que tous les espaces sont occupable, même le toit et les palcard donc j'ai fait une petite modification pour que les salle de moins de 2m² et les espace sans liaisons ne soient plus  occupable

14h Après avoir mis en place l'algorithme de Dijkstra pour calculer le chemin le plus court vers une sortie, et en regardant les résultats dans un visualiseur de ces trajectoires, j'ai remarqué que, sur la maquette IFC d'un autre bâtiment trouvée en ligne, tout le second étage était sans issue et que donc ma détection des escaliers dans geometry.py était erronée... Elle dépendait d'une catégorie propre à Revit et des limites virtuelles pour esquiver l'anomalie. Je l'ai donc corrigée en utilisant les éléments IfcStair de la maquette, puis j'ai fait une refactorisation du fichier, qui commençait à ne plus être facilement lisible.

16h J'ai essayé d'optimiser le M3 qui prenait beaucoup de temps. Déjà, il y avait un calcul sur tous les voxels d'air en dehors des espaces occupables, j'ai rajouté une condition pour qu'il ne se fasse pas. J'ai aussi parallélisé les 4 expériences avec/sans jumeau et mu=0/3, et rajouté une limite de 3 minutes si le bâtiment est vraiment trop gros. J'ai aussi pensé, au lieu de calculer tous les voxels en 3D, à considérer un plan 2D en prenant plutôt la projection sur le sol (car c'est la surface la moins couverte lorsque les émetteurs sont au plafond, ce qui est notre cas), mais ce fonctionnement ne marche que sur les bâtiments à un seul étage. Il y a sûrement un moyen de le calculer tout de même, mais je pense que cela prendrait plus de réflexion et de temps que je n'en ai... sûrement un piste d'amélioration

## 15/12/2026 (mardi)
11h Encore une partie de code où j'ai bien été assisté par Claude Code pour la partie codage de vision, pour le placement des voxels utilisés pour détecter les chemins d'échappatoire sur le plan 2D, puis j'ai réutilisé ces placements de voxels pour faire un algorithme glouton pour le placement des caméras avec 8 azimuts possible pour chaque position

13h M4.2 mise en place des détecteurs et des déclencheurs manuels. Pour les détecteurs j'avais fait un glouton classique, mais je me suis rendu compte qu'ils n'étaient souvent pas posés de façon optimale et pouvaient rater des coins, et comme chaque pièce occupable doit de toute façon avoir un détecteur, donc j'ai modifié pour d'abord tester l'emplacement le plus central possible et s'il ne couvre pas toute la pièce alors je fais un glouton.

16h30 connectivité du réseau SSI avec le modèle du M3 et mu=3. Un problème me reste en tête c'est que le PREP-NSGA, l'algorithme du papier IWCMC2024, a une complexité qui augmente rapidement avec la taille du bâtiment, donc si celui de vendredi est trop gros, le M3 risque de prendre tout le temps et d'empêcher la suite. Je l'ai donc programmé pour être la dernière tâche, et pour le 4.3 je pars des appareils déjà placés, en ajoutant des relais par glouton si le réseau ne respecte pas mu. Avec le M4.4, le graphe devrait maintenant être complet et respecter les formes F3 à F6.

19h30 La simulation du scénario d'incendie devrait être terminé. L'algorithme de Dijkstra pour l'évacuation était déjà développé pour les chemins du M4.1, il a donc seulement fallu le réadapter pour qu'il ignore les espaces dangereux. Ce que je trouve étonnant dans les résultats, c'est que sur ce jeu de données l'incendie bloque très vite les deux sorties du logement A (à 180 s), et comme il n'y a aucun passage vers le logement B, l'évacuation n'est plus possible pour les personnes de l'étage : il n'y a donc aucun exemple de rerouting vers une autre sortie. Les autres occupants ont pu évacuer rapidement, mais 3 personnes restent bloquées à l'étage jusqu'à la fin du scénario. Si je compare avec la pénalité de 1000 m de Pang, dans notre cas, elle aurait forcé à traverser le feu, alors que ce que je viens de coder indique seulement qu'il n'y a pas de chemin d'évacuation (et donne la consigne de rester confiné et de signaler les personnes aux secours). Une piste d'amélioration serait, quand il n'y a plus de sortie, de diriger les personnes vers la fenêtre la plus proche ou dans l'espace sûr avec une fenetre le plus éloigné de l'espace dangereux le plus proche, pour que les pompiers puissent les récupérer, plutôt que de simplement indiquer le manque d'option, ça peut être une piste d'amélioration possible. 

## 16/12/2026 (mercredi)

16h Pour le M6 j'ai fait le choix de plutôt me tourner vers qwen3:4b, plutôt que le 8b que je pensais utiliser initialement, parce que ça doit pouvoir tourner sur le CPU d'un ordinateur portable et chaque question fait 2 requêtes au modèle (le routeur puis l'outil, 3 si on veut une réponse rédigée), avec les 20 questions et les 4 demandes on est à 44 requêtes pour le M6, soit à peu près 2 min 20 de calcul sur CPU sur mon pc fixe, sachant que la présentation totale dure 10 minutes.
J'ai développé 5 outils : SPARQL, qui va transformer la question en langage naturel en requête SPARQL et l'exécuter sur le graphe, scénario, qui donne l'état du bâtiment à un instant t de l'incendie, évacuation, qui reprend le Dijkstra du M5 pour donner le chemin vers une sortie en évitant les espaces dangereux, Pareto, qui lit le front du M3, et SHACL, qui vérifie si le graphe respecte les formes F1 à F8 et donne les éléments en défaut. Le modèle ne fait que choisir l'outil et traduire la question en json, c'est toujours l'outil qui calcule le résultat, jamais le modèle...
Pour les 4 demandes de modification, le modèle traduit la demande, puis le code l'applique sur une copie du graphe et relance la validation SHACL. D1 est acceptée, D2 est refusée parce que A201 ne serait plus couvert, D3 est acceptée en transformant les détecteurs en détecteurs de chaleur au lieu de les retirer, et D4 est refusée car la route habituelle passe par A101 qui est en feu, donc c'est toujours le symbolique qui a le dernier mot et pas le modèle.
Au final sur les 20 questions j'ai régulièrement entre 16 et 17 bonnes réponses, ce qui est je pense attendu d'un modèle de 4 milliards de paramètres, développé en si peu de temps, avec ma limite arbitraire de ne faire au maximum que 2 appels au modèle par question, ce qui limite chaque question à un seul outil. Je sais que j'ai encore une journée de développement mais je préfère me garder la journée de jeudi libre pour pouvoir me préparer pour l'entretien, sachant que je devrai aussi faire le déplacement pour l'entretien.

18h J'ai fait un dernier nettoyage et tri de tous les fichiers et livrables, puis le dernier commit avant de passer au rapport, que je compte finir ce soir.


## Déclaration d'usage de l'IA
J'utilise un assistant IA, plus précisement Claude Code afin de mieux comprendre les problématiques, les structures et le fonctionnement de certains concepts que je ne maîtrise pas encore, notamment ceux liés au format IFC que je découvre dans le cadre de cet exercice.

J'ai défini les objectifs à partir de l'énoncé et des schémas imposés, choisi les méthodes et les bibliothèques, et pris les décisions de modélisation. La majorité du code a été généré par l'assistant, puis relue, testée et modifié si besoin. Je m'assure de comprendre chaque partie du code afin de pouvoir l'expliquer et la modifier lors de l'entretien.

Je changerai ce passage en fonction de l'évolution du projet si cela venait à changer.