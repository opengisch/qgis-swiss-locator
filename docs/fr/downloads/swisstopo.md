# Données fédérales (swisstopo)

Préfixe : `chd`

Téléchargez des fichiers et ajoutez-les à la carte, depuis quatre catalogues de
données :

- celui du géoportail fédéral, [data.geo.admin.ch](https://data.geo.admin.ch),
  exploité par swisstopo : modèles altimétriques, images aériennes, limites,
  cartes et plus encore ;
- [geodienste.ch](https://geodienste.ch), les géodonnées de
  [tous les cantons](geodienste.md), dans les modèles de données de la
  Confédération ;
- [viageo.ch](https://viageo.ch), les géodonnées des
  [cantons et des communes](viageo.md) ;
- [geo.bs.ch](https://www.geo.bs.ch), les géodonnées du canton de
  [Bâle-Ville](basel-stadt.md).

Le géoportail est toujours recherché, geodienste.ch par défaut ; les autres
une fois choisis, au premier lancement de l'extension ou dans sa
[configuration](../configuration.md#in-the-plugin).

La recherche porte sur les noms des jeux de données. Chaque catalogue liste ses
résultats sous son propre nom, et est une recherche à part dans les
[options de QGIS](../configuration.md#in-the-options-of-qgis) : décochez-en un pour
l'écarter, ou donnez-lui son propre préfixe.

## Un jeu de données de quelques fichiers

Tapez `chd swissboundaries3d`. Quand un jeu de données a peu de fichiers, ils
sont listés directement, avec leur format.

![Les fichiers de swissBOUNDARIES3D](../assets/screenshots/downloads-search.png)

Double-cliquez sur un fichier et choisissez un dossier : le fichier est
téléchargé, puis ajouté à la carte. Les archives (ZIP) du géoportail sont
seulement téléchargées, sauf si elles contiennent un nuage de points, comme
swissSURFACE3D jusqu'en 2023 : le nuage de points est extrait à côté de
l'archive et ajouté à la carte. QGIS l'indexe avant de l'afficher, ce qui prend
un moment.

Le téléchargement affiche sa progression dans la barre de messages au-dessus
de la carte : le fichier, combien sur le total, combien du fichier, et un
bouton pour l'annuler. QGIS reste utilisable pendant ce temps.

Les fichiers que QGIS peut lire par le réseau, comme les Cloud Optimized
GeoTIFF et les Cloud Optimized Point Cloud (COPC), sont listés deux fois : la
seconde entrée, marquée *streamed*, ajoute le fichier à la carte sans le
télécharger.

## Un jeu de données de nombreux fichiers {#a-dataset-with-many-files}

Tapez `chd swissalti3d`. Le modèle altimétrique est découpé en tuiles d'un
kilomètre carré, trop nombreuses pour être listées : le résultat ouvre un
panneau de filtre.

![La recherche de swissALTI3D](../assets/screenshots/downloads-filter-search.png)

Dans le panneau **Swiss Locator : Filtrer les fichiers à télécharger** :

1. **Étendue** : par défaut, les fichiers qui couvrent la vue de la carte. Ce
   peut aussi être l'emprise complète du jeu de données, l'étendue d'une
   couche, d'une carte de mise en page ou d'un signet.
2. Cliquez sur **Demander la liste des fichiers**, puis choisissez le
   **Type de données**, la **Résolution [m]** et la **Date**. Les emprises des
   fichiers sont dessinées sur la carte.
3. Choisissez les fichiers : cochez-les ou décochez-les dans la liste, ou tous
   à la fois avec **Tout sélectionner** ou **Tout désélectionner**. Avec
   **Sélectionner sur la carte**,
   cliquez sur une emprise pour sélectionner ou désélectionner ses fichiers,
   ou tracez un rectangle pour sélectionner les fichiers qu'il touche ; tenez
   ++ctrl++ enfoncée en le traçant pour les désélectionner.
4. Cliquez sur **Télécharger**.

![Les fichiers de swissALTI3D autour de Lausanne, ceux du lac désélectionnés](../assets/screenshots/downloads-filter.png)

Sans le panneau : faites un clic droit sur le résultat et choisissez le format,
par exemple **Download the COG 0.5 m files in the map extent**. Les
fichiers de ce format couvrant la vue de la carte sont téléchargés, le dernier
relevé de chaque tuile seulement. Au-delà de 20 fichiers, le plugin demande
d'abord.

Les fichiers que QGIS lit par le réseau, comme les GeoTIFF optimisés pour le
cloud (COG) de swissALTI3D, peuvent être diffusés à la place :
**Stream the COG 0.5 m files in the map extent** les ajoute sans les
télécharger. Les rasters forment une seule couche, un raster virtuel (VRT) de
leurs adresses : un petit fichier, enregistré dans un dossier
`virtual_rasters` à côté du projet, pour que le projet le retrouve, aussi sur
un autre ordinateur. Si le projet n'est pas encore enregistré, le plugin
demande où l'enregistrer. Au-delà de 200 fichiers, le plugin demande d'abord.
Dans la [configuration](../configuration.md), chaque fichier peut plutôt être
une couche ; au-delà de 20 fichiers, le plugin demande alors d'abord.

Le nombre de fichiers listés directement dans la barre de localisation peut
être défini dans la [configuration](../configuration.md).
