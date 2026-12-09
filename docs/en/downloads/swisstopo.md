# Federal data (swisstopo)

Prefix: `chd`

Download files and add them to the map, from four data catalogues:

- that of the federal geoportal, [data.geo.admin.ch](https://data.geo.admin.ch),
  run by swisstopo: elevation models, aerial images, boundaries, maps and more;
- [geodienste.ch](https://geodienste.ch), the geodata of
  [all cantons](geodienste.md), in the data models of the Confederation;
- [viageo.ch](https://viageo.ch), the geodata of
  [cantons and municipalities](viageo.md);
- [geo.bs.ch](https://www.geo.bs.ch), the geodata of the canton of
  [Basel-Stadt](basel-stadt.md).

The geoportal is always searched, geodienste.ch by default; the others once
chosen, at
the first launch of the plugin or in its
[configuration](../configuration.md#in-the-plugin).

The search looks in the names of the datasets. Each catalogue lists its
results under its own name, and is a search of its own in the
[options of QGIS](../configuration.md#in-the-options-of-qgis): uncheck one to
leave it out, or give it a prefix of its own.

## A dataset with a few files

Type `chd swissboundaries3d`. When a dataset has a few files, they are listed
directly, with their format.

![The files of swissBOUNDARIES3D](../assets/screenshots/downloads-search.png)

Double-click a file and choose a folder: the file is downloaded, then added to
the map. Archives (ZIP) of the geoportal are only downloaded, unless they hold
a point cloud, such as swissSURFACE3D up to 2023: the point cloud is extracted
next to the archive and added to the map. QGIS indexes it before drawing it,
which takes a moment.

The download shows its progress in the message bar above the map: the file,
how many out of all, how much of the file, and a button to cancel it. QGIS
stays usable meanwhile.

Files that QGIS can read over the network, such as Cloud Optimized GeoTIFF and
Cloud Optimized Point Cloud (COPC), are listed twice: the second entry, marked
*streamed*, adds the file to the map without downloading it.

## A dataset with many files

Type `chd swissalti3d`. The elevation model is cut in tiles of one square
kilometre, too many to list: the result opens a filter panel.

![Searching for swissALTI3D](../assets/screenshots/downloads-filter-search.png)

In the panel **Swiss Locator: Filter files to download**:

1. **Extent**: the files covering the map view, by default. It can also be the
   full extent of the dataset, the extent of a layer, a print layout map or a
   bookmark.
2. **Request file list**, then choose the **file type**, the **resolution**
   and the **timestamp**. The footprints of the files are drawn on the map.
3. Choose the files: check or uncheck them in the list, or all at once with
   **Select all** or **Deselect all**. With **Select on map**, click a
   footprint to select or deselect its files, or drag a rectangle to select
   the files it touches; hold ++ctrl++ while dragging to deselect them.
4. **Download**.

![The files of swissALTI3D around Lausanne, those in the lake deselected](../assets/screenshots/downloads-filter.png)

Without the panel: right-click the result and choose the format, such as
**Download the COG 0.5 m files in the map extent**. The files of that
format covering the map view are downloaded, the last survey of each tile only.
Over 20 files, the plugin asks first.

Files that QGIS reads over the network, such as the cloud-optimized GeoTIFFs
(COG) of swissALTI3D, can be streamed instead: **Stream the COG 0.5 m files in
the map extent** adds them without downloading them. The rasters come as a
single layer, a virtual raster (VRT) of their addresses: a small file, saved in
a `virtual_rasters` folder next to the project, so that the project finds it
again, also on another computer. When the project is not saved yet, the plugin
asks where to save it. Over 200 files, the plugin asks first. In the [configuration](../configuration.md), each file can
be a layer of its own instead; over 20 files, the plugin then asks first.

The number of files listed directly in the locator bar can be set in the
[configuration](../configuration.md).
