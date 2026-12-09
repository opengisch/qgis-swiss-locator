"""
Streamed rasters as a single layer: a GDAL virtual raster (VRT) listing their
URLs, written in the profile folder, where a saved project finds it again.
"""

import hashlib
import os
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import quote

from osgeo import gdal
from qgis.PyQt.QtCore import QCoreApplication
from qgis.core import QgsApplication, QgsRasterLayer, QgsTask

# As the GDAL provider of the processing does it in QGIS
gdal.UseExceptions()

# Files opened at once: opening one over the network takes 0.1 to 0.3 s,
#  mostly waiting for the server, e.g. 1 s for 100 tiles instead of 30 s
OPEN_THREADS = 16


def virtual_raster_dir() -> str:
    profile_dir = QgsApplication.qgisSettingsDirPath() or tempfile.gettempdir()
    return os.path.join(profile_dir, "swiss_locator", "virtual_rasters")


def virtual_raster_path(name: str, hrefs: list[str]) -> str:
    """The same files give the same path: streaming them again rewrites it"""
    digest = hashlib.sha1("\n".join(sorted(hrefs)).encode()).hexdigest()[:10]
    stem = re.sub(r"[^\w.-]+", "_", name).strip("_") or "files"
    return os.path.join(virtual_raster_dir(), f"{stem}_{digest}.vrt")


def streamed_source(href: str) -> str:
    """The GDAL path of a file read over the network. With empty_dir, GDAL
    does not look for the files next to it (.ovr, .msk, .aux.xml), a request
    each, which it does one file after the other: 95 s instead of 0.1 s to
    build the virtual raster of 100 tiles."""
    return f"/vsicurl?empty_dir=yes&url={quote(href, safe='')}"


def open_dataset(source: str):
    try:
        return gdal.Open(source)
    except RuntimeError:
        return None


class VirtualRasterTask(QgsTask):
    """Opens the files in parallel, writes their virtual raster, then creates
    its layer, in this task too since QGIS reads statistics of the files to
    stretch the colours. The layer is moved to the main thread, to be added to
    the project in the main thread."""

    def __init__(self, description: str, hrefs: list[str], path: str, name: str):
        super().__init__(description, QgsTask.Flag.CanCancel)
        self.hrefs = hrefs
        self.path = path
        self.name = name
        self.layer: QgsRasterLayer | None = None
        # The files that could not be opened, left out
        self.failed: list[str] = []
        self.exception = None

    def run(self):
        sources = [streamed_source(href) for href in self.hrefs]
        datasets = {}
        with ThreadPoolExecutor(OPEN_THREADS) as executor:
            futures = {executor.submit(open_dataset, s): s for s in sources}
            for done, future in enumerate(as_completed(futures), 1):
                if self.isCanceled():
                    executor.shutdown(cancel_futures=True)
                    return False
                datasets[futures[future]] = future.result()
                self.setProgress(90 * done / len(sources))

        # In the order of the files
        opened = [datasets[source] for source in sources if datasets[source]]
        self.failed = [
            href
            for href, source in zip(self.hrefs, sources, strict=True)
            if not datasets[source]
        ]
        if not opened:
            self.exception = self.tr("Unable to open the files")
            return False

        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        try:
            vrt = gdal.BuildVRT(self.path, opened)
        except RuntimeError as e:
            self.exception = str(e)
            return False
        # Written when closed, Dataset.Close() needs GDAL 3.8
        del vrt
        opened.clear()
        datasets.clear()

        layer = QgsRasterLayer(self.path, self.name, "gdal")
        if not layer.isValid():
            self.exception = self.tr("Unable to open {}").format(self.path)
            return False
        layer.moveToThread(QCoreApplication.instance().thread())
        self.layer = layer
        self.setProgress(100)
        return True
