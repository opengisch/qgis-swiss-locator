# Getting started

## Install

In QGIS, open **Plugins ▸ Manage and Install Plugins**, search for
*Swiss Locator* and click **Install Plugin**. The plugin needs QGIS 3.44 or
newer, QGIS 4 included.

At its first launch, the plugin asks which local data catalogues to search, on
top of that of the geoportal: [geodienste.ch](downloads/geodienste.md) for the
data of the cantons, [viageo.ch](downloads/viageo.md) for the canton of Vaud and
its municipalities, and [Basel-Stadt](downloads/basel-stadt.md).
geodienste.ch is checked by default. Check
those you need and click **OK**, or **Open Settings** for the
[configuration](configuration.md#in-the-plugin) of the plugin, where the choice
can be changed later.

## Search

The locator bar is at the bottom left of the QGIS window. Click in it, or press
++ctrl+k++, and type at least two characters. The results come in as the
services answer, grouped by kind.

![Results of all the searches for "Lausanne"](assets/screenshots/search-all.png)

Double-click a result, or select it with the arrow keys and press ++enter++:

- a place or a feature: the map moves to it and highlights it;
- a layer or a base map: it is added to the map;
- a file: it is downloaded and added to the map.

## Narrow the search with a prefix

Without a prefix, every search of the plugin runs, as well as those of QGIS.
Start with a prefix and a space to run only one of them:

| Prefix | Search |
|--------|--------|
| `chs` | [Locations](search/locations.md) |
| `chl` | [WMS layers](layers/wms.md), from the geoportal and opendata.swiss |
| `chw` | [WMTS layers](layers/wmts.md) |
| `chb` | [Base maps](layers/base-maps.md), as vector tiles |
| `ch3` | [3D view](layers/3d.md), the terrain, buildings and trees of swisstopo |
| `chf` | [Features](search/features.md) |
| `chd` | [Downloading data](downloads/swisstopo.md), from the geoportal, geodienste.ch, viageo.ch and Basel-Stadt |

For instance, `chs Lausanne` only searches the places named Lausanne.

No need to remember them: click in the locator bar without typing anything,
it lists all the searches with their prefix. Double-click one: its prefix is
typed for you.

![The searches and their prefixes](assets/screenshots/search-prefixes.png)

The prefixes, and which searches run without one, can be changed in the
[options of QGIS](configuration.md#in-the-options-of-qgis).

## Language

The results come in the language of QGIS when the geoportal speaks it: English,
French, German, Italian or Romansh. Otherwise in English. The language can be
set in the [configuration](configuration.md) of the plugin.

## Coordinate reference system

The map can use any coordinate reference system. The plugin requests the
results in LV95 (EPSG:2056), or in LV03 (EPSG:21781) when the project uses it,
and QGIS transforms them.
