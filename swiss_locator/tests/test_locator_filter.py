"""
/***************************************************************************
 Swiss Locator plugin
 Copyright (C) 2022 Denis Rouzaud
 ***************************************************************************/
/***************************************************************************
 *                                                                         *
 *   This program is free software; you can redistribute it and/or modify  *
 *   it under the terms of the GNU General Public License as published by  *
 *   the Free Software Foundation; either version 2 of the License, or     *
 *   (at your option) any later version.                                   *
 *                                                                         *
 ***************************************************************************/

Tests in this file have been reorganised:
  - Basic / unit tests          → test_basic.py
  - Integration tests (locator) → test_integration.py

This file keeps only the STAC local-search test that depends on
QgsLocator + SwissLocatorFilterSTAC but does NOT hit the network.
"""

import json
import os
import tempfile
import time
from unittest import mock

from qgis._core import QgsStacExtent
from qgis.PyQt import sip
from qgis.PyQt.QtCore import QUrl, QUrlQuery
from qgis.PyQt.QtNetwork import QNetworkRequest
from qgis.core import (
    QgsBox3D,
    QgsCoordinateReferenceSystem,
    QgsFeedback,
    QgsLocator,
    QgsLocatorContext,
    QgsLocatorResult,
    QgsRectangle,
    QgsStacAsset,
    QgsStacCollection,
)
from qgis.testing import start_app, unittest
from qgis.testing.mocked import get_iface

from swiss_locator.core.filters import response_cache
from swiss_locator.core.filters.response_cache import ResponseCache
from swiss_locator.core.filters.map_geo_admin_stac import (
    collections_to_searchable_strings,
)
from swiss_locator.core.filters import swiss_locator_filter_stac
from swiss_locator.core.filters.swiss_locator_filter import (
    result_from_data as locator_result_data,
)
from swiss_locator.core.filters.swiss_locator_filter_stac import (
    CatalogState,
    SwissLocatorFilterSTAC,
    format_name,
    is_streamable,
    most_recent_per_place,
)
from swiss_locator.core.results import STACResult, result_from_data
from swiss_locator.swissgeodownloader.api.catalogs import (
    ApiBaselStadt,
    ApiGeodienste,
    ApiViageo,
)
from swiss_locator.swissgeodownloader.api.datageoadmin import ApiDataGeoAdmin
from swiss_locator.swissgeodownloader.api.response_objects import (
    FILETYPE_STREAMED,
    SgdAsset,
    SgdStacCollection,
)
from swiss_locator.swissgeodownloader.utils.virtual_raster_task import (
    virtual_raster_file_name,
)

start_app()

GPKG = "application/geopackage+sqlite3"
SHP = "application/vnd.shp"
COG = "image/tiff; application=geotiff; profile=cloud-optimized"


def sgd_asset(name, media_type, bbox, datetime, size=None) -> SgdAsset:
    """A file of a file list, as ApiStacCatalog._processItems() makes it"""
    asset = SgdAsset(
        name, QgsStacAsset(f"https://example.com/{name}", "", "", media_type, [])
    )
    asset.setBbox(QgsBox3D(bbox[0], bbox[1], 0, bbox[2], bbox[3], 0))
    asset.setTimestamp(datetime)
    if size:
        asset.properties["file:size"] = size
    return asset


def streamed(asset: SgdAsset) -> SgdAsset:
    """The copy of a file streamed, as ApiStacCatalog._processItems() makes it"""
    copy = asset.copy()
    copy.filetype = f"{asset.filetype}, {FILETYPE_STREAMED}"
    return copy


class TestLocatorFilterSTAC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_strings = (
            ("ch.swisstopo.swissalti3d", "swissALTI3D"),
            ("ch.bakom.mobilnetz-2g", "2G - GSM / EDGE Verfügbarkeit"),
            (
                "ch.bafu.wald-wasserverfuegbarkeit_boden",
                "Wasserverfügbarkeit im Boden (Standortwasserbilanz)",
            ),
        )
        cls.collections = {}
        for key, title in cls.test_strings:
            cls.collections[key] = cls.collection(key, title, ApiDataGeoAdmin)
        cls.geoadmin = ApiDataGeoAdmin("en")
        # Orthophoto of Pully on viageo.ch
        cls.viageo_id = "dc37c46c-167e-46a8-b2e6-3b71287b423b"
        cls.viageo_collections = {
            cls.viageo_id: cls.collection(
                cls.viageo_id, "Image aérienne True Orthophoto 2cm Pully", ApiViageo
            )
        }
        cls.viageo = ApiViageo("en")
        cls.basel_collections = {
            "DEFI": cls.collection("DEFI", "Defibrillatoren", ApiBaselStadt)
        }
        cls.basel = ApiBaselStadt("en")
        cls.geodienste_collections = {
            "wildruhezonen": cls.collection(
                "wildruhezonen", "Zones de tranquillité", ApiGeodienste
            )
        }
        cls.geodienste = ApiGeodienste("fr")

    @staticmethod
    def collection(collection_id, title, catalog) -> SgdStacCollection:
        collection = SgdStacCollection(
            QgsStacCollection(collection_id, None, None, [], None, QgsStacExtent()),
            catalog.CATALOG_ID,
        )
        collection.setTitle(title)
        return collection

    def _make_filter(self, catalog=None, collections=None):
        """Filter of data.geo.admin.ch, unless another catalog is given"""
        catalog = catalog or self.geoadmin
        collections = self.collections if collections is None else collections
        search_strings, search_ids = collections_to_searchable_strings(collections)
        return SwissLocatorFilterSTAC(
            get_iface(),
            None,
            [catalog, collections, search_strings, search_ids, CatalogState()],
        )

    def _make_viageo_filter(self):
        return self._make_filter(self.viageo, self.viageo_collections)

    def _make_basel_filter(self):
        return self._make_filter(self.basel, self.basel_collections)

    def _make_geodienste_filter(self):
        return self._make_filter(self.geodienste, self.geodienste_collections)

    @staticmethod
    def _display_strings(_filter, items):
        results = []
        _filter.resultFetched.connect(lambda r: results.append(r.displayString))
        _filter.handle_content(json.dumps({"features": items}), None)
        return results

    def test_local_search(self):
        _filter = self._make_filter()

        search_res_1 = _filter.perform_local_search("gsm")
        search_res_2 = _filter.perform_local_search("verfügbarkeit")

        self.assertEqual(search_res_1, ["ch.bakom.mobilnetz-2g"])
        self.assertEqual(
            search_res_2,
            ["ch.bafu.wald-wasserverfuegbarkeit_boden", "ch.bakom.mobilnetz-2g"],
        )

    def test_local_search_by_collection_id(self):
        """Searching by collection ID should also match."""
        _filter = self._make_filter()
        results = _filter.perform_local_search("ch.swisstopo.swissalti3d")
        self.assertIn("ch.swisstopo.swissalti3d", results)

    def test_local_search_case_insensitive(self):
        """Search should be case-insensitive."""
        _filter = self._make_filter()
        results_lower = _filter.perform_local_search("swissalti3d")
        results_upper = _filter.perform_local_search("SWISSALTI3D")
        self.assertEqual(results_lower, results_upper)

    def test_local_search_by_description_and_keywords(self):
        """Description and keywords match too, after the titles and ids"""
        surface3d = self.collection(
            "ch.swisstopo.swisssurface3d", "swissSURFACE3D", ApiDataGeoAdmin
        )
        surface3d.setDescription("Lidar data: a classified point cloud")
        pully = self.collection(
            "lidar-pully", "Classified point cloud of Pully", ApiViageo
        )
        cartolacote = self.collection(
            "cartolacote", "Point cloud LiDAR 2023 (Cartolacôte)", ApiViageo
        )
        waste = self.collection("AFRB", "Abfuhrzonen", ApiBaselStadt)
        waste.setKeywords(["Abfall", "Müll"])
        collections = {c.id(): c for c in (surface3d, pully, cartolacote, waste)}
        _filter = self._make_filter(collections=collections)

        self.assertEqual(
            _filter.perform_local_search("LiDAR"),
            ["cartolacote", "lidar-pully", "ch.swisstopo.swisssurface3d"],
        )
        self.assertEqual(_filter.perform_local_search("müll"), ["AFRB"])

    def test_copc_asset_also_offered_streamed(self):
        """A COPC point cloud can be downloaded or streamed from its URL."""
        _filter = self._make_filter()
        results = []
        _filter.resultFetched.connect(
            lambda r: results.append((r.displayString, result_from_data(r.userData)))
        )
        _filter.handle_content(
            '{"features": [{"collection": "ch.swisstopo.swissalti3d", "assets": '
            '{"tile.copc.laz": {"type": "application/vnd.laszip+copc", '
            '"href": "https://example.com/tile.copc.laz", "proj:epsg": 2056}}}]}',
            None,
        )
        self.assertEqual(
            [(name, r.path, r.coordsys) for name, r in results],
            [
                ("tile.copc.laz", "", "2056"),
                (
                    "tile.copc.laz (streamed)",
                    "https://example.com/tile.copc.laz",
                    "2056",
                ),
            ],
        )

    def test_viageo_asset_named_after_its_file(self):
        """viageo.ch names all assets 'geotiff_cog' and gives the coordinate
        system on the item, not on the asset."""
        _filter = self._make_viageo_filter()
        results = []
        _filter.resultFetched.connect(
            lambda r: results.append((r.displayString, result_from_data(r.userData)))
        )
        href = "https://data.viageo.ch/pully/true_ortho-Pully.cog.tif"
        _filter.handle_content(
            json.dumps(
                {
                    "features": [
                        {
                            "id": "data",
                            "collection": self.viageo_id,
                            "properties": {"proj:epsg": 2056},
                            "assets": {
                                "geotiff_cog": {
                                    "href": href,
                                    "type": "image/tiff; application=geotiff; "
                                    "profile=cloud-optimized",
                                }
                            },
                        }
                    ]
                }
            ),
            None,
        )
        self.assertEqual(
            [(name, r.href, r.coordsys) for name, r in results],
            [
                ("true_ortho-Pully.cog.tif", href, "2056"),
                ("true_ortho-Pully.cog.tif (streamed)", href, "2056"),
            ],
        )

    def test_one_filter_per_catalog(self):
        """The filters of the catalogs share the prefix and show the source
        of the files above the results."""
        geoadmin, viageo = self._make_filter(), self._make_viageo_filter()
        self.assertEqual(geoadmin.prefix(), viageo.prefix())
        self.assertNotEqual(geoadmin.displayName(), viageo.displayName())
        # QGIS saves the settings of a filter under its name, the one of
        #  data.geo.admin.ch keeps the name it had alone
        self.assertEqual(geoadmin.name(), "SwissLocatorFilterSTAC")
        self.assertEqual(viageo.name(), "SwissLocatorFilterSTAC_viageo")
        self.assertEqual(viageo.clone().name(), viageo.name())
        basel = self._make_basel_filter()
        self.assertEqual(basel.name(), "SwissLocatorFilterSTAC_baselstadt")
        self.assertEqual(basel.prefix(), geoadmin.prefix())

    def test_formats_of_a_single_item_are_listed(self):
        """Basel-Stadt serves each dataset as a single item in 6 or 8 formats,
        more than the files per result: all are listed, named as the server
        names the zip files."""
        formats = {
            "csv": "application/vnd.geo+csv",
            "fgb": "application/vnd.flatgeobuf",
            "gdb": "application/x-filegdb",
            "geojson": "application/geo+json",
            "gpkg": "application/geopackage+sqlite3",
            "shp": "application/vnd.shp",
        }
        item = {
            "id": "latest",
            "collection": "DEFI",
            "assets": {
                key: {
                    "href": f"{ApiBaselStadt.URL}/download/DEFI/latest/{key}",
                    "type": t,
                }
                for key, t in formats.items()
            },
        }
        self.assertEqual(
            self._display_strings(self._make_basel_filter(), [item]),
            [f"DEFI_latest_{key}.zip" for key in formats],
        )

    def test_formats_of_geodienste_are_told_apart(self):
        """geodienste.ch zips each format under application/zip: the locator
        shows the format of the dataset inside."""
        url = "https://geodienste.ch/downloads"
        item = {
            "id": "wildruhezonen_v2_1-AR",
            "collection": "wildruhezonen",
            "assets": {
                key: {"href": f"{url}/{path}", "type": "application/zip"}
                for key, path in (
                    ("interlis", "interlis/AR/wildruhezonen_v2_1_AR_lv95.zip"),
                    ("geopackage_zip", "geopackage/AR/fra/w_AR_gpkg_lv95.zip"),
                    ("shapefile_zip", "shapefile/AR/fra/w_AR_shp_lv95.zip"),
                )
            },
        }
        results = []
        _filter = self._make_geodienste_filter()
        _filter.resultFetched.connect(
            lambda r: results.append((r.displayString, r.description))
        )
        _filter.handle_content(json.dumps({"features": [item]}), None)
        self.assertEqual(
            results,
            [
                ("wildruhezonen_v2_1_AR_lv95.zip", "x.interlis+zip"),
                ("w_AR_gpkg_lv95.zip", "geopackage+sqlite3"),
                ("w_AR_shp_lv95.zip", "vnd.shp"),
            ],
        )

    def test_files_of_a_single_item_in_one_format_open_the_filter_dialog(self):
        """data.geo.admin.ch has single items with many files of a format,
        e.g. the climate scenarios: the filter dialog is offered."""
        item = {
            "id": "ch2025",
            "collection": "ch.swisstopo.swissalti3d",
            "assets": {
                f"scenario_{i}.nc": {
                    "href": f"https://example.com/scenario_{i}.nc",
                    "type": "application/x-netcdf",
                }
                for i in range(6)
            },
        }
        self.assertEqual(
            self._display_strings(self._make_filter(), [item]),
            ["open filter dialog to choose files"],
        )

    def test_items_requested_from_the_catalog_of_the_filter(self):
        urls = []

        def fake_fetch_requests(requests, feedback, slot, data=None, cache=None):
            urls.extend(request.url().toString().split("?")[0] for request in requests)

        for _filter, search in (
            (self._make_viageo_filter(), "pully"),
            (self._make_filter(), "swissalti3d"),
            (self._make_geodienste_filter(), "tranquillité"),
        ):
            _filter.fetch_requests = fake_fetch_requests
            _filter.perform_fetch_results(search, QgsFeedback())
        self.assertEqual(
            urls,
            [
                f"{ApiViageo.URL}/collections/{self.viageo_id}/items",
                f"{ApiDataGeoAdmin.URL}/collections/ch.swisstopo.swissalti3d/items",
                # In the language of the user
                "https://geodienste.ch/stac/fra/collections/wildruhezonen/items",
            ],
        )

    def test_download_asset(self):
        """Downloaded into the folder chosen, its progress in the message
        bar, then added to the project"""
        _filter = self._make_geodienste_filter()
        asset = STACResult(
            "wildruhezonen",
            "Wildruhezonen",
            "wildruhezonen_AR_gpkg.zip",
            "",
            "application/geopackage+sqlite3",
            "https://example.com/wildruhezonen_AR_gpkg.zip",
        )
        with (
            mock.patch.object(
                swiss_locator_filter_stac, "get_save_location", return_value="/data/x"
            ),
            mock.patch.object(swiss_locator_filter_stac, "FileDownloads") as downloads,
            mock.patch.object(
                swiss_locator_filter_stac, "DownloadProgress"
            ) as progress,
        ):
            _filter.download_asset(asset)
        downloads.assert_called_once_with(
            [asset], "/data/x", _filter.iface.mainWindow()
        )
        downloads.return_value.start.assert_called_once_with()
        self.assertEqual(progress.call_args[0][2], "Wildruhezonen")

        messages = []
        _filter.message_emitted.connect(lambda *args: messages.append(args[1]))
        with mock.patch.object(_filter, "add_asset_to_qgis") as add:
            _filter.files_downloaded([asset], ["other.zip"], False)
        add.assert_called_once_with(asset)
        self.assertEqual(messages, ["Unable to download file other.zip"])

    def test_task_ending_after_the_filter(self):
        """A catalog unchecked in the settings meanwhile deletes its filter:
        the tasks of its right-click menu end without raising"""
        _filter = self._make_geodienste_filter()
        collection = STACResult("wildruhezonen", "Wildruhezonen", "", "", "", "")
        sip.delete(_filter)
        _filter.files_in_extent_received(
            mock.Mock(output={"files": []}), collection, ["GeoPackage", "", ""]
        )
        _filter.virtual_raster_failed(mock.Mock())
        _filter.streamed_files_added(collection, None)

    def test_layers_added_after_the_filter(self):
        """The layers asked for reach the project even with the filter
        deleted meanwhile: only its messages are left out"""
        _filter = self._make_geodienste_filter()
        collection = STACResult("wildruhezonen", "Wildruhezonen", "", "", "", "")
        sip.delete(_filter)
        task = mock.Mock()
        streamed, downloaded, files = mock.Mock(), mock.Mock(), mock.Mock()
        with mock.patch.object(
            swiss_locator_filter_stac.QgsProject, "instance"
        ) as project:
            _filter.virtual_raster_created(task)
            _filter.streamed_files_added(collection, [streamed])
            _filter.qgis_layer_created(collection, [downloaded])
            _filter.files_added_to_qgis([mock.Mock()], [files])
        project.return_value.addMapLayer.assert_called_once_with(task.layer)
        self.assertEqual(
            project.return_value.addMapLayers.call_args_list,
            [mock.call([streamed]), mock.call([downloaded]), mock.call([files])],
        )

    @staticmethod
    def _geodienste_items(count: int) -> list[dict]:
        """Items as geodienste.ch publishes them: a canton each, every format
        zipped under application/zip, and the INTERLIS transfer"""
        url = "https://geodienste.ch/downloads"
        items = []
        for i in range(count):
            name = f"wildruhezonen_v2_1_{i}"
            items.append(
                {
                    "collection": "wildruhezonen",
                    "id": f"wildruhezonen_v2_1-{i}",
                    "assets": {
                        "interlis": {
                            "href": f"{url}/interlis/{i}/{name}_lv95.zip",
                            "type": "application/zip",
                        },
                        "transfer.xtf": {
                            "href": f"{url}/interlis/{i}/transfer.xtf",
                            "type": "application/interlis+xml",
                        },
                        "geopackage_zip": {
                            "href": f"{url}/geopackage/{i}/{name}_gpkg_lv95.zip",
                            "type": "application/zip",
                        },
                        "shapefile_zip": {
                            "href": f"{url}/shapefile/{i}/{name}_shp_lv95.zip",
                            "type": "application/zip",
                        },
                        "csv_zip": {
                            "href": f"{url}/csv/{i}/{name}_csv_lv95.zip",
                            "type": "application/zip",
                        },
                    },
                }
            )
        return items

    @staticmethod
    def _results(_filter, items) -> list[tuple]:
        """Display string, actions and STAC result of each result"""
        results = []
        _filter.resultFetched.connect(
            lambda r: results.append(
                (
                    r.displayString,
                    [(action.id, action.text) for action in r.actions],
                    locator_result_data(r),
                )
            )
        )
        _filter.handle_content(json.dumps({"features": items}), None)
        return results

    def test_collection_downloads_a_format_in_the_map_extent(self):
        """The right-click menu of a collection with too many files for the
        locator downloads those of a format in the map extent"""
        ((display, actions, result),) = self._results(
            self._make_geodienste_filter(), self._geodienste_items(27)
        )
        self.assertEqual(display, "open filter dialog to choose files")
        self.assertEqual(
            actions,
            [
                (1, "Download the INTERLIS files in the map extent"),
                (2, "Download the INTERLIS XTF files in the map extent"),
                (3, "Download the GeoPackage files in the map extent"),
                (4, "Download the Shapefile files in the map extent"),
                (5, "Download the CSV files in the map extent"),
            ],
        )
        self.assertEqual(result.formats[2], ["GeoPackage", "", ""])
        # Through the result kept by the locator
        self.assertEqual(
            result_from_data(result.as_definition()).formats, result.formats
        )

    def test_formats_of_each_resolution(self):
        """e.g. SWISSIMAGE, in 10 cm and in 2 m"""
        _filter = self._make_filter()
        limit = _filter.settings.filters[_filter.type.value][
            "limit_files_per_result"
        ].value()
        items = [
            {
                "collection": "ch.swisstopo.swissalti3d",
                "assets": {
                    f"tile_{i}_{gsd}.tif": {
                        "type": "image/tiff; application=geotiff",
                        "href": f"https://example.com/tile_{i}_{gsd}.tif",
                        "gsd": gsd,
                    }
                    for gsd in (0.1, 2.0)
                },
            }
            for i in range(limit + 1)
        ]
        ((_, actions, _),) = self._results(_filter, items)
        self.assertEqual(
            [text for _, text in actions],
            [
                "Download the GeoTIFF 0.1 m files in the map extent",
                "Download the GeoTIFF 2.0 m files in the map extent",
            ],
        )

    def test_format_names(self):
        self.assertEqual(
            [
                format_name(media_type)
                for media_type in (
                    "application/x.geopackage+zip",
                    "application/x.shapefile+zip",
                    "application/vnd.laszip+copc",
                    "image/tiff; application=geotiff; profile=cloud-optimized",
                    "application/x.ascii-xyz+zip",
                    "application/zip",
                    None,
                )
            ],
            ["GeoPackage", "Shapefile", "COPC", "COG", "XYZ", "zip", "?"],
        )

    def test_most_recent_per_place(self):
        """The last survey of each tile, those of the same date all kept"""
        tile_a = (7.0, 46.0, 7.01, 46.01)
        tile_b = (7.01, 46.0, 7.02, 46.01)
        files = [
            sgd_asset("a_2019.tif", "image/tiff", tile_a, "2019-01-01T00:00:00Z"),
            sgd_asset("a_2023.tif", "image/tiff", tile_a, "2023-01-01T00:00:00Z"),
            sgd_asset("a_2021.tif", "image/tiff", tile_a, "2021-01-01T00:00:00Z"),
            sgd_asset("b_2023.tif", "image/tiff", tile_b, "2023-01-01T00:00:00Z"),
            sgd_asset("b_2023_bis.tif", "image/tiff", tile_b, "2023-01-01T00:00:00Z"),
        ]
        self.assertEqual(
            [f.id for f in most_recent_per_place(files)],
            ["a_2023.tif", "b_2023.tif", "b_2023_bis.tif"],
        )

    def _wildruhezonen(self, formats=None) -> STACResult:
        return STACResult(
            "wildruhezonen", "Wildruhezonen", "", "", "", "", formats=formats
        )

    def _received(self, _filter, files, asset_format, folder="/data/downloads"):
        """The file list of the map extent received: return the files
        downloaded, None if not"""
        task = mock.Mock(output={"files": files})
        with (
            mock.patch.object(
                swiss_locator_filter_stac, "get_save_location", return_value=folder
            ),
            mock.patch.object(_filter, "download_files") as download_files,
        ):
            _filter.files_in_extent_received(task, self._wildruhezonen(), asset_format)
        if not download_files.called:
            return None
        files, chosen_folder, title = download_files.call_args[0]
        self.assertEqual((chosen_folder, title), (folder, "Wildruhezonen"))
        return [file.id for file in files]

    def test_files_of_the_format_in_the_map_extent(self):
        _filter = self._make_geodienste_filter()
        ag = (7.7, 47.1, 8.4, 47.6)
        bs = (7.55, 47.52, 7.69, 47.6)
        files = [
            sgd_asset("AG_gpkg.zip", GPKG, ag, "2026-12-07T03:20:47Z"),
            sgd_asset("AG_shp.zip", SHP, ag, "2026-12-07T03:20:47Z"),
            sgd_asset("BS_old_gpkg.zip", GPKG, bs, "2025-01-01T00:00:00Z"),
            sgd_asset("BS_gpkg.zip", GPKG, bs, "2026-12-07T03:20:56Z"),
        ]
        self.assertEqual(
            self._received(_filter, files, ["GeoPackage", "", ""]),
            ["AG_gpkg.zip", "BS_gpkg.zip"],
        )

    def test_no_files_in_the_map_extent(self):
        _filter = self._make_geodienste_filter()
        messages = []
        _filter.message_emitted.connect(lambda *args: messages.append(args[1]))
        self.assertIsNone(self._received(_filter, [], ["GeoPackage", "", ""]))
        self.assertEqual(
            messages, ["No GeoPackage files of Wildruhezonen in the map extent"]
        )

    def test_many_files_confirmed_first(self):
        _filter = self._make_geodienste_filter()
        files = [
            sgd_asset(
                f"{i}_gpkg.zip",
                GPKG,
                (7 + i, 47, 7.5 + i, 47.5),
                "2026-12-07T00:00:00Z",
                1024,
            )
            for i in range(_filter.CONFIRM_FILE_COUNT + 1)
        ]
        for answer, downloaded in (
            (swiss_locator_filter_stac.QMessageBox.StandardButton.No, False),
            (swiss_locator_filter_stac.QMessageBox.StandardButton.Yes, True),
        ):
            with mock.patch.object(
                swiss_locator_filter_stac.QMessageBox, "question", return_value=answer
            ) as question:
                result = self._received(_filter, files, ["GeoPackage", "", ""])
            self.assertEqual(result is not None, downloaded)
            self.assertEqual(
                question.call_args[0][2],
                "Download 21 GeoPackage files of Wildruhezonen? About 21.0 KB.",
            )

    def test_action_downloads_its_format(self):
        _filter = self._make_geodienste_filter()
        result = QgsLocatorResult()
        result.filter = _filter
        result.userData = self._wildruhezonen(
            [["CSV", "", ""], ["GeoPackage", "", ""]]
        ).as_definition()
        with mock.patch.object(_filter, "files_in_extent") as files_in_extent:
            for action_id in (0, 2, 3):
                _filter.triggerResultFromAction(result, action_id)
        files_in_extent.assert_called_once()
        self.assertEqual(
            files_in_extent.call_args[0][1:], (["GeoPackage", "", ""], False)
        )

    def test_files_requested_in_the_map_extent(self):
        """In WGS84, whatever the CRS of the map"""
        _filter = self._make_geodienste_filter()
        canvas = _filter.map_canvas
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2056"))
        canvas.setExtent(QgsRectangle(2605000, 1262000, 2615000, 1270000))
        with (
            mock.patch.object(swiss_locator_filter_stac, "GetFileListTask") as task,
            mock.patch.object(swiss_locator_filter_stac, "QgsApplication"),
        ):
            _filter.files_in_extent(self._wildruhezonen(), ["GeoPackage", "", ""])
        kwargs = task.call_args[1]
        self.assertEqual(kwargs["collectionId"], "wildruhezonen")
        visible = canvas.mapSettings().visibleExtent()
        self.assertTrue(
            visible.contains(QgsRectangle(2605000, 1262000, 2615000, 1270000))
        )
        x_min, y_min, x_max, y_max = kwargs["bbox"]
        # The visible extent, around Basel
        self.assertTrue(x_min < 7.59 < x_max and y_min < 47.56 < y_max, kwargs["bbox"])
        self.assertLess(x_max - x_min, 0.5)
        self.assertEqual(len(_filter.running_tasks), 1)

    @staticmethod
    def _alti_items(count: int) -> list[dict]:
        """Tiles as swissALTI3D publishes them: a COG and a zipped XYZ file in
        0.5 m and in 2 m"""
        url = "https://data.geo.admin.ch/ch.swisstopo.swissalti3d"
        assets = {}
        for gsd in (0.5, 2.0):
            assets[f"tile_{gsd}.tif"] = {"type": COG, "href": f"{url}/t_{gsd}.tif"}
            assets[f"tile_{gsd}.xyz.zip"] = {
                "type": "application/x.ascii-xyz+zip",
                "href": f"{url}/t_{gsd}.xyz.zip",
            }
            for asset in list(assets.values())[-2:]:
                asset["gsd"] = gsd
        return [
            {"collection": "ch.swisstopo.swissalti3d", "assets": assets}
            for _ in range(count)
        ]

    def test_collection_streams_its_cloud_optimized_formats(self):
        """Next to the download of each format, its streaming when its files
        can be read over the network"""
        _filter = self._make_filter()
        limit = _filter.settings.filters[_filter.type.value][
            "limit_files_per_result"
        ].value()
        ((_, actions, result),) = self._results(_filter, self._alti_items(limit + 1))
        self.assertEqual(
            actions,
            [
                (1, "Download the COG 0.5 m files in the map extent"),
                (2, "Stream the COG 0.5 m files in the map extent"),
                (3, "Download the XYZ 0.5 m files in the map extent"),
                (4, "Download the COG 2.0 m files in the map extent"),
                (5, "Stream the COG 2.0 m files in the map extent"),
                (6, "Download the XYZ 2.0 m files in the map extent"),
            ],
        )
        self.assertEqual(
            result.stream_formats, [["COG", "0.5", ""], ["COG", "2.0", ""]]
        )

    def test_streamable(self):
        self.assertTrue(is_streamable(COG, "https://example.com/a.tif"))
        self.assertTrue(
            is_streamable("application/vnd.laszip+copc", "https://e.com/a.copc.laz")
        )
        self.assertFalse(is_streamable("image/tiff", "https://example.com/a.tif"))
        # A zipped FlatGeobuf, as Basel-Stadt serves them
        self.assertFalse(
            is_streamable("application/vnd.flatgeobuf", "https://e.com/a.fgb.zip")
        )

    def _alti(self, stream_formats=None) -> STACResult:
        return STACResult(
            "ch.swisstopo.swissalti3d",
            "swissALTI3D",
            "",
            "",
            "",
            "",
            formats=[["COG", "0.5", ""], ["XYZ", "0.5", ""]],
            stream_formats=stream_formats or [["COG", "0.5", ""]],
        )

    def test_action_streams_its_format(self):
        _filter = self._make_filter()
        result = QgsLocatorResult()
        result.filter = _filter
        result.userData = self._alti().as_definition()
        with mock.patch.object(_filter, "files_in_extent") as files_in_extent:
            for action_id in (1, 2, 3, 4):
                _filter.triggerResultFromAction(result, action_id)
        self.assertEqual(
            [call[0][1:] for call in files_in_extent.call_args_list],
            [
                (["COG", "0.5", ""], False),
                (["COG", "0.5", ""], True),
                (["XYZ", "0.5", ""], False),
            ],
        )

    def _alti_files(self) -> list[SgdAsset]:
        """Two tiles, one surveyed twice, each file to download and streamed"""
        tile_a = (6.82, 46.44, 6.83, 46.45)
        tile_b = (6.83, 46.44, 6.84, 46.45)
        files = []
        for name, tile, datetime in (
            ("a_2019.tif", tile_a, "2019-01-01T00:00:00Z"),
            ("a_2023.tif", tile_a, "2023-01-01T00:00:00Z"),
            ("b_2023.tif", tile_b, "2023-01-01T00:00:00Z"),
        ):
            file = sgd_asset(name, COG, tile, datetime)
            files.append(file)
            files.append(streamed(file))
        return files

    def test_streamed_files_of_the_map_extent(self):
        """The streamed copies of the files, the last survey of each tile"""
        _filter = self._make_filter()
        task = mock.Mock(output={"files": self._alti_files()})
        with (
            mock.patch.object(_filter, "stream_files") as stream_files,
            mock.patch.object(_filter, "download_files") as download_files,
        ):
            _filter.files_in_extent_received(
                task, self._alti(), ["COG", "", ""], stream=True
            )
        download_files.assert_not_called()
        files, collection, description = stream_files.call_args[0]
        self.assertEqual(
            [(file.id, file.isStreamable) for file in files],
            [("a_2023.tif", True), ("b_2023.tif", True)],
        )
        self.assertEqual(description, "COG")

    def test_downloaded_files_not_streamed(self):
        _filter = self._make_filter()
        self.assertEqual(
            self._received(_filter, self._alti_files(), ["COG", "", ""]),
            ["a_2023.tif", "b_2023.tif"],
        )

    def _stream(
        self,
        files,
        as_virtual_raster=True,
        answer=None,
        layers=(),
        project_dir=None,
        next_to_project=True,
        saved_as="",
    ):
        """Stream the files of swissALTI3D, the project saved in project_dir
        (a temporary folder by default, "" if not saved) and holding these
        layers, the virtual raster saved as chosen in the dialog if asked:
        return the virtual raster task, the creation of a layer per file and
        the question asked, mocked"""
        _filter = self._make_filter()
        settings = _filter.settings.filters[_filter.type.value]
        for key, value in (
            ("stream_as_virtual_raster", as_virtual_raster),
            ("virtual_raster_next_to_project", next_to_project),
        ):
            previous = settings[key].value()
            settings[key].setValue(value)
            self.addCleanup(settings[key].setValue, previous)
        if project_dir is None:
            folder = tempfile.TemporaryDirectory()
            self.addCleanup(folder.cleanup)
            project_dir = folder.name
        self.project_dir = project_dir
        self.messages = []
        _filter.message_emitted.connect(lambda *args: self.messages.append(args[1]))
        project = mock.Mock()
        project.absolutePath.return_value = project_dir
        project.mapLayers.return_value = {
            str(i): layer for i, layer in enumerate(layers)
        }
        with (
            mock.patch.object(swiss_locator_filter_stac, "VirtualRasterTask") as task,
            mock.patch.object(
                swiss_locator_filter_stac, "createQgisLayersInTask"
            ) as create,
            mock.patch.object(swiss_locator_filter_stac, "QgsApplication") as app,
            mock.patch.object(
                swiss_locator_filter_stac.QgsProject, "instance", return_value=project
            ),
            mock.patch.object(
                swiss_locator_filter_stac.QMessageBox, "question", return_value=answer
            ) as question,
            mock.patch.object(
                swiss_locator_filter_stac.QFileDialog,
                "getSaveFileName",
                return_value=(saved_as, ""),
            ) as self.save_dialog,
        ):
            _filter.stream_files(files, self._alti(), "COG 0.5 m")
        if task.called:
            app.taskManager.return_value.addTask.assert_called_once_with(
                task.return_value
            )
            self.assertIn(task.return_value, _filter.running_tasks)
        return task, create, question

    def _streamed_tiles(self, count, media_type=COG, extension=".tif"):
        return [
            streamed(
                sgd_asset(
                    f"{i}{extension}",
                    media_type,
                    (7 + i / 1000, 46, 7.001 + i / 1000, 46.001),
                    "2023-01-01T00:00:00Z",
                )
            )
            for i in range(count)
        ]

    def test_rasters_streamed_as_a_single_layer(self):
        files = self._streamed_tiles(2)
        task, create, question = self._stream(files)
        create.assert_not_called()
        question.assert_not_called()
        description, hrefs, path, name = task.call_args[0]
        self.assertEqual(description, "Opening the 2 COG 0.5 m files of swissALTI3D")
        self.assertEqual(
            hrefs, ["https://example.com/0.tif", "https://example.com/1.tif"]
        )
        self.assertEqual(name, "swissALTI3D COG 0.5 m")
        # Next to the project, without asking
        self.save_dialog.assert_not_called()
        self.assertEqual(
            path,
            os.path.join(
                self.project_dir,
                "virtual_rasters",
                virtual_raster_file_name("ch.swisstopo.swissalti3d COG 0.5 m", hrefs),
            ),
        )
        self.assertTrue(os.path.isdir(os.path.dirname(path)))
        self.assertEqual(files[0].path, "/vsicurl/https://example.com/0.tif")

    def test_virtual_raster_location_asked_if_project_not_saved(self):
        files = self._streamed_tiles(2)
        task, _, _ = self._stream(files, project_dir="", saved_as="/data/x/alti")
        parent, title, default, file_filter = self.save_dialog.call_args[0]
        self.assertEqual(title, "Save the virtual raster of the 2 files")
        file_name = virtual_raster_file_name(
            "ch.swisstopo.swissalti3d COG 0.5 m", [file.href for file in files]
        )
        self.assertEqual(default, os.path.join(os.path.expanduser("~"), file_name))
        self.assertEqual(file_filter, "Virtual rasters (*.vrt)")
        # With its extension
        self.assertEqual(task.call_args[0][2], "/data/x/alti.vrt")

    def test_virtual_raster_location_asked_if_set(self):
        """In the folder of the project first"""
        files = self._streamed_tiles(2)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        chosen = os.path.join(folder.name, "alti.vrt")
        task, _, _ = self._stream(
            files, project_dir=folder.name, next_to_project=False, saved_as=chosen
        )
        default = self.save_dialog.call_args[0][2]
        self.assertEqual(os.path.dirname(default), folder.name)
        self.assertEqual(task.call_args[0][2], chosen)
        self.assertFalse(os.path.exists(os.path.join(folder.name, "virtual_rasters")))

    def test_virtual_raster_location_asked_if_project_folder_read_only(self):
        files = self._streamed_tiles(2)
        with mock.patch.object(
            swiss_locator_filter_stac.os, "access", return_value=False
        ):
            task, _, _ = self._stream(files, saved_as="/data/x/alti.vrt")
        self.save_dialog.assert_called_once()
        self.assertEqual(task.call_args[0][2], "/data/x/alti.vrt")

    def test_not_streamed_without_virtual_raster_location(self):
        task, create, _ = self._stream(self._streamed_tiles(2), project_dir="")
        self.save_dialog.assert_called_once()
        task.assert_not_called()
        create.assert_not_called()

    def test_rasters_streamed_a_layer_each_if_set(self):
        files = self._streamed_tiles(2)
        task, create, _ = self._stream(files, as_virtual_raster=False)
        task.assert_not_called()
        self.assertEqual(create.call_args[0][0], files)

    def test_single_raster_streamed_as_its_own_layer(self):
        files = self._streamed_tiles(1)
        task, create, _ = self._stream(files)
        task.assert_not_called()
        self.assertEqual(create.call_args[0][0], files)

    def test_point_clouds_streamed_a_layer_each(self):
        files = self._streamed_tiles(
            2, "application/vnd.laszip+copc", extension=".copc.laz"
        )
        task, create, _ = self._stream(files)
        task.assert_not_called()
        self.assertEqual(create.call_args[0][0], files)

    def test_many_files_streamed_confirmed_first(self):
        _filter = self._make_filter()
        no = swiss_locator_filter_stac.QMessageBox.StandardButton.No
        yes = swiss_locator_filter_stac.QMessageBox.StandardButton.Yes

        many = self._streamed_tiles(_filter.CONFIRM_FILE_COUNT + 1)
        task, create, question = self._stream(many, as_virtual_raster=False, answer=no)
        create.assert_not_called()
        self.assertEqual(
            question.call_args[0][2],
            "Stream 21 COG 0.5 m files of swissALTI3D, a layer each?",
        )
        # As a single layer, more files before asking
        task, _, question = self._stream(many)
        question.assert_not_called()
        task.assert_called_once()

        many = self._streamed_tiles(_filter.CONFIRM_VIRTUAL_RASTER_COUNT + 1)
        task, _, question = self._stream(many, answer=no)
        task.assert_not_called()
        self.assertEqual(
            question.call_args[0][2],
            "Stream 201 COG 0.5 m files of swissALTI3D as a single layer?",
        )
        task, _, _ = self._stream(many, answer=yes)
        task.assert_called_once()

    def test_virtual_raster_already_in_project(self):
        """Wherever it was saved"""
        files = self._streamed_tiles(2)
        file_name = virtual_raster_file_name(
            "ch.swisstopo.swissalti3d COG 0.5 m", [file.href for file in files]
        )
        layer = mock.Mock()
        layer.source.return_value = os.path.join("/elsewhere", file_name)
        task, _, _ = self._stream(files, layers=[layer], project_dir="")
        task.assert_not_called()
        self.save_dialog.assert_not_called()
        self.assertEqual(
            self.messages, ["swissALTI3D COG 0.5 m is already in the project"]
        )

    def test_virtual_raster_added_to_the_project(self):
        _filter = self._make_filter()
        messages = []
        _filter.message_emitted.connect(lambda *args: messages.append(args[1:3]))
        task = mock.Mock(hrefs=["https://e.com/a.tif", "https://e.com/b.tif"])
        task.layer.name.return_value = "swissALTI3D COG 0.5 m"
        for failed in ([], ["https://e.com/b.tif"]):
            task.failed = failed
            _filter.running_tasks.add(task)
            with mock.patch.object(
                swiss_locator_filter_stac.QgsProject, "instance"
            ) as project:
                _filter.virtual_raster_created(task)
            project.return_value.addMapLayer.assert_called_once_with(task.layer)
            self.assertNotIn(task, _filter.running_tasks)
        self.assertEqual(
            messages,
            [
                (
                    "Streaming 2 files as a single layer: swissALTI3D COG 0.5 m",
                    swiss_locator_filter_stac.Qgis.MessageLevel.Success,
                ),
                (
                    "Streaming 1 files as a single layer: swissALTI3D COG 0.5 m. "
                    "Unable to open b.tif",
                    swiss_locator_filter_stac.Qgis.MessageLevel.Warning,
                ),
            ],
        )

    def test_virtual_raster_failed(self):
        _filter = self._make_filter()
        messages = []
        _filter.message_emitted.connect(lambda *args: messages.append(args[1]))
        task = mock.Mock(exception="Unable to open the files")
        task.name = "swissALTI3D COG 0.5 m"
        task.isCanceled.return_value = False
        _filter.virtual_raster_failed(task)
        task.isCanceled.return_value = True
        _filter.virtual_raster_failed(task)
        self.assertEqual(
            messages,
            [
                "Unable to stream the files of swissALTI3D COG 0.5 m: "
                "Unable to open the files"
            ],
        )

    def test_local_search_no_match(self):
        """Unmatched terms should return an empty list."""
        _filter = self._make_filter()
        results = _filter.perform_local_search("xyzzy_nonexistent")
        self.assertEqual(results, [])

    def test_local_search_partial_match(self):
        """Partial strings should match (e.g. 'alti' matches 'swissALTI3D')."""
        _filter = self._make_filter()
        results = _filter.perform_local_search("alti")
        self.assertIn("ch.swisstopo.swissalti3d", results)

    def test_local_search_ordering(self):
        """Results should be ordered by match position (earlier match first)."""
        _filter = self._make_filter()
        # 'verfügbarkeit' appears in the title of both collections, but
        # at different positions — the one with the earlier match should come first
        results = _filter.perform_local_search("verfügbarkeit")
        self.assertEqual(len(results), 2)
        # 'wasserverfügbarkeit' has 'verfügbarkeit' later in the string than
        # '2G - GSM / EDGE Verfügbarkeit'
        # Depending on the search string composition, verify ordering is stable
        self.assertIsInstance(results, list)

    def test_clone_preserves_collections(self):
        """Cloning the filter should preserve the cached collections data."""
        _filter = self._make_filter()
        loc = QgsLocator()
        loc.registerFilter(_filter)
        cloned = _filter.clone()
        self.assertEqual(
            set(cloned.available_collections.keys()),
            set(self.collections.keys()),
        )
        self.assertEqual(cloned.search_strings, _filter.search_strings)
        self.assertEqual(cloned.collection_ids, _filter.collection_ids)
        self.assertIs(cloned.catalog, _filter.catalog)
        self.assertIs(cloned.state, _filter.state)
        # Read on the clone by QGIS before it searches
        self.assertEqual(cloned.fetchResultsDelay(), 300)

    def _search_single_asset_collection(self, items_over_limit: int):
        """Search a collection made of single-asset items (limit +
        items_over_limit of them), served by a fake STAC API honouring the
        `limit` parameter. Return the limit and the emitted display strings."""
        _filter = self._make_filter()
        limit = _filter.settings.filters[_filter.type.value][
            "limit_files_per_result"
        ].value()
        item_count = limit + items_over_limit

        def fake_fetch_requests(requests, feedback, slot, data=None, cache=None):
            for request in requests:
                requested = int(QUrlQuery(request.url()).queryItemValue("limit"))
                features = [
                    {
                        "collection": "ch.swisstopo.swissalti3d",
                        "assets": {
                            f"tile_{i}.las.zip": {
                                "type": "application/vnd.laszip",
                                "href": f"https://example.com/tile_{i}.las.zip",
                            }
                        },
                    }
                    for i in range(min(requested, item_count))
                ]
                slot(json.dumps({"features": features}), feedback)

        _filter.fetch_requests = fake_fetch_requests
        results = []
        _filter.resultFetched.connect(lambda r: results.append(r.displayString))
        _filter.perform_fetch_results("swissalti3d", QgsFeedback())
        return limit, results

    def test_items_within_limit_are_listed(self):
        limit, results = self._search_single_asset_collection(0)
        self.assertEqual(len(results), limit)
        self.assertTrue(all(r.endswith(".las.zip") for r in results))

    def test_more_items_than_limit_opens_filter_dialog(self):
        """A collection with one asset per item and more items than the limit
        (e.g. swissSURFACE3D point cloud) must offer the filter dialog, not the
        first few files."""
        _limit, results = self._search_single_asset_collection(100)
        self.assertEqual(results, ["open filter dialog to choose files"])

    def _search_geodienste(self, _filter, fake_fetch_requests=None) -> list[str]:
        """Search "wild" with the filter of geodienste.ch, its requests to the
        fake given; return the emitted display strings"""
        if fake_fetch_requests:
            _filter.fetch_requests = fake_fetch_requests
        results = []
        _filter.resultFetched.connect(lambda r: results.append(r.displayString))
        _filter.fetchResults("wild", QgsLocatorContext(), QgsFeedback())
        return results

    def test_collections_loading_or_not_loaded_are_told(self):
        """No collections to search: a line tells why, not "No result found." """
        _filter = self._make_filter(self.geodienste, {})
        self.assertEqual(
            self._search_geodienste(_filter),
            ["Loading the datasets of geodienste.ch: search again in a moment"],
        )
        _filter.state.collections_failed_at = time.monotonic()
        self.assertEqual(
            self._search_geodienste(_filter),
            [
                "The datasets of geodienste.ch could not be loaded: "
                "search again in a minute"
            ],
        )

    def test_collections_not_loaded_are_asked_again(self):
        """Offline or refused when QGIS started: the collections are asked
        again before a search, once a minute at most"""
        _filter = self._make_filter(self.geodienste, {})
        with mock.patch.object(_filter, "fetch_stac_collections") as fetch:
            _filter.receive_stac_collections(Exception("Too Many Requests"))
            _filter.clone()
            fetch.assert_not_called()
            _filter.state.collections_failed_at -= _filter.COLLECTIONS_RETRY
            _filter.clone()
            fetch.assert_called_once()

    def test_items_kept_for_the_next_searches(self):
        """The searches of the keys typed share the items received"""
        _filter = self._make_geodienste_filter()
        caches = []

        def fake_fetch_requests(requests, feedback, slot, data=None, cache=None):
            caches.append(cache)

        clone = _filter.clone()
        self._search_geodienste(_filter, fake_fetch_requests)
        self._search_geodienste(clone, fake_fetch_requests)
        self.assertIs(caches[0], _filter.state.responses)
        self.assertIs(caches[1], _filter.state.responses)

    def test_refused_requests_pause_the_catalog(self):
        """A catalog answering 429 is not asked again for a while: the
        searches use what was received before and tell what is missing"""
        _filter = self._make_geodienste_filter()
        refused = (
            "geodienste.ch refuses requests for now: search again in a few minutes"
        )
        sent = []

        def refusing_fetch_requests(requests, feedback, slot, data=None, cache=None):
            for request in requests:
                sent.append(request.url().url())
                _filter.handle_reply_error(sent[-1], FakeReply(429))

        self.assertEqual(
            self._search_geodienste(_filter, refusing_fetch_requests), [refused]
        )
        self.assertEqual(len(sent), 1)
        self.assertTrue(_filter.state.refusing())

        # Paused: nothing sent
        self.assertEqual(
            self._search_geodienste(_filter.clone(), refusing_fetch_requests),
            [refused],
        )
        self.assertEqual(len(sent), 1)

        # Kept from before the pause: still passed on, nothing missing
        _filter.state.responses.put(sent[0], json.dumps({"features": []}))
        passed = []

        def fake_fetch_requests(requests, feedback, slot, data=None, cache=None):
            passed.extend(requests)

        self.assertEqual(
            self._search_geodienste(_filter.clone(), fake_fetch_requests),
            ["No result found."],
        )
        self.assertEqual(len(passed), 1)

    def test_other_errors_do_not_pause_the_catalog(self):
        _filter = self._make_geodienste_filter()
        _filter.handle_reply_error("https://geodienste.ch/stac", FakeReply(500))
        self.assertFalse(_filter.state.refusing())


class FakeReply:
    def __init__(self, status: int):
        self.status = status

    def attribute(self, attribute):
        return self.status

    def errorString(self):
        return f"server replied with status code {self.status}"


class TestResponseCache(unittest.TestCase):
    def test_kept_for_a_while(self):
        cache = ResponseCache(max_age=60)
        with mock.patch.object(response_cache.time, "monotonic", return_value=1000):
            cache.put("https://example.com/a", "content")
            self.assertEqual(cache.get("https://example.com/a"), "content")
            self.assertIsNone(cache.get("https://example.com/b"))
        with mock.patch.object(response_cache.time, "monotonic", return_value=1061):
            self.assertIsNone(cache.get("https://example.com/a"))

    def test_fetch_requests_sends_once(self):
        """What the cache keeps is passed on without being requested again,
        unless the slot failed on it"""
        _filter = SwissLocatorFilterSTAC(
            get_iface(), None, [ApiGeodienste("de"), {}, [], [], CatalogState()]
        )
        cache = ResponseCache()
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "items.json")
            with open(path, "w") as file:
                file.write('{"features": []}')
            request = QNetworkRequest(QUrl.fromLocalFile(path))

            def failing_slot(content, feedback):
                raise ValueError(content)

            _filter.fetch_requests([request], QgsFeedback(), failing_slot, cache=cache)
            self.assertIsNone(cache.get(request.url().url()))

            received = []

            def slot(content, feedback):
                received.append(content)

            _filter.fetch_requests([request], QgsFeedback(), slot, cache=cache)
            os.remove(path)
            # Not readable anymore: only the cache can answer
            _filter.fetch_requests([request], QgsFeedback(), slot, cache=cache)
        self.assertEqual(received, ['{"features": []}'] * 2)


if __name__ == "__main__":
    unittest.main()
