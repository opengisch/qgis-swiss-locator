import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from osgeo import gdal, osr
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import QgsPointXY, QgsRectangle
from qgis.testing import start_app

from swiss_locator.swissgeodownloader.utils.virtual_raster_task import (
    VirtualRasterTask,
    streamed_source,
    virtual_raster_dir,
    virtual_raster_path,
)

start_app()

# Pixels of a side of a tile, of 1 m
TILE = 10


class RangeServer:
    """Serves the files of a folder, parts of them as asked, as GDAL reads a
    cloud optimized GeoTIFF"""

    def __init__(self, folder: str):
        self.requested = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send(body=False)

            def do_GET(self):
                self.send(body=True)

            def send(self, body: bool):
                name = self.path.lstrip("/")
                server.requested.append(name)
                path = os.path.join(folder, name)
                if not os.path.isfile(path):
                    self.send_error(404)
                    return
                with open(path, "rb") as f:
                    data = f.read()
                match = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                if match:
                    start = int(match[1])
                    end = min(int(match[2] or len(data) - 1), len(data) - 1)
                    self.send_response(206)
                    self.send_header(
                        "Content-Range", f"bytes {start}-{end}/{len(data)}"
                    )
                    data = data[start : end + 1]
                else:
                    self.send_response(200)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if body:
                    self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def write_tile(path: str, x: int, y: int, value: float):
    """A tile of 1 m pixels in EPSG:2056 whose top left corner is x, y"""
    dataset = gdal.GetDriverByName("GTiff").Create(
        path, TILE, TILE, 1, gdal.GDT_Float32
    )
    dataset.SetGeoTransform((x, 1, 0, y, 0, -1))
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(2056)
    dataset.SetProjection(srs.ExportToWkt())
    band = dataset.GetRasterBand(1)
    band.SetNoDataValue(-9999)
    band.Fill(value)
    dataset = None


class TestVirtualRasterTask(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        # Four tiles, two by two, each of its own value
        self.names = []
        for row in range(2):
            for column in range(2):
                name = f"tile_{row}_{column}.tif"
                write_tile(
                    os.path.join(self.folder, name),
                    2600000 + column * TILE,
                    1200020 - row * TILE,
                    10 * row + column,
                )
                self.names.append(name)
        self.server = RangeServer(self.folder)
        self.addCleanup(self.server.stop)
        self.hrefs = [f"{self.server.url}/{name}" for name in self.names]
        self.path = os.path.join(self.folder, "out", "tiles.vrt")

    def run_task(self, hrefs) -> tuple[VirtualRasterTask, bool]:
        """Run as the task manager does, in another thread"""
        task = VirtualRasterTask("", hrefs, self.path, "Tiles")
        result = []
        thread = threading.Thread(target=lambda: result.append(task.run()))
        thread.start()
        thread.join(60)
        return task, result[0]

    def value(self, layer, x, y) -> float:
        value, ok = layer.dataProvider().sample(QgsPointXY(x, y), 1)
        self.assertTrue(ok)
        return value

    def test_tiles_as_a_single_layer(self):
        task, result = self.run_task(self.hrefs)
        self.assertTrue(result, task.exception)
        layer = task.layer
        self.assertTrue(layer.isValid())
        self.assertEqual(layer.name(), "Tiles")
        self.assertEqual(layer.providerType(), "gdal")
        self.assertEqual(layer.source(), self.path)
        self.assertEqual(layer.crs().authid(), "EPSG:2056")
        self.assertEqual(
            layer.extent(), QgsRectangle(2600000, 1200000, 2600020, 1200020)
        )
        self.assertEqual((layer.width(), layer.height()), (2 * TILE, 2 * TILE))
        # Each tile in its place
        self.assertEqual(self.value(layer, 2600005, 1200015), 0)
        self.assertEqual(self.value(layer, 2600015, 1200015), 1)
        self.assertEqual(self.value(layer, 2600005, 1200005), 10)
        self.assertEqual(self.value(layer, 2600015, 1200005), 11)
        self.assertEqual(task.failed, [])
        # For the project, in the main thread
        self.assertEqual(layer.thread(), QCoreApplication.instance().thread())

    def test_files_next_to_the_tiles_not_requested(self):
        """GDAL would look for .ovr, .msk or .aux.xml files, one request
        each, one file after the other"""
        task, result = self.run_task(self.hrefs)
        self.assertTrue(result, task.exception)
        self.assertEqual(set(self.server.requested), set(self.names))
        with open(self.path) as f:
            vrt = f.read()
        for href in self.hrefs:
            self.assertIn(streamed_source(href).replace("&", "&amp;"), vrt)

    def test_files_not_opened_left_out(self):
        missing = f"{self.server.url}/missing.tif"
        task, result = self.run_task([*self.hrefs, missing])
        self.assertTrue(result, task.exception)
        self.assertEqual(task.failed, [missing])
        self.assertEqual(task.layer.width(), 2 * TILE)

    def test_no_file_opened(self):
        task, result = self.run_task([f"{self.server.url}/missing.tif"])
        self.assertFalse(result)
        self.assertEqual(task.exception, "Unable to open the files")
        self.assertIsNone(task.layer)

    def test_canceled(self):
        task = VirtualRasterTask("", self.hrefs, self.path, "Tiles")
        task.cancel()
        self.assertFalse(task.run())
        self.assertFalse(os.path.exists(self.path))

    def test_path(self):
        """In the profile, the same for the same files"""
        path = virtual_raster_path("ch.swisstopo.swissalti3d COG 0.5 m", self.hrefs)
        self.assertEqual(os.path.dirname(path), virtual_raster_dir())
        self.assertTrue(
            os.path.basename(path).startswith("ch.swisstopo.swissalti3d_COG_0.5_m_")
        )
        self.assertTrue(path.endswith(".vrt"))
        self.assertEqual(
            virtual_raster_path(
                "ch.swisstopo.swissalti3d COG 0.5 m", list(reversed(self.hrefs))
            ),
            path,
        )
        self.assertNotEqual(
            virtual_raster_path("ch.swisstopo.swissalti3d COG 0.5 m", self.hrefs[1:]),
            path,
        )

    def test_streamed_source(self):
        self.assertEqual(
            streamed_source("https://data.geo.admin.ch/a/b c.tif?x=1&y=2"),
            "/vsicurl?empty_dir=yes&url="
            "https%3A%2F%2Fdata.geo.admin.ch%2Fa%2Fb%20c.tif%3Fx%3D1%26y%3D2",
        )


if __name__ == "__main__":
    unittest.main()
