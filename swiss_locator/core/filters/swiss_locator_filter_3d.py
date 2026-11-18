"""
/***************************************************************************

 QGIS Swiss Locator Plugin
 Copyright (C) 2026 Denis Rouzaud

 ***************************************************************************/

/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/
"""

import json
from typing import NamedTuple

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsFeedback,
    QgsLocatorResult,
    QgsNetworkAccessManager,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsTiledSceneLayer,
    QgsVector3D,
)
from qgis.gui import QgisInterface

from swiss_locator.core.constants import HEIGHT_URL, TILES_3D_BASE_URL, USER_AGENT
from swiss_locator.core.filters.filter_type import FilterType
from swiss_locator.core.filters.swiss_locator_filter import (
    SwissLocatorFilter,
    result_from_data,
)
from swiss_locator.core.results import (
    ResultBase,
    Scene3DResult,
    TiledSceneLayerResult,
)
from swiss_locator.utils.utils import url_with_param

try:
    from qgis._3d import QgsQuantizedMeshTerrainSettings, QgsTiledSceneLayer3DRenderer
except ImportError:
    # QGIS built without 3D
    QgsQuantizedMeshTerrainSettings = None
    QgsTiledSceneLayer3DRenderer = None

TERRAIN_URL = f"{TILES_3D_BASE_URL}/ch.swisstopo.terrain.3d/v1/layer.json"

LV95 = QgsCoordinateReferenceSystem("EPSG:2056")
# The extent of the 3D view, where the 3D Tiles are
SWISS_EXTENT_LV95 = QgsRectangle(2485000, 1075000, 2834000, 1296000)

# The camera of a new 3D view looks at the centre of the map from the side, at
# this angle from the vertical in degrees, and from this distance at least
CAMERA_PITCH = 55
CAMERA_MIN_DISTANCE = 300
# and at most: from farther, QGIS loads the buildings and the vegetation
# without end, freezing for seconds at a time. From 13 km, 5000 tiles were
# still pending after a minute; from all of Switzerland, 60000.
CAMERA_MAX_DISTANCE = 5000


def has_3d() -> bool:
    return QgsTiledSceneLayer3DRenderer is not None


class Tileset(NamedTuple):
    layer: str
    version: str
    title: str
    # English words searched, besides the title
    keywords: str

    @property
    def url(self) -> str:
        return f"{TILES_3D_BASE_URL}/{self.layer}/{self.version}/tileset.json"


class SwissLocatorFilter3D(SwissLocatorFilter):
    def __init__(self, iface: QgisInterface = None, crs: str = None):
        super().__init__(FilterType.Scene3D, iface, crs)

        # Show all the results without requiring a search
        self.minimum_search_length = 0

    def clone(self):
        return SwissLocatorFilter3D(crs=self.crs)

    def displayName(self):
        return self.tr("Swiss Geoportal 3D")

    def prefix(self):
        return "ch3"

    def hasConfigWidget(self):
        return False

    def tilesets(self) -> list[Tileset]:
        """The 3D Tiles of geo.admin.ch that QGIS draws. Not the labels of
        swissNAMES3D: points, which QGIS does not draw in tiled scenes."""
        tilesets = [
            Tileset(
                "ch.swisstopo.swissbuildings3d.3d",
                "v1",
                self.tr("Buildings (swissBUILDINGS3D)"),
                "buildings houses",
            ),
            Tileset(
                "ch.swisstopo.swisstlm3d.3d",
                "v1",
                self.tr("Bridges, cable cars and other structures (swissTLM3D)"),
                "bridges cable cars structures",
            ),
        ]
        if Qgis.QGIS_VERSION_INT >= 40200:
            # Its trees are instanced (i3dm), which QGIS draws from 4.2
            tilesets.append(
                Tileset(
                    "ch.swisstopo.vegetation.3d",
                    "v1",
                    self.tr("Vegetation"),
                    "vegetation trees forests",
                )
            )
        return tilesets

    def perform_fetch_results(self, search: str, feedback: QgsFeedback):
        if has_3d():
            self.add_result(
                search,
                self.tr("Swiss 3D view"),
                self.tr(
                    "The terrain and the 3D layers of swisstopo in a new 3D map view"
                ),
                "3d view scene terrain relief",
                "/mActionNew3DMap.svg",
                Scene3DResult(),
            )
        for tileset in self.tilesets():
            self.add_result(
                search,
                tileset.title,
                "",
                tileset.keywords,
                "/mIconTiledSceneLayer.svg",
                TiledSceneLayerResult(tileset.layer, tileset.title, tileset.url),
            )

    def add_result(
        self,
        search: str,
        title: str,
        description: str,
        keywords: str,
        icon: str,
        swiss_result: ResultBase,
    ):
        # in English or in the language of QGIS
        search = search.lower()
        if search and search not in keywords and search not in title.lower():
            return
        result = QgsLocatorResult()
        result.filter = self
        result.icon = QgsApplication.getThemeIcon(icon)
        result.displayString = title
        result.description = description
        result.userData = swiss_result.as_definition()
        self.resultFetched.emit(result)
        self.result_found = True

    def triggerResult(self, result: QgsLocatorResult):
        swiss_result = result_from_data(result)
        if isinstance(swiss_result, Scene3DResult):
            self.clearPreviousResults()
            self.open_3d_view()
        elif isinstance(swiss_result, TiledSceneLayerResult):
            self.clearPreviousResults()
            self.add_layer(swiss_result.title, swiss_result.url)
        else:
            super().triggerResult(result)

    def add_layer(self, title: str, url: str):
        layer = self.create_layer(title, url)
        if layer is None:
            return
        if not QgsProject.instance().mapLayers():
            # The layer is in EPSG:4979
            self.keep_swiss_crs_in_empty_project()
        QgsProject.instance().addMapLayer(layer)
        self.info(self.tr("Layer added to the map: {}").format(title))

    def create_layer(self, title: str, url: str) -> QgsTiledSceneLayer | None:
        layer = QgsTiledSceneLayer(f"url={url}", title, "cesiumtiles")
        if not layer.isValid():
            self.warn(self.tr("Cannot load the 3D layer: {}").format(title))
            return None
        if has_3d():
            # Drawn in 3D map views, rather than on their terrain
            layer.setRenderer3D(QgsTiledSceneLayer3DRenderer())
        return layer

    @staticmethod
    def project_layer(url: str) -> QgsTiledSceneLayer | None:
        source = f"url={url}"
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsTiledSceneLayer) and layer.source() == source:
                return layer
        return None

    def open_3d_view(self):
        """Open a 3D map view on the terrain of geo.admin.ch, with its 3D Tiles
        layers, which are added to the project unless they already are."""
        project = QgsProject.instance()
        if project.mapLayers():
            extent = self.map_canvas.extent()
            extent_crs = self.map_canvas.mapSettings().destinationCrs()
        else:
            # The layers are in EPSG:4979, the 3D view takes the CRS of the
            # project when it opens: set it now
            self.keep_swiss_crs_in_empty_project()
            project.setCrs(QgsCoordinateReferenceSystem(f"EPSG:{self.crs}"))
            extent, extent_crs = SWISS_EXTENT_LV95, LV95

        new_layers = []
        for tileset in self.tilesets():
            if self.project_layer(tileset.url) is None:
                layer = self.create_layer(tileset.title, tileset.url)
                if layer is not None:
                    new_layers.append(layer)
        if new_layers:
            project.addMapLayers(new_layers, False)
            group = project.layerTreeRoot().insertGroup(0, self.tr("Swiss 3D"))
            for layer in new_layers:
                group.addLayer(layer)

        # It shows the layers of the map, once its canvas updates them. QGIS
        # names it "3D Map 2" and so on if the name is taken
        canvas_3d = self.iface.createNewMapCanvas3D(self.tr("Swiss 3D view"))
        if canvas_3d is None:
            self.warn(self.tr("Cannot open a 3D map view"))
            return
        settings = canvas_3d.mapSettings()
        try:
            settings.setExtent(
                QgsCoordinateTransform(
                    LV95, settings.crs(), project
                ).transformBoundingBox(SWISS_EXTENT_LV95)
            )
        except QgsCsException:
            # Keep the extent of the project
            pass

        terrain = QgsTiledSceneLayer(
            f"url={TERRAIN_URL}", self.tr("Swiss terrain"), "quantizedmesh"
        )
        if terrain.isValid():
            # Kept out of the project: the terrain covers the world, the full
            # extent of the project would too. The settings of the 3D view own
            # it, they are deleted after its scene.
            terrain.setParent(settings)
            terrain_settings = QgsQuantizedMeshTerrainSettings()
            terrain_settings.setLayer(terrain)
            settings.setTerrainSettings(terrain_settings)
        else:
            self.warn(self.tr("Cannot load the terrain of the 3D view"))

        self.look_at(canvas_3d, extent, extent_crs)

    def look_at(
        self,
        canvas_3d,
        extent: QgsRectangle,
        crs: QgsCoordinateReferenceSystem,
    ):
        """Point the camera of the 3D view at the centre of the extent, from the
        side, once the height of the ground there is known."""
        project = QgsProject.instance()
        map_crs = canvas_3d.mapSettings().crs()
        try:
            extent = QgsCoordinateTransform(crs, map_crs, project).transformBoundingBox(
                extent
            )
            center = extent.center()
            center_lv95 = QgsCoordinateTransform(map_crs, LV95, project).transform(
                center
            )
        except QgsCsException:
            # Keep the camera from the top QGIS gives a new 3D view
            return
        distance = min(
            max(extent.width(), extent.height(), CAMERA_MIN_DISTANCE),
            CAMERA_MAX_DISTANCE,
        )
        LookAtGround(
            self.iface,
            canvas_3d,
            center,
            center_lv95,
            distance,
            self.map_canvas.rotation(),
        )

    def warn(self, msg: str):
        self.info(msg, Qgis.MessageLevel.Warning)
        self.message_emitted.emit(
            self.displayName(), msg, Qgis.MessageLevel.Warning, None
        )


class LookAtGround(QObject):
    """Points the camera of a 3D view at a point, from the side, once the height
    of the ground there is known. The settings of the 3D view own it and its
    request: closed, the view no longer waits for the height."""

    # Kept alive until the height arrives: QGIS makes the settings of its 3D
    # views in C++, their Python wrapper, which keeps its children alive, goes
    # as soon as Python no longer uses it
    pending: set["LookAtGround"] = set()

    def __init__(
        self,
        iface: QgisInterface,
        canvas_3d,
        center: QgsPointXY,
        center_lv95: QgsPointXY,
        distance: float,
        yaw: float,
    ):
        super().__init__(canvas_3d.mapSettings())
        # Those of the 3D views closed before their height arrived are deleted
        LookAtGround.pending = {
            look for look in LookAtGround.pending if not sip.isdeleted(look)
        }
        LookAtGround.pending.add(self)
        self.iface = iface
        self.canvas_3d = canvas_3d
        self.center = center
        self.distance = distance
        self.yaw = yaw

        params = {
            "easting": f"{center_lv95.x():.1f}",
            "northing": f"{center_lv95.y():.1f}",
            "sr": "2056",
        }
        request = QNetworkRequest(url_with_param(HEIGHT_URL, params))
        request.setRawHeader(b"User-Agent", USER_AGENT)
        self.reply = QgsNetworkAccessManager.instance().get(request)
        # Aborted if deleted first
        self.reply.setParent(self)
        self.reply.finished.connect(self.height_received)

    def height_received(self):
        LookAtGround.pending.discard(self)
        # Deletes the reply too
        self.deleteLater()
        if self.canvas_3d not in self.iface.mapCanvases3D():
            # Closed, its settings are not deleted yet
            return
        camera = self.canvas_3d.cameraController()
        if camera is None:
            return
        height = 0.0
        if self.reply.error() == QNetworkReply.NetworkError.NoError:
            try:
                height = float(json.loads(self.reply.readAll().data())["height"])
            except (ValueError, KeyError, TypeError):
                pass
        # Above the sea level (LN02), while the scene is above the ellipsoid
        # (WGS84), some 50 m higher in Switzerland: close enough to look at
        camera.setLookingAtMapPoint(
            QgsVector3D(self.center.x(), self.center.y(), height),
            self.distance,
            CAMERA_PITCH,
            self.yaw,
        )
