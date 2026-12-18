# Swiss Locator

Swiss Locator est le couteau suisse de QGIS, avec comme objectif principal
d'amener les solutions proposées par swisstopo et certains acteurs cantonaux
dans QGIS.

Tapez dans la
[barre de localisation](https://docs.qgis.org/3.44/fr/docs/user_manual/introduction/qgis_gui.html#locator-bar)
de QGIS, comme sur [map.geo.admin.ch](https://map.geo.admin.ch), et trouvez :

- des **lieux** : cantons, communes, districts, codes postaux, adresses,
  parcelles et noms de la carte nationale;
- des **couches** du géoportail fédéral et des services cantonaux référencés
  par [opendata.swiss](https://opendata.swiss), en WMS ou en WMTS;
- les **fonds de plan** de swisstopo, en tuiles vectorielles;
- le terrain, les bâtiments et les arbres de swisstopo dans une **vue 3D**;
- des **objets** des couches du géoportail, comme un arrêt de transports
  publics ou une cabane de montagne;
- des **fichiers à télécharger** des catalogues de données du géoportail, de
  [geodienste.ch](https://geodienste.ch) pour les données des cantons, de
  [viageo.ch](https://viageo.ch) pour les cantons et les communes, et de
  [Bâle-Ville](https://www.geo.bs.ch) (STAC).

Elle dessine aussi le terrain de swissALTI3D dans les **profils d'élévation**
de QGIS, et [géocode](geocoding.md) des **tables d'adresses** avec les
traitements.

En une minute : un fond de plan, un lieu et un profil d'élévation, puis les
données lidar de swissSURFACE3D, choisies sur la carte, téléchargées et
affichées en 3D.

<video controls muted playsinline preload="none" width="100%"
       poster="assets/images/demo.jpg"
       src="https://github.com/user-attachments/assets/e1571d17-ff0a-41a3-ae48-93357aeb86c0"></video>

## Pour commencer

1. Dans QGIS, ouvrez **Extensions ▸ Installer/Gérer les extensions**,
   recherchez *Swiss Locator* et installez l'extension. Elle nécessite
   QGIS 3.44 ou plus récent.
2. Cliquez dans la barre de localisation, en bas à gauche de la fenêtre, ou
   appuyez sur ++ctrl+k++.
3. Tapez un lieu, par exemple `Lausanne`, et double-cliquez sur un résultat.

La page [Prise en main](getting-started.md) présente la barre de localisation.
Ensuite, [recherchez des lieux et des objets](search/index.md),
[ajoutez des couches](layers/index.md) ou
[téléchargez des données](downloads/swisstopo.md).

## À propos

L'extension est développée par [OPENGIS.ch](https://opengis.ch) avec le soutien
du [groupe d'utilisateurs suisse de QGIS](https://qgis.ch). Son code est sur
[GitHub](https://github.com/opengisch/qgis-swiss-locator), où vous pouvez
signaler des problèmes.
