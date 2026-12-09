# Daten des Bundes (swisstopo)

Präfix: `chd`

Laden Sie Dateien aus vier Datenkatalogen herunter und fügen Sie sie zur Karte
hinzu:

- dem des Geoportals des Bundes, [data.geo.admin.ch](https://data.geo.admin.ch),
  betrieben von swisstopo: Höhenmodelle, Luftbilder, Grenzen, Karten und mehr;
- [geodienste.ch](https://geodienste.ch), den Geodaten
  [aller Kantone](geodienste.md) in den Datenmodellen des Bundes;
- [viageo.ch](https://viageo.ch), den Geodaten von
  [Kantonen und Gemeinden](viageo.md);
- [geo.bs.ch](https://www.geo.bs.ch), den Geodaten des Kantons
  [Basel-Stadt](basel-stadt.md).

Das Geoportal wird immer durchsucht, geodienste.ch standardmässig, die anderen
sobald sie gewählt sind: beim ersten Start des Plugins oder in seiner
[Konfiguration](../configuration.md#in-the-plugin).

Die Suche berücksichtigt die Namen der Datensätze. Jeder Katalog listet seine
Resultate unter seinem eigenen Namen auf und ist eine eigene Suche in den
[Optionen von QGIS](../configuration.md#in-the-options-of-qgis): Deaktivieren Sie
einen, um ihn auszulassen, oder geben Sie ihm ein eigenes Präfix.

## Ein Datensatz mit wenigen Dateien

Geben Sie `chd swissboundaries3d` ein. Hat ein Datensatz nur wenige Dateien,
werden sie direkt mit ihrem Format aufgelistet.

![Die Dateien von swissBOUNDARIES3D](../assets/screenshots/downloads-search.png)

Doppelklicken Sie auf eine Datei und wählen Sie einen Ordner: Die Datei wird
heruntergeladen und dann zur Karte hinzugefügt. Archive (ZIP) des Geoportals
werden nur heruntergeladen, ausser sie enthalten eine Punktwolke, wie
swissSURFACE3D bis 2023: Die Punktwolke wird neben dem Archiv entpackt und zur
Karte hinzugefügt. QGIS indexiert sie, bevor es sie anzeigt, was einen Moment
dauert.

Der Download zeigt seinen Fortschritt in der Meldungsleiste über der Karte:
die Datei, wie viele von allen, wie viel der Datei, und eine Schaltfläche, um
ihn abzubrechen. QGIS bleibt währenddessen bedienbar.

Dateien, die QGIS über das Netzwerk lesen kann, etwa Cloud Optimized GeoTIFF
und Cloud Optimized Point Cloud (COPC), erscheinen zweimal: Der zweite Eintrag,
mit *gestreamt* gekennzeichnet, fügt die Datei zur Karte hinzu, ohne sie
herunterzuladen.

## Ein Datensatz mit vielen Dateien {#a-dataset-with-many-files}

Geben Sie `chd swissalti3d` ein. Das Höhenmodell ist in Kacheln von einem
Quadratkilometer unterteilt, zu viele für eine Liste: Das Resultat öffnet ein
Filterfenster.

![Suche nach swissALTI3D](../assets/screenshots/downloads-filter-search.png)

Im Bedienfeld **Swiss Locator: Filtere Dateien für den Download**:

1. **Ausdehnung**: standardmässig die Dateien im aktuellen Kartenausschnitt.
   Möglich sind auch die gesamte Ausdehnung des Datensatzes, die Ausdehnung
   eines Layers, eine Layout-Karte oder ein Lesezeichen.
2. Klicken Sie auf **Dateiliste anfordern** und wählen Sie dann **Dateityp**,
   **Auflösung** und **Zeitstand**. Die Umrisse der Dateien werden auf der
   Karte gezeichnet.
3. Wählen Sie die Dateien: Haken Sie sie in der Liste an oder ab, oder alle
   auf einmal mit **Alle auswählen** oder **Alle abwählen**. Mit
   **Auf der Karte auswählen** klicken Sie auf einen Umriss, um seine Dateien
   aus- oder abzuwählen, oder ziehen ein Rechteck auf, um die Dateien
   auszuwählen, die es berührt; halten Sie dabei ++ctrl++ gedrückt, um sie
   abzuwählen.
4. Klicken Sie auf **Download**.

![Die Dateien von swissALTI3D um Lausanne, die im See abgewählt](../assets/screenshots/downloads-filter.png)

Ohne das Panel: Klicken Sie mit der rechten Maustaste auf das Ergebnis und
wählen Sie das Format, zum Beispiel **Download the COG 0.5 m files in the
map extent**. Die Dateien dieses Formats in der Kartenansicht werden
heruntergeladen, von jeder Kachel nur die letzte Erhebung. Bei mehr als 20
Dateien fragt das Plugin zuerst nach.

Dateien, die QGIS über das Netz liest, wie die Cloud-optimierten GeoTIFF (COG)
von swissALTI3D, lassen sich stattdessen streamen:
**Stream the COG 0.5 m files in the map extent** fügt sie hinzu, ohne sie
herunterzuladen. Die Raster bilden einen einzigen Layer, ein virtuelles Raster
(VRT) ihrer Adressen: eine kleine Datei, gespeichert in einem Ordner
`virtual_rasters` neben dem Projekt, damit das Projekt sie wiederfindet, auch
auf einem anderen Computer. Ist das Projekt noch nicht gespeichert, fragt das
Plugin, wo sie gespeichert werden soll. Bei mehr als 200 Dateien fragt das
Plugin zuerst nach. In der [Konfiguration](../configuration.md) kann
stattdessen jede Datei ein eigener Layer sein; bei mehr als 20 Dateien fragt
das Plugin dann zuerst nach.

Wie viele Dateien direkt in der Suchleiste aufgelistet werden, lässt sich in
der [Konfiguration](../configuration.md) einstellen.
