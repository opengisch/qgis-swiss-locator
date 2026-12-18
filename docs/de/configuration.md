# Konfiguration

## In den Optionen von QGIS {#in-the-options-of-qgis}

Öffnen Sie **Einstellungen ▸ Optionen ▸ Suche**. Jede Suche des Plugins ist
dort mit ihrem Präfix aufgeführt:

- **Eingeschaltet**: deaktivieren, um die Suche auszuschalten;
- **Voreinstellung**: wenn aktiviert, läuft die Suche ohne ihr Präfix;
- **Präfix**: lässt sich ändern;
- die Schaltfläche rechts öffnet die Konfiguration des Plugins (die Basiskarten
  und die 3D-Ansicht haben keine).

Das Herunterladen von Daten hat eine Suche pro Katalog, mit demselben Präfix:
**Schweizer Geoportal STAC Datei-Download**, dazu
**geodienste.ch STAC Datei-Download**, **viageo.ch STAC Datei-Download** und
**Basel-Stadt STAC Datei-Download** für die
[gewählten lokalen Kataloge](#in-the-plugin).

![Die Einstellungen der Suche in den Optionen von QGIS](assets/screenshots/options-locator.png)

## Im Plugin {#in-the-plugin}

Die Konfiguration des Plugins öffnet sich über die Schaltfläche einer Suche in
den obigen Optionen.

![Die Konfiguration des Plugins](assets/screenshots/configuration.png)

**Sprache**
:   Die Sprache der Resultate. Standardmässig jene von QGIS, sofern das
    Geoportal sie anbietet, sonst Englisch.

**Kartenhinweise wo möglich anzeigen**
:   Zeigt die Informationen von map.geo.admin.ch zu einem Ort oder einem Objekt
    in einer Sprechblase über der Karte an. Dafür ist die Bibliothek QtWebKit
    nötig, die QGIS 4 nicht enthält: Die Option ist dann ausgegraut.

Jede Suche, ausser den Basiskarten und der 3D-Ansicht, hat ihren eigenen Reiter:

**Filterpriorität**
:   Die Reihenfolge, in der die Resultate der Suchen in der Suchleiste
    erscheinen.

**Maximale Anzahl Resultate**
:   Wie viele Resultate die Suche auflistet.

**Daten von opendata.swiss berücksichtigen** (WMS-Layer)
:   Auch die Layer der auf opendata.swiss referenzierten Dienste durchsuchen.

**Max. Anzahl von Dateien pro Ergebnis** (Daten herunterladen)
:   Ein Datensatz mit mehr Dateien öffnet das Filterfenster, statt sie
    aufzulisten.

**Stream the raster files of the map extent as a single layer (virtual raster)** (Daten herunterladen)
:   Die Raster, die über das Rechtsklick-Menü eines Datensatzes gestreamt
    werden, bilden einen einzigen Layer, ein virtuelles Raster. Ohne Haken ist
    jede Datei ein eigener Layer. Standardmässig angehakt.

**Save it next to the project without asking, once the project is saved** (Daten herunterladen)
:   Das virtuelle Raster kommt in einen Ordner `virtual_rasters` neben dem
    Projekt. Ohne Haken, oder solange das Projekt nicht gespeichert ist, fragt
    das Plugin, wo es gespeichert werden soll. Standardmässig angehakt.

**Lokale Datenkataloge** (Daten herunterladen)
:   Die Kataloge, die zusätzlich zu jenem des Geoportals durchsucht werden:
    geodienste.ch für die Daten der Kantone, viageo.ch für den Kanton Waadt
    und seine Gemeinden, und Basel-Stadt. Das
    Plugin fragt beim ersten Start danach; geodienste.ch ist standardmässig
    aktiviert.

| Suche | Priorität | Resultate |
|-------|-----------|-----------|
| Orte | Höchste | 8 |
| WMS-Layer | Hoch | 5 |
| WMTS-Layer | Mittel | 8 |
| Objekte | Hoch | 8 |
| Daten herunterladen | Tief | 5 pro Katalog, und 5 Dateien pro Resultat |

### Objektsuche {#feature-search}

Standardmässig durchsucht die Objektsuche alle Layer des Geoportals, deren
Objekte durchsuchbar sind. Aktivieren Sie
**Schränke Featuresuche auf spezifizierten Layer ein** und wählen Sie die zu
durchsuchenden Layer aus: Das Suchfeld filtert die Liste.

![Die Objektsuche auf einige Layer einschränken](assets/screenshots/configuration-features.png)
