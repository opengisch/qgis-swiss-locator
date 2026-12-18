import itertools
import unittest
from datetime import datetime
from unittest import mock

from qgis.core import (
    QgsBox3D,
    QgsGeometry,
    QgsStacAsset,
    QgsStacCollection,
    QgsStacExtent,
    QgsStacItem,
)
from qgis.testing import start_app

from swiss_locator.swissgeodownloader.api.catalogs import (
    ApiBaselStadt,
    ApiGeodienste,
    ApiViageo,
)
from swiss_locator.swissgeodownloader.api.response_objects import SgdStacCollection
from swiss_locator.swissgeodownloader.api.stac_catalog import ApiStacCatalog
from swiss_locator.swissgeodownloader.utils.filter_utils import currentFileByBbox

start_app()

COPC = "application/vnd.laszip+copc"
ZIP = "application/zip"
XTF = "application/interlis+xml"


class FakeTask:
    @staticmethod
    def isCanceled():
        return False


def viageoTile(name: str, x: float) -> QgsStacItem:
    """A point cloud tile as viageo.ch publishes it: the asset is named after
    its format and the coordinate system is given on the item."""
    item = QgsStacItem(
        name,
        "1.1.0",
        QgsGeometry(),
        {"datetime": "2012-11-15T00:00:00Z", "proj:epsg": 2056},
        [],
        {},
        QgsBox3D(x, 46.50, None, x + 0.01, 46.51, None),
    )
    href = f"https://data.viageo.ch/pully/{name}.copc.laz"
    item.setAssets({"laz_copc": QgsStacAsset(href, "", "", COPC, [])})
    return item


def geodiensteCanton(canton: str, transfers: int = 1) -> QgsStacItem:
    """The wildlife rest zones of a canton as geodienste.ch publishes them:
    each format zipped under application/zip, and the INTERLIS transfers."""
    item = QgsStacItem(
        f"wildruhezonen_v2_1-{canton}",
        "1.0.0",
        QgsGeometry(),
        {"datetime": "2023-09-29T10:02:08Z", "title": f"Wildruhezonen - {canton}"},
        [],
        {},
        QgsBox3D(9.19, 47.24, None, 9.63, 47.46, None),
    )
    url = "https://geodienste.ch/downloads"
    name = f"wildruhezonen_v2_1_{canton}"
    assets = {
        "interlis": (f"interlis/wildruhezonen/{canton}/{name}_lv95.zip", ZIP),
        "geopackage_zip": (
            f"geopackage/wildruhezonen/{canton}/deu/{name}_gpkg_lv95.zip",
            ZIP,
        ),
        "shapefile_zip": (
            f"shapefile/wildruhezonen/{canton}/deu/{name}_shp_lv95.zip",
            ZIP,
        ),
        "csv_zip": (f"csv/wildruhezonen/{canton}/deu/{name}_csv_lv95.zip", ZIP),
    }
    for i in range(transfers):
        xtf = f"{canton}_Wildruhezonen_{i}.xtf"
        assets[xtf] = (f"interlis/wildruhezonen/{canton}/{xtf}", XTF)
    item.setAssets(
        {
            key: QgsStacAsset(f"{url}/{path}", "", "", mediaType, ["data"])
            for key, (path, mediaType) in assets.items()
        }
    )
    return item


def bildungsstand(name: str, properties: dict) -> QgsStacItem:
    """A table of the education level of the BFS on data.geo.admin.ch: of all
    Switzerland, for a year or, with datetime null, for a period"""
    item = QgsStacItem(
        name,
        "1.0.0",
        QgsGeometry(),
        properties,
        [],
        {},
        QgsBox3D(5.96, 45.82, None, 10.49, 47.81, None),
    )
    href = f"https://data.geo.admin.ch/ch.bfs.bildungsstand/{name}/{name}_2056.gpkg"
    item.setAssets(
        {
            f"{name}_2056.gpkg": QgsStacAsset(
                href, "", "", "application/geopackage+sqlite3", []
            )
        }
    )
    return item


class TestProcessItems(unittest.TestCase):
    def test_viageo_tiles(self):
        result = ApiViageo()._processItems(
            [viageoTile("2538_1150", 6.63), viageoTile("2539_1150", 6.64)],
            FakeTask(),
            "9ad6c580-94b8-4887-a2ad-3c22e91f5629",
        )
        self.assertEqual(
            [(f.id, f.filetype, f.coordsys) for f in result["files"]],
            [
                ("2538_1150.copc.laz", "vnd.laszip+copc", "2056"),
                ("2538_1150.copc.laz", "vnd.laszip+copc, streamed", "2056"),
                ("2539_1150.copc.laz", "vnd.laszip+copc", "2056"),
                ("2539_1150.copc.laz", "vnd.laszip+copc, streamed", "2056"),
            ],
        )
        self.assertEqual(result["filters"]["coordsys"], ["2056"])

    def test_basel_stadt_formats(self):
        """The URL of a file of Basel-Stadt ends with its format, the file is
        named as the server names it."""
        item = QgsStacItem(
            "latest",
            "1.0.0",
            QgsGeometry(),
            {"datetime": "2026-11-12T02:00:05Z"},
            [],
            {},
            QgsBox3D(7.55, 47.52, None, 7.63, 47.59, None),
        )
        item.setAssets(
            {
                key: QgsStacAsset(
                    f"{ApiBaselStadt.URL}/download/DEFI/latest/{key}", "", "", t, []
                )
                for key, t in (
                    ("fgb", "application/vnd.flatgeobuf"),
                    ("gpkg", "application/geopackage+sqlite3"),
                    ("shp", "application/vnd.shp"),
                )
            }
        )
        result = ApiBaselStadt()._processItems([item], FakeTask(), "DEFI")
        # The FlatGeobuf is zipped: not streamed, though QGIS 4.3 streams FlatGeobuf
        self.assertEqual(
            [(f.id, f.filetype) for f in result["files"]],
            [
                ("DEFI_latest_fgb.zip", "vnd.flatgeobuf"),
                ("DEFI_latest_gpkg.zip", "geopackage+sqlite3"),
                ("DEFI_latest_shp.zip", "vnd.shp"),
            ],
        )

    def test_geodienste_formats(self):
        """Each format of geodienste.ch is a zip under application/zip: it gets
        the media type of the dataset inside, but the INTERLIS transfer."""
        result = ApiGeodienste()._processItems(
            [geodiensteCanton("AR")], FakeTask(), "wildruhezonen"
        )
        self.assertEqual(
            sorted((f.id, f.filetype) for f in result["files"]),
            [
                ("AR_Wildruhezonen_0.xtf", "interlis+xml"),
                ("wildruhezonen_v2_1_AR_csv_lv95.zip", "csv"),
                ("wildruhezonen_v2_1_AR_gpkg_lv95.zip", "geopackage+sqlite3"),
                ("wildruhezonen_v2_1_AR_lv95.zip", "interlis+zip"),
                ("wildruhezonen_v2_1_AR_shp_lv95.zip", "vnd.shp"),
            ],
        )
        # Where they come from, which styles their layers
        self.assertEqual(
            {(f.catalogId, f.collectionId) for f in result["files"]},
            {("geodienste", "wildruhezonen")},
        )

    def test_geodienste_transfers_named_after_the_canton(self):
        """The INTERLIS transfer of each canton of the fixed points has the
        same name: each is named after its canton, as the zip files are"""
        items = []
        for canton in ("AG", "BS"):
            item = geodiensteCanton(canton)
            href = f"https://geodienste.ch/downloads/interlis/fixpunkte/{canton}/fpds2_cf8ad612.xtf"
            item.setAssets(
                {"fpds2_cf8ad612.xtf": QgsStacAsset(href, "", "", XTF, ["data"])}
            )
            items.append(item)
        result = ApiGeodienste()._processItems(items, FakeTask(), "fixpunkte")
        self.assertEqual(
            sorted(f.id for f in result["files"]),
            [
                "wildruhezonen_v2_1_AG_fpds2_cf8ad612.xtf",
                "wildruhezonen_v2_1_BS_fpds2_cf8ad612.xtf",
            ],
        )

    def test_period_when_datetime_is_null(self):
        """The table of all years has a period, the ones of each year a date"""
        result = ApiStacCatalog()._processItems(
            [
                bildungsstand(
                    "bildungsstand",
                    {
                        "datetime": None,
                        "start_datetime": "1990-12-31T00:00:00Z",
                        "end_datetime": "2023-12-31T00:00:00Z",
                    },
                ),
                bildungsstand(
                    "bildungsstand_1990", {"datetime": "1990-12-31T00:00:00Z"}
                ),
            ],
            FakeTask(),
            "ch.bfs.bildungsstand",
        )
        self.assertEqual(
            [f.timestampStr for f in result["files"]],
            ["1990-12-31 / 2023-12-31", "1990-12-31"],
        )

    def test_files_without_valid_timestamp_are_the_oldest(self):
        items = [
            bildungsstand("bildungsstand_2000", {"datetime": "2000-12-31T00:00:00Z"}),
            bildungsstand("bildungsstand_x", {"datetime": "not a date"}),
            bildungsstand("bildungsstand_y", {}),
            bildungsstand("bildungsstand_1990", {"datetime": "1990-12-31T00:00:00Z"}),
        ]
        files = ApiStacCatalog()._processItems(
            items, FakeTask(), "ch.bfs.bildungsstand"
        )["files"]
        self.assertEqual(
            [f.timestamp for f in files],
            [datetime(2000, 12, 31), None, None, datetime(1990, 12, 31)],
        )
        for order in itertools.permutations(files):
            with self.subTest([f.id for f in order]):
                current = currentFileByBbox(list(order))
                self.assertEqual(
                    [f.id for files in current.values() for f in files.values()],
                    ["bildungsstand_2000_2056.gpkg"],
                )


def rawTilePage(collection: str, number: int, nextUrl: str | None) -> dict:
    """A page of the items of a collection as the server sends it: a tile of
    SWISSIMAGE 10 cm, its resolution only in the raw asset"""
    name = f"{collection}-{number}"
    return {
        "features": [
            {
                "id": name,
                "bbox": [7.0, 46.0, 7.1, 46.1],
                "properties": {"datetime": "2020-01-01T00:00:00Z"},
                "assets": {
                    f"{name}.tif": {
                        "href": f"https://example.com/{name}.tif",
                        "type": "image/tiff; application=geotiff",
                        "gsd": 0.1,
                    }
                },
            }
        ],
        "links": [{"rel": "next", "href": nextUrl}] if nextUrl else [],
    }


class TestGetFileList(unittest.TestCase):
    def test_file_lists_at_once(self):
        """The locator shares its catalogs: a file list requested while
        another one is received keeps the resolution of its files, which
        tells the formats to download apart."""
        catalog = ApiViageo()
        bbox = [7.0, 46.0, 8.0, 47.0]
        other = {}

        def fetch(task, url, *args, **kwargs):
            url = url.toString() if hasattr(url, "toString") else url
            if "collections/second" in url:
                return rawTilePage("second", 1, None)
            if url == "https://example.com/first/page2":
                # As another task would, between the pages of the first
                other.update(catalog.getFileList(FakeTask(), "second", bbox))
                return rawTilePage("first", 2, None)
            return rawTilePage("first", 1, "https://example.com/first/page2")

        with mock.patch(
            "swiss_locator.swissgeodownloader.api.stac_client.fetch", fetch
        ):
            first = catalog.getFileList(FakeTask(), "first", bbox)

        self.assertEqual(
            [(f.id, f.resolution) for f in first["files"]],
            [("first-1.tif", "0.1"), ("first-2.tif", "0.1")],
        )
        self.assertEqual(
            [(f.id, f.resolution) for f in other["files"]], [("second-1.tif", "0.1")]
        )


class TestGeodienste(unittest.TestCase):
    def test_language(self):
        """The catalog in German, French or Italian, in German otherwise"""
        self.assertEqual(
            [ApiGeodienste(locale).URL for locale in ("de", "fr", "it", "en", "rm")],
            [
                f"https://geodienste.ch/stac/{language}"
                for language in ("deu", "fra", "ita", "deu", "deu")
            ],
        )
        self.assertEqual(
            ApiGeodienste("fr").stacClient.url, "https://geodienste.ch/stac/fra"
        )

    def test_size_requested_once_per_format(self):
        """A canton of the cadastral survey has a file per municipality, in
        the same format: the size of one of them is requested."""
        catalog = ApiGeodienste()
        catalog.stacClient.fetchItems = lambda *args: [
            geodiensteCanton("AR", transfers=20)
        ]
        collection = SgdStacCollection(
            QgsStacCollection("wildruhezonen", None, None, [], None, QgsStacExtent()),
            ApiGeodienste.CATALOG_ID,
        )
        header = mock.Mock()
        header.hasRawHeader.return_value = True
        header.rawHeader.return_value = b"1000"
        with mock.patch(
            "swiss_locator.swissgeodownloader.api.stac_catalog.fetch",
            return_value=header,
        ) as fetch:
            catalog.analyseCollectionItems(FakeTask(), collection)
        self.assertEqual(fetch.call_count, 5)
        self.assertEqual(
            sorted(collection.avgSize()),
            [
                "application/geopackage+sqlite3",
                "application/interlis+xml",
                "application/vnd.shp",
                "application/x.interlis+zip",
                "text/csv",
            ],
        )


if __name__ == "__main__":
    unittest.main()
