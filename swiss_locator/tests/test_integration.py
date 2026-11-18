"""
Integration tests for Swiss Locator filters.

These tests exercise the full QGIS QgsLocator pipeline: filter registration,
network requests, signal emission, and result collection.  They require a
running X server (or xvfb) and network access.
"""

import json
import time
from unittest.mock import MagicMock

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtTest import QSignalSpy
from qgis.PyQt.QtXml import QDomDocument
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsLayout,
    QgsLocatorResult,
    QgsPointXY,
    QgsProject,
    QgsReadWriteContext,
    QgsCoordinateTransformContext,
    QgsGeocoderContext,
    QgsLocator,
    QgsLocatorContext,
)
from qgis.testing import start_app, unittest
from qgis.testing.mocked import get_iface

from swiss_locator.core.constants import TILES_3D_BASE_URL
from swiss_locator.core.filters.opendata_swiss import WMS_LAYERS_INDEX
from swiss_locator.core.filters.swiss_locator_filter_3d import (
    CAMERA_MAX_DISTANCE,
    SwissLocatorFilter3D,
    has_3d,
)
from swiss_locator.core.results import Scene3DResult, TiledSceneLayerResult
from swiss_locator.core.geocoder.swiss_geocoder import SwissGeocoder
from swiss_locator.core.filters.swiss_locator_filter_layer import (
    SwissLocatorFilterLayer,
)
from swiss_locator.core.filters.swiss_locator_filter_location import (
    SwissLocatorFilterLocation,
)
from swiss_locator.core.filters.swiss_locator_filter_feature import (
    SwissLocatorFilterFeature,
)
from swiss_locator.core.filters.swiss_locator_filter_vector_tiles import (
    SwissLocatorFilterVectorTiles,
)
from swiss_locator.core.filters.swiss_locator_filter_wmts import (
    SwissLocatorFilterWMTS,
)
from swiss_locator.map_geo_admin.layers import SEARCHABLE_LAYERS
from swiss_locator.remote_data import spec

start_app()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _run_filter(filter_instance, search, timeout=30000):
    """Run a filter through QgsLocator and return collected results.

    Each result is a dict with keys: displayString, description, group, userData.
    """
    results = []

    def got_hit(result):
        results.append(
            {
                "displayString": result.displayString,
                "description": result.description,
                "group": result.group,
                "userData": result.userData,
            }
        )

    loc = QgsLocator()
    loc.registerFilter(filter_instance)
    loc.foundResult.connect(got_hit)

    spy = QSignalSpy(loc.finished)
    loc.fetchResults(search, QgsLocatorContext())
    spy.wait(timeout)

    return results


def _user_data_type(result_dict):
    """Extract the 'type' field from a result's JSON userData."""
    try:
        return json.loads(result_dict["userData"]).get("type", "")
    except (json.JSONDecodeError, TypeError):
        return ""


# ---------------------------------------------------------------------------
# Location filter
# ---------------------------------------------------------------------------


class TestLocatorFilterLocation(unittest.TestCase):
    """Integration tests for the Location filter (geo.admin.ch search)."""

    def _search(self, text, timeout=30000):
        return _run_filter(SwissLocatorFilterLocation(get_iface()), text, timeout)

    def test_location_bern(self):
        """'Bern' should return location results."""
        results = self._search("Bern")
        real = [r for r in results if _user_data_type(r) == "LocationResult"]
        self.assertGreater(
            len(real), 0, f"Expected LocationResult for 'Bern', got: {results}"
        )

    def test_location_zurich(self):
        """'Zürich' should return location results."""
        results = self._search("Zürich")
        real = [r for r in results if _user_data_type(r) == "LocationResult"]
        self.assertGreater(len(real), 0, "Expected LocationResult for 'Zürich'")

    def test_location_result_has_bbox(self):
        """Location results should contain a valid bbox in userData."""
        results = self._search("Lausanne")
        real = [r for r in results if _user_data_type(r) == "LocationResult"]
        self.assertGreater(len(real), 0)
        data = json.loads(real[0]["userData"])
        self.assertIn("bbox", data)
        self.assertIn("point", data)

    def test_location_short_query_returns_nothing(self):
        """A single character should not trigger any results (minimum_search_length=2)."""
        results = self._search("B")
        self.assertEqual(len(results), 0)

    def test_location_no_result(self):
        """Gibberish should return 'No result found.'."""
        results = self._search("qxzqxzqxz")
        self.assertTrue(
            any("No result" in r["displayString"] for r in results),
            f"Expected 'No result found.' for gibberish, got: {results}",
        )


# ---------------------------------------------------------------------------
# Feature filter
# ---------------------------------------------------------------------------


class TestLocatorFilterFeature(unittest.TestCase):
    """Integration tests for the Feature filter (geo.admin.ch feature search)."""

    @classmethod
    def setUpClass(cls):
        SEARCHABLE_LAYERS.set_document(
            spec.wrap(
                {
                    "ch.swisstopo.amtliches-strassenverzeichnis": {
                        "de": "Amtliches Strassenverzeichnis"
                    },
                    "ch.swisstopo-vd.ortschaftenverzeichnis_plz": {
                        "de": "Amtliches Ortschaftenverzeichnis"
                    },
                }
            )
        )

    def _search(self, text, timeout=30000):
        return _run_filter(SwissLocatorFilterFeature(get_iface()), text, timeout)

    def test_feature_search(self):
        """'Bern' (4+ chars) should find features."""
        results = self._search("Bern")
        real = [r for r in results if _user_data_type(r) == "FeatureResult"]
        self.assertGreater(
            len(real), 0, f"Expected FeatureResult for 'Bern', got: {results}"
        )

    def test_feature_result_has_point(self):
        """Feature results should contain a point in userData."""
        results = self._search("Zürich")
        real = [r for r in results if _user_data_type(r) == "FeatureResult"]
        if len(real) > 0:
            data = json.loads(real[0]["userData"])
            self.assertIn("point", data)
            self.assertIn("layer", data)
            self.assertIn("feature_id", data)

    def test_feature_short_query_returns_nothing(self):
        """Queries shorter than 4 chars should not trigger results."""
        results = self._search("Be")
        self.assertEqual(len(results), 0)

    def test_feature_no_result(self):
        """Gibberish should produce 'No result found.'."""
        results = self._search("xyzzy98765qqq")
        self.assertTrue(
            any("No result" in r["displayString"] for r in results),
            f"Expected 'No result found.', got: {results}",
        )


# ---------------------------------------------------------------------------
# WMTS filter
# ---------------------------------------------------------------------------


class TestLocatorFilterWMTS(unittest.TestCase):
    """Integration test for the WMTS locator filter."""

    def _search(self, text, timeout=30000):
        return _run_filter(SwissLocatorFilterWMTS(get_iface()), text, timeout)

    def test_wmts_pixelkarte(self):
        results = self._search("pixelkarte-farbe")
        self.assertGreater(
            len(results), 0, "Expected WMTS results for 'pixelkarte-farbe'"
        )
        self.assertTrue(results[0]["displayString"].startswith("National Map"))

    def test_wmts_result_type(self):
        """WMTS results should have WMSLayerResult as userData type."""
        results = self._search("pixelkarte-farbe")
        real = [r for r in results if _user_data_type(r) == "WMSLayerResult"]
        self.assertGreater(len(real), 0)

    def test_wmts_result_has_tile_matrix_set(self):
        """WMTS results should include a tile_matrix_set."""
        results = self._search("pixelkarte-farbe")
        real = [r for r in results if _user_data_type(r) == "WMSLayerResult"]
        self.assertGreater(len(real), 0)
        data = json.loads(real[0]["userData"])
        self.assertIsNotNone(data.get("tile_matrix_set"))

    def test_wmts_swissimage(self):
        """'swissimage' should return WMTS results."""
        results = self._search("swissimage")
        real = [r for r in results if _user_data_type(r) == "WMSLayerResult"]
        self.assertGreater(len(real), 0, "Expected WMTS results for 'swissimage'")

    def test_wmts_no_result(self):
        """Gibberish should produce no real results."""
        results = self._search("xyzzy98765qqq")
        real = [r for r in results if _user_data_type(r) == "WMSLayerResult"]
        self.assertEqual(len(real), 0)


# ---------------------------------------------------------------------------
# Vector Tiles filter
# ---------------------------------------------------------------------------


class TestLocatorFilterVectorTiles(unittest.TestCase):
    """Integration tests for the Vector Tiles filter (local, no network)."""

    def _search(self, text, timeout=5000):
        return _run_filter(SwissLocatorFilterVectorTiles(get_iface()), text, timeout)

    def test_empty_search_returns_all(self):
        """Empty search (minimum_search_length=0) should return all 3 base maps."""
        results = self._search("")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        self.assertEqual(len(real), 3, f"Expected 3 vector tile layers, got: {results}")

    def test_search_base_map(self):
        """'base map' should match at least the 'Base map' entry."""
        results = self._search("base map")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        self.assertGreater(len(real), 0)
        titles = [r["displayString"] for r in real]
        self.assertIn("Base map", titles)

    def test_search_light(self):
        """'light' should match 'Light base map'."""
        results = self._search("light")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        self.assertEqual(len(real), 1)
        self.assertEqual(real[0]["displayString"], "Light base map")

    def test_search_imagery(self):
        """'imagery' should match 'Imagery base map'."""
        results = self._search("imagery")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        self.assertEqual(len(real), 1)
        self.assertEqual(real[0]["displayString"], "Imagery base map")

    def test_no_match(self):
        """A query that doesn't match any keyword returns no VectorTilesLayerResult."""
        results = self._search("xyzzy")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        self.assertEqual(len(real), 0)

    def test_result_has_url_and_style(self):
        """Each VectorTiles result should carry url and style in userData."""
        results = self._search("")
        real = [r for r in results if _user_data_type(r) == "VectorTilesLayerResult"]
        for r in real:
            data = json.loads(r["userData"])
            self.assertTrue(data.get("url"), f"Missing url in {data}")
            self.assertTrue(data.get("style"), f"Missing style in {data}")


# ---------------------------------------------------------------------------
# 3D filter
# ---------------------------------------------------------------------------


class TestLocatorFilter3D(unittest.TestCase):
    """Integration tests for the 3D filter: its searches are local, its layers
    and its 3D view load from 3d.geo.admin.ch."""

    BUILDINGS_URL = (
        f"{TILES_3D_BASE_URL}/ch.swisstopo.swissbuildings3d.3d/v1/tileset.json"
    )

    def setUp(self):
        QgsProject.instance().clear()

    def tearDown(self):
        QgsProject.instance().clear()

    def _search(self, text, timeout=5000):
        return _run_filter(SwissLocatorFilter3D(get_iface()), text, timeout)

    @staticmethod
    def _titles(results, result_type):
        return [
            r["displayString"] for r in results if _user_data_type(r) == result_type
        ]

    @staticmethod
    def _trigger(locator_filter, swiss_result):
        result = QgsLocatorResult()
        result.filter = locator_filter
        result.userData = swiss_result.as_definition()
        locator_filter.triggerResult(result)

    def test_empty_search_returns_all(self):
        results = self._search("")
        # Vegetation is drawn from QGIS 4.2
        layers = 3 if Qgis.QGIS_VERSION_INT >= 40200 else 2
        self.assertEqual(len(self._titles(results, "TiledSceneLayerResult")), layers)
        self.assertEqual(len(self._titles(results, "Scene3DResult")), int(has_3d()))

    def test_search_buildings(self):
        results = self._search("buildings")
        self.assertEqual(
            self._titles(results, "TiledSceneLayerResult"),
            ["Buildings (swissBUILDINGS3D)"],
        )
        self.assertEqual(self._titles(results, "Scene3DResult"), [])

    def test_search_terrain(self):
        results = self._search("terrain")
        self.assertEqual(self._titles(results, "TiledSceneLayerResult"), [])
        self.assertEqual(len(self._titles(results, "Scene3DResult")), int(has_3d()))

    def test_search_trees(self):
        results = self._search("trees")
        self.assertEqual(
            self._titles(results, "TiledSceneLayerResult"),
            ["Vegetation"] if Qgis.QGIS_VERSION_INT >= 40200 else [],
        )

    def test_add_layer(self):
        locator_filter = SwissLocatorFilter3D(get_iface())
        self._trigger(
            locator_filter,
            TiledSceneLayerResult(
                "ch.swisstopo.swissbuildings3d.3d", "Buildings", self.BUILDINGS_URL
            ),
        )
        layers = list(QgsProject.instance().mapLayers().values())
        self.assertEqual(len(layers), 1)
        self.assertEqual(layers[0].source(), f"url={self.BUILDINGS_URL}")
        self.assertEqual(layers[0].providerType(), "cesiumtiles")
        self.assertEqual(layers[0].renderer3D() is not None, has_3d())

    def _3d_view(self):
        """A filter whose interface opens mocked 3D views, with real settings
        made in C++, as QGIS makes them: Python only wraps them while it uses
        them. Those of a 3D layout item read from XML, deleted with the item
        at the end of the test, with the terrain and the request of the height
        they own."""
        from qgis._3d import Qgs3DMapSettings, QgsLayoutItem3DMap

        layout = QgsLayout(QgsProject.instance())
        self.addCleanup(lambda: sip.isdeleted(layout) or sip.delete(layout))
        written = QgsLayoutItem3DMap(layout)
        settings = Qgs3DMapSettings()
        settings.setCrs(QgsCoordinateReferenceSystem("EPSG:2056"))
        written.setMapSettings(settings)
        doc = QDomDocument()
        element = doc.createElement("layout")
        written.writeXml(element, doc, QgsReadWriteContext())
        item = QgsLayoutItem3DMap(layout)
        item.readXml(element.firstChildElement(), doc, QgsReadWriteContext())
        self.addCleanup(lambda: sip.isdeleted(item) or sip.delete(item))

        canvas_3d = MagicMock()
        canvas_3d.mapSettings.side_effect = item.mapSettings
        iface = get_iface()
        iface.createNewMapCanvas3D.return_value = canvas_3d
        iface.mapCanvases3D.return_value = [canvas_3d]
        return SwissLocatorFilter3D(iface), iface, canvas_3d, item

    @staticmethod
    def _wait_for_camera(camera, calls=1):
        deadline = time.time() + 30
        while camera.setLookingAtMapPoint.call_count < calls and time.time() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.05)

    @unittest.skipUnless(has_3d(), "QGIS built without 3D")
    def test_open_3d_view(self):
        from qgis._3d import QgsQuantizedMeshTerrainSettings

        locator_filter, iface, canvas_3d, item = self._3d_view()
        self._trigger(locator_filter, Scene3DResult())

        project = QgsProject.instance()
        self.assertEqual(project.crs().authid(), "EPSG:2056")
        group = project.layerTreeRoot().children()[0]
        self.assertEqual(group.name(), "Swiss 3D")
        self.assertEqual(
            [node.layer().source() for node in group.findLayers()],
            [f"url={tileset.url}" for tileset in locator_filter.tilesets()],
        )
        for node in group.findLayers():
            self.assertIsNotNone(node.layer().renderer3D())
        iface.createNewMapCanvas3D.assert_called_once_with("Swiss 3D view")

        settings = item.mapSettings()
        self.assertTrue(settings.extent().contains(QgsPointXY(2600000, 1200000)))
        terrain_settings = settings.terrainSettings()
        self.assertIsInstance(terrain_settings, QgsQuantizedMeshTerrainSettings)
        terrain = terrain_settings.layer()
        self.assertTrue(terrain.isValid())
        # Its extent is the world: it would be the full extent of the project
        self.assertNotIn(terrain.id(), project.mapLayers())

        # The camera looks at the ground, once its height is known
        camera = canvas_3d.cameraController.return_value
        self._wait_for_camera(camera)
        point, distance, pitch, yaw = camera.setLookingAtMapPoint.call_args.args
        # The centre of Switzerland, in the Emmental
        self.assertAlmostEqual(point.x(), 2659500, delta=1)
        self.assertAlmostEqual(point.y(), 1185500, delta=1)
        self.assertGreater(point.z(), 500)
        # Not from the distance of all of Switzerland: QGIS would never be
        # done loading
        self.assertEqual(distance, CAMERA_MAX_DISTANCE)

    @unittest.skipUnless(has_3d(), "QGIS built without 3D")
    def test_open_3d_view_again(self):
        locator_filter, iface, canvas_3d, item = self._3d_view()
        self._trigger(locator_filter, Scene3DResult())
        self._trigger(locator_filter, Scene3DResult())

        # The layers of the project are reused
        project = QgsProject.instance()
        self.assertEqual(len(project.mapLayers()), len(locator_filter.tilesets()))
        self.assertEqual(len(project.layerTreeRoot().children()), 1)
        camera = canvas_3d.cameraController.return_value
        self._wait_for_camera(camera, calls=2)
        self.assertEqual(camera.setLookingAtMapPoint.call_count, 2)

    @unittest.skipUnless(has_3d(), "QGIS built without 3D")
    def test_3d_view_closed_before_the_height_arrives(self):
        locator_filter, iface, canvas_3d, item = self._3d_view()
        self._trigger(locator_filter, Scene3DResult())

        # Closed: its settings, deleted with the item, own the request of the
        # height
        sip.delete(item)
        iface.mapCanvases3D.return_value = []
        deadline = time.time() + 3
        while time.time() < deadline:
            QCoreApplication.processEvents()
            time.sleep(0.05)
        canvas_3d.cameraController.assert_not_called()


# ---------------------------------------------------------------------------
# Layer filter (geo.admin + opendata.swiss)
# ---------------------------------------------------------------------------


class TestLocatorFilterLayer(unittest.TestCase):
    """Integration test for the Layer locator filter (geo.admin + opendata.swiss)."""

    @classmethod
    def setUpClass(cls):
        WMS_LAYERS_INDEX.set_document(
            spec.wrap(
                {
                    "services": [
                        {
                            "url": "https://wms.example.ch/zug",
                            "version": "1.3.0",
                            "title": "Geoportal Kanton Zug",
                            "layers": [
                                ["zg_naturschutz", "Naturschutzgebiete"],
                                ["zg_naturschutz_objekte", "Naturschutzobjekte"],
                            ],
                        }
                    ]
                }
            )
        )

    def _search(self, text, timeout=30000):
        return _run_filter(SwissLocatorFilterLayer(get_iface()), text, timeout)

    # -- geo.admin.ch results ------------------------------------------------

    def test_geoadmin_search(self):
        """Searching 'pixelkarte' should return geo.admin layers."""
        results = self._search("pixelkarte")
        geoadmin = [r for r in results if r["group"] == "Swiss Geoportal"]
        self.assertGreater(
            len(geoadmin),
            0,
            f"Expected geo.admin results for 'pixelkarte', got: {results}",
        )

    def test_geoadmin_result_type(self):
        """geo.admin layer results should be WMSLayerResult."""
        results = self._search("pixelkarte")
        geoadmin = [
            r
            for r in results
            if r["group"] == "Swiss Geoportal"
            and _user_data_type(r) == "WMSLayerResult"
        ]
        self.assertGreater(len(geoadmin), 0)

    # -- opendata.swiss results from the published WMS layers index ----------

    def test_opendata_swiss_layer_by_name(self):
        """A layer of the index is found by its name."""
        results = self._search("zg_naturschutz")
        opendata = [r for r in results if r["group"] == "opendata.swiss"]
        self.assertEqual(
            [r["displayString"] for r in opendata],
            ["Naturschutzgebiete", "Naturschutzobjekte"],
        )
        self.assertEqual(
            opendata[0]["description"], "zg_naturschutz – Geoportal Kanton Zug"
        )
        user_data = json.loads(opendata[0]["userData"])
        self.assertEqual(user_data["type"], "WMSLayerResult")
        self.assertEqual(user_data["layer"], "zg_naturschutz")
        self.assertEqual(user_data["url"], "https://wms.example.ch/zug?VERSION%3D1.3.0")

    def test_opendata_swiss_layer_by_title(self):
        results = self._search("naturschutzobj")
        opendata = [r for r in results if r["group"] == "opendata.swiss"]
        self.assertEqual(len(opendata), 1, results)

    def test_no_result_for_gibberish(self):
        """A nonsense query should return 'No result found.'."""
        results = self._search("xyzzy12345zzz")
        self.assertTrue(
            any("No result" in r["displayString"] for r in results),
            f"Expected 'No result found.' for gibberish, got: {results}",
        )


# ---------------------------------------------------------------------------
# Geocoder (live SearchServer requests)
# ---------------------------------------------------------------------------


class TestGeocoderIntegration(unittest.TestCase):
    """Geocode real addresses with the SearchServer API."""

    def _geocode(self, address, **kwargs):
        geocoder = SwissGeocoder(**kwargs)
        return geocoder.geocodeString(
            address, QgsGeocoderContext(QgsCoordinateTransformContext())
        )

    def test_building_address_lv95(self):
        results = self._geocode("Seftigenstrasse 264, 3084 Wabern")
        self.assertGreaterEqual(len(results), 1)
        best = results[0]
        self.assertTrue(best.isValid(), best.error())
        self.assertEqual(best.additionalAttributes()["geocode_quality"], "exact")
        self.assertEqual(best.description(), "Seftigenstrasse 264 3084 Wabern")
        point = best.geometry().asPoint()
        self.assertAlmostEqual(point.x(), 2600969, delta=5)
        self.assertAlmostEqual(point.y(), 1197427, delta=5)

    def test_building_address_lv03(self):
        results = self._geocode("Rue du Stand 15, 1204 Genève", sr="21781", lang="fr")
        self.assertGreaterEqual(len(results), 1)
        best = results[0]
        self.assertTrue(best.isValid(), best.error())
        self.assertEqual(best.crs().authid(), "EPSG:21781")
        self.assertEqual(best.additionalAttributes()["geocode_quality"], "exact")
        point = best.geometry().asPoint()
        # LV03 coordinates of the building, from map.geo.admin.ch
        self.assertAlmostEqual(point.x(), 499475, delta=5)
        self.assertAlmostEqual(point.y(), 117710, delta=5)

    def test_gibberish_has_no_exact_match(self):
        results = self._geocode("xyzzy98765qqq")
        self.assertTrue(all(r.isValid() for r in results))
        self.assertFalse(
            any(r.additionalAttributes()["geocode_quality"] == "exact" for r in results)
        )


if __name__ == "__main__":
    unittest.main()
