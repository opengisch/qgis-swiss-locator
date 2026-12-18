import contextlib
import functools
import json
import os
import time
from copy import deepcopy

from qgis.PyQt import sip
from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest
from qgis.PyQt.QtWidgets import QFileDialog, QMessageBox
from qgis.core import (
    QgsTask,
    QgsProject,
    QgsMapLayer,
    Qgis,
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeedback,
    QgsFileUtils,
    QgsLocatorResult,
    QgsStacAsset,
)
from qgis.gui import QgisInterface

from swiss_locator.core.constants import USER_AGENT
from swiss_locator.core.filters.filter_type import FilterType
from swiss_locator.core.filters.map_geo_admin_stac import (
    collections_to_searchable_strings,
    stac_items_url,
)
from swiss_locator.core.filters.response_cache import ResponseCache
from swiss_locator.core.filters.swiss_locator_filter import (
    SwissLocatorFilter,
    result_from_data,
)
from swiss_locator.core.results import NoResult, STACResult
from swiss_locator.swissgeodownloader.api.api_caller_task import GetFileListTask
from swiss_locator.swissgeodownloader.api.catalogs import (
    STAC_CATALOGS,
    ApiBaselStadt,
    ApiGeodienste,
    ApiViageo,
)
from swiss_locator.swissgeodownloader.api.datageoadmin import ApiDataGeoAdmin
from swiss_locator.swissgeodownloader.api.file_downloads import FileDownloads
from swiss_locator.swissgeodownloader.api.response_objects import (
    SgdAsset,
    SgdStacCollection,
)
from swiss_locator.swissgeodownloader.api.stac_catalog import API_EPSG, ApiStacCatalog
from swiss_locator.swissgeodownloader.ui.download_progress import DownloadProgress
from swiss_locator.swissgeodownloader.utils.qgis_layer_creator_task import (
    createQgisLayersInTask,
)
from swiss_locator.swissgeodownloader.utils.utilities import filesizeFormatter
from swiss_locator.swissgeodownloader.utils.virtual_raster_task import (
    VIRTUAL_RASTER_FOLDER,
    VirtualRasterTask,
    virtual_raster_file_name,
)
from swiss_locator.utils.utils import get_save_location

FILE_TYPE_ICONS = {
    "default": "/mActionAddLayer.svg",
    "zip": "/mIconZip.svg",
    "tiff": "/mActionAddRasterLayer.svg",
    "geotiff": "/mActionAddRasterLayer.svg",
    "ascii": "/mActionAddRasterLayer.svg",
    "xyz": "/mActionAddRasterLayer.svg",
    "grid": "/mActionAddRasterLayer.svg",
    "shapefile": "/mActionAddBasicShape.svg",
    "shp": "/mActionAddBasicShape.svg",
    "flatgeobuf": "/mActionAddOgrLayer.svg",
    "csv": "/mActionAddDelimitedTextLayer.svg",
    "jpeg": "/mActionAddImage.svg",
    "interlis": "/mActionAddLayer.svg",
    "filegdb": "/mActionAddOracleLayer.svg",
    "streamed": "/mActionAddRasterLayer.svg",
    "geopackage": "/mActionAddGeoPackageLayer.svg",
    "json": "/mActionAddOgrLayer.svg",
    "geojson": "/mActionAddOgrLayer.svg",
    "pdf": "/mActionTextInsideRect.svg",
    "xml": "/mActionAddHtml.svg",
    "netcdf": "/mActionAddLayer.svg",
    "kml": "mActionAddHtml.svg",
    "kmz": "/mIconZip.svg",
    "laszip": "/mIconPointCloudLayer.svg",
    "filter": "/mIndicatorFilter.svg",
}

# The name of the format of a file, from the first part of its media type
#  found, e.g. GeoPackage for application/x.geopackage+zip
FORMAT_NAMES = (
    ("geopackage", "GeoPackage"),
    ("shapefile", "Shapefile"),
    ("shp", "Shapefile"),
    ("interlis+xml", "INTERLIS XTF"),
    ("interlis", "INTERLIS"),
    ("csv", "CSV"),
    ("filegdb", "FileGDB"),
    ("flatgeobuf", "FlatGeobuf"),
    ("geo+json", "GeoJSON"),
    ("kmz", "KMZ"),
    ("kml", "KML"),
    ("dxf", "DXF"),
    ("dwg", "DWG"),
    ("copc", "COPC"),
    ("laszip", "LAZ"),
    ("las", "LAS"),
    ("cloud-optimized", "COG"),
    ("tiff", "GeoTIFF"),
    ("xyz", "XYZ"),
    ("ascii", "ASCII Grid"),
    ("netcdf", "NetCDF"),
    ("pdf", "PDF"),
    ("jpeg", "JPEG"),
    ("png", "PNG"),
)


def format_name(media_type: str | None) -> str:
    media_type = (media_type or "").lower()
    for part, name in FORMAT_NAMES:
        if part in media_type:
            return name
    # e.g. zip for application/zip
    return media_type.split(";")[0].split("/")[-1].removeprefix("x.") or "?"


def file_format(media_type: str | None, resolution, variant) -> list[str]:
    """The format of a file, as the files to download at once are chosen: its
    format, its resolution and its variant, e.g. GeoTIFF, 0.1 (m) for the
    finest SWISSIMAGE"""
    # As the file list reads them, see ApiStacCatalog._processItems()
    return [format_name(media_type), str(resolution or ""), str(variant or "")]


def is_streamable(media_type: str | None, href: str | None) -> bool:
    """Whether the file list offers a file streamed too, as
    ApiStacCatalog._processItems() does: cloud optimized and not zipped"""
    href = href or ""
    asset = QgsStacAsset(href, "", "", media_type or "", [])
    return asset.isCloudOptimized() and not href.lower().endswith(".zip")


def collection_actions(collection: STACResult) -> list[tuple[bool, list[str]]]:
    """The actions of the right-click menu of a collection, their ids from 1:
    for each format, to download its files in the map extent, then to stream
    them if they can be. Each action tells whether it streams, and the format."""
    actions = []
    for asset_format in collection.formats:
        actions.append((False, asset_format))
        if asset_format in collection.stream_formats:
            actions.append((True, asset_format))
    return actions


def most_recent_per_place(files: list[SgdAsset]) -> list[SgdAsset]:
    """The most recent files of each place, e.g. the last survey of a tile of
    swissALTI3D, in the order of the files"""
    latest = {}
    for file in files:
        # Without a bounding box, a file is its own place
        key = (file.bboxKey or file.id, file.propKey)
        kept = latest.get(key)
        if kept and file.timestamp and kept[0].timestamp:
            if file.timestamp > kept[0].timestamp:
                kept = None
            elif file.timestamp < kept[0].timestamp:
                continue
        latest[key] = [*(kept or []), file]
    keep = {id(file) for kept in latest.values() for file in kept}
    return [file for file in files if id(file) in keep]


def unless_deleted(slot):
    """For the slots called through a lambda once a task ends: PyQt does not
    disconnect a lambda when the filter is deleted, e.g. its catalog unchecked
    in the settings meanwhile, which would raise. Those that add layers check
    for themselves, once the layers asked for are added."""

    @functools.wraps(slot)
    def wrapper(self, *args, **kwargs):
        if sip.isdeleted(self):
            return None
        return slot(self, *args, **kwargs)

    return wrapper


class CatalogState:
    """What the filter of a catalog shares with its clones, which search in
    other threads"""

    # Seconds without requests to a catalog that refused them as too many
    PAUSE = 300

    def __init__(self):
        # The first files of each collection, asked for at each key typed
        self.responses = ResponseCache()
        # When the collections could not be loaded, None while they load
        self.collections_failed_at: float | None = None
        self.refused_until = 0.0

    def refuse(self):
        self.refused_until = time.monotonic() + self.PAUSE

    def refusing(self) -> bool:
        return time.monotonic() < self.refused_until


class SwissLocatorFilterSTAC(SwissLocatorFilter):
    """
    Handles filtering and downloading files from a STAC data catalog: the
    Swiss Geoportal (data.geo.admin.ch) or viageo.ch. Each catalog has its
    own filter, all with the same prefix, so the results are grouped by source.
    Since the catalogs do not provide a search endpoint to query collection
    names or titles, the search functionality is implemented by initially
    fetching all collections and storing titles and ids in a searchable list.
    """

    HEADERS = {b"User-Agent": USER_AGENT}
    # Seconds before collections that could not be loaded are asked again
    COLLECTIONS_RETRY = 60
    # More files to download or stream at once are confirmed first
    CONFIRM_FILE_COUNT = 20
    # More files streamed as a single layer are confirmed first: each takes a
    #  request when the whole layer is drawn, one after the other
    CONFIRM_VIRTUAL_RASTER_COUNT = 200

    # Catalog id, collection id
    show_filter_widget = pyqtSignal(str, str)

    def __init__(
        self,
        iface: QgisInterface = None,
        crs: str = None,
        data=None,
        catalog_id: str = ApiDataGeoAdmin.CATALOG_ID,
    ):
        super().__init__(FilterType.STAC, iface, crs)

        self.stac_fetch_task: QgsTask | None = None
        # The requests of the files in the map extent and the virtual rasters
        #  of those streamed, until they end
        self.running_tasks: set[QgsTask] = set()
        self.available_collections: dict[str, SgdStacCollection] = {}
        self.search_strings = []
        self.collection_ids = []
        # A key typed meanwhile cancels the search before it requests anything
        self.setFetchResultsDelay(300)

        if not data:
            self.state = CatalogState()
            self.catalog: ApiStacCatalog = STAC_CATALOGS[catalog_id](self.lang)
            self.fetch_stac_collections()
        else:
            # Clones share the catalog, creating the one of data.geo.admin.ch
            #  reads the geocat metadata file
            (
                self.catalog,
                self.available_collections,
                self.search_strings,
                self.collection_ids,
                self.state,
            ) = data

    def fetch_stac_collections(self):
        description = self.tr("Fetching the STAC collections of {}").format(
            self.catalog.NAME
        )
        self.info(description)
        self.state.collections_failed_at = None
        self.stac_fetch_task = QgsTask.fromFunction(
            description,
            self.catalog.getCollections,
            on_finished=self.receive_stac_collections,
        )
        QgsApplication.taskManager().addTask(self.stac_fetch_task)

    def receive_stac_collections(
        self, exception=None, stac_collections: dict[str, SgdStacCollection] = None
    ):
        if sip.isdeleted(self):
            # Deregistered meanwhile: its catalog is no longer searched
            return
        if exception or not stac_collections:
            self.info(
                self.tr("Not able to download the STAC collections of {}").format(
                    self.catalog.NAME
                )
                + f": {str(exception)}",
                Qgis.MessageLevel.Critical,
            )
            self.state.collections_failed_at = time.monotonic()
            return
        self.available_collections = stac_collections
        self.search_strings, self.collection_ids = collections_to_searchable_strings(
            self.available_collections
        )

    def clone(self):
        # Called before each search, in the main thread: the collections that
        #  could not be loaded, e.g. offline when QGIS started, are asked again
        failed_at = self.state.collections_failed_at
        if (
            failed_at is not None
            and time.monotonic() - failed_at >= self.COLLECTIONS_RETRY
        ):
            self.fetch_stac_collections()
        return SwissLocatorFilterSTAC(
            crs=self.crs,
            data=(
                self.catalog,
                self.available_collections,
                self.search_strings,
                self.collection_ids,
                self.state,
            ),
        )

    def name(self):
        # QGIS saves the settings of a filter (enabled, prefix) under its name:
        #  the filter of data.geo.admin.ch keeps the one it had on its own
        if self.catalog.CATALOG_ID == ApiDataGeoAdmin.CATALOG_ID:
            return super().name()
        return f"{super().name()}_{self.catalog.CATALOG_ID}"

    def displayName(self):
        # Shown above the results, it tells where the files come from
        display_names = {
            ApiDataGeoAdmin.CATALOG_ID: self.tr("Swiss Geoportal STAC file download"),
            ApiViageo.CATALOG_ID: self.tr("viageo.ch STAC file download"),
            ApiBaselStadt.CATALOG_ID: self.tr("Basel-Stadt STAC file download"),
            ApiGeodienste.CATALOG_ID: self.tr("geodienste.ch STAC file download"),
        }
        return display_names[self.catalog.CATALOG_ID]

    def prefix(self):
        return "chd"

    def perform_local_search(self, search_term: str):
        """Search the STAC collections by title and id, then by description
        and keywords, and return the IDs of the matching collections. Those
        matching by title or id come first, each group ordered by the match
        position.
        """
        search_term = search_term.lower()
        matches = []
        for idx, (title_and_id, details) in enumerate(self.search_strings):
            pos = title_and_id.find(search_term)
            if pos >= 0:
                matches.append((0, pos, idx))
                continue
            pos = details.find(search_term)
            if pos >= 0:
                matches.append((1, pos, idx))
        return [self.collection_ids[idx] for _, _, idx in sorted(matches)]

    def perform_fetch_results(self, search: str, feedback: QgsFeedback):
        if not self.available_collections:
            # Nothing to search: tell why rather than finding nothing
            if self.state.collections_failed_at is None:
                message = self.tr(
                    "Loading the datasets of {}: search again in a moment"
                )
            else:
                message = self.tr(
                    "The datasets of {} could not be loaded: search again in a minute"
                )
            self.tell(message.format(self.catalog.NAME))
            return

        result_limit = self.settings.filters[self.type.value]["limit"].value()
        files_per_result_limit = self.settings.filters[self.type.value][
            "limit_files_per_result"
        ].value()

        matching_collections = self.perform_local_search(search)[:result_limit]

        # For each collection, request a few items to decide whether assets can
        # be downloaded directly from the locator or a filter dialog is necessary.
        # One more item than the limit is requested to know if there are more.
        requests = []
        for collection_id in matching_collections:
            url, params = stac_items_url(
                self.catalog.URL, collection_id, files_per_result_limit + 1
            )
            requests.append(self.request_for_url(url, params, self.HEADERS))

        refusing = self.state.refusing()
        missing = False
        if refusing:
            # Only what is kept from before
            kept = [
                request
                for request in requests
                if self.state.responses.get(request.url().url()) is not None
            ]
            missing = len(kept) < len(requests)
            requests = kept

        self.fetch_requests(
            requests, feedback, self.handle_content, cache=self.state.responses
        )

        # Refused before this search or during it
        if missing or (not refusing and self.state.refusing()):
            self.tell(
                self.tr(
                    "{} refuses requests for now: search again in a few minutes"
                ).format(self.catalog.NAME)
            )

    def handle_reply_error(self, url: str, reply: QNetworkReply):
        super().handle_reply_error(url, reply)
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        if status == 429:
            # Too many requests: geodienste.ch blocks whoever insists for hours
            self.state.refuse()

    def tell(self, message: str):
        """A line among the results telling why some are missing"""
        result = QgsLocatorResult()
        result.filter = self
        result.displayString = message
        result.userData = NoResult().as_definition()
        self.result_found = True
        self.resultFetched.emit(result)

    def handle_content(self, content, feedback: QgsFeedback):
        response = json.loads(content)

        if len(response.get("features", [])) == 0:
            return

        try:
            stac_collection = self.available_collections[
                response["features"][0]["collection"]
            ]
        except KeyError:
            return

        files_per_collection_limit = self.settings.filters[self.type.value][
            "limit_files_per_result"
        ].value()
        item_count = len(response["features"])
        file_count = sum(
            [len(item["assets"].values()) for item in response["features"]]
        )
        # The files of a single item, each in its own format, are the formats to
        #  choose from: all are listed (e.g. Basel-Stadt)
        media_types = {
            self.catalog.mediaType(asset_id, asset.get("type"))
            for item in response["features"]
            for asset_id, asset in item["assets"].items()
        }
        formats_of_one_item = item_count == 1 and len(media_types) == file_count

        if formats_of_one_item or (
            item_count <= files_per_collection_limit
            and file_count <= files_per_collection_limit
        ):
            results = []
            # Analyse response and create stac result objects
            for item in response["features"]:
                # The projection extension can be on the asset or on the item
                item_epsg = item.get("properties", {}).get("proj:epsg")
                for asset_id, asset in item["assets"].items():
                    asset_result = STACResult(
                        stac_collection.id(),
                        stac_collection.title(),
                        self.catalog.fileName(
                            stac_collection.id(),
                            item.get("id"),
                            asset_id,
                            asset.get("href"),
                        ),
                        asset.get("description"),
                        self.catalog.mediaType(asset_id, asset.get("type")),
                        asset.get("href"),
                        coordsys=str(asset.get("proj:epsg") or item_epsg or ""),
                        catalog_id=self.catalog.CATALOG_ID,
                    )
                    results.append(asset_result)
                    if asset_result.is_streamable:
                        # Create a second, streamable asset object
                        asset_as_stream = deepcopy(asset_result)
                        postfix = self.tr("streamed")
                        asset_as_stream.asset_id += f" ({postfix})"
                        asset_as_stream.path = asset_result.uri().uri
                        results.append(asset_as_stream)

            # Create locator entries
            for stac_result in results:
                if stac_result.is_downloadable:
                    self.create_locator_result(
                        stac_result.collection_name,
                        stac_result.asset_id,
                        stac_result.simple_file_type,
                        stac_result.as_definition(),
                        stac_result.simple_file_type,
                    )

        else:
            # If the collection has too many items/assets, only the collection
            #  itself is listed in the locator and further filtering is done
            #  in a filter dialog. Its right-click menu downloads or streams
            #  the files of a format in the map extent, the formats those of
            #  the first items.
            formats = []
            stream_formats = []
            for item in response["features"]:
                for asset_id, asset in item["assets"].items():
                    media_type = self.catalog.mediaType(asset_id, asset.get("type"))
                    asset_format = file_format(
                        media_type, asset.get("gsd"), asset.get("geoadmin:variant")
                    )
                    if asset_format not in formats:
                        formats.append(asset_format)
                    if asset_format not in stream_formats and is_streamable(
                        media_type, asset.get("href")
                    ):
                        stream_formats.append(asset_format)
            result = STACResult(
                stac_collection.id(),
                stac_collection.title(),
                "",
                stac_collection.description(),
                "",
                "",
                formats=formats,
                stream_formats=stream_formats,
            )

            actions = []
            # 0 would trigger the result itself
            for action_id, (stream, asset_format) in enumerate(
                collection_actions(result), 1
            ):
                description = self.format_description(asset_format)
                if stream:
                    text = self.tr("Stream the {} files in the map extent")
                    icon = "mActionAddRasterLayer.svg"
                else:
                    text = self.tr("Download the {} files in the map extent")
                    icon = "mActionFileSave.svg"
                actions.append(
                    QgsLocatorResult.ResultAction(
                        action_id,
                        text.format(description),
                        QgsApplication.iconPath(icon),
                    )
                )
            self.create_locator_result(
                result.collection_name,
                self.tr("open filter dialog to choose files"),
                "",
                result.as_definition(),
                "filter",
                actions,
            )

    def create_locator_result(
        self, group, title, description, user_data, icon, actions=None
    ):
        result = QgsLocatorResult()
        result.filter = self
        result.group = group
        result.displayString = title
        result.description = description
        result.userData = user_data
        result.icon = QgsApplication.getThemeIcon(self.get_matching_result_icon(icon))
        if actions:
            result.actions = actions
        self.result_found = True
        self.resultFetched.emit(result)

    def format_description(self, asset_format: list[str]) -> str:
        """e.g. GeoTIFF 0.1 m"""
        name, resolution, variant = asset_format
        parts = [name]
        if resolution:
            parts.append(self.tr("{} m").format(resolution))
        if variant:
            parts.append(variant)
        return " ".join(parts)

    @staticmethod
    def get_matching_result_icon(file_type):
        parts = file_type.replace(".", " ").replace("+", " ").replace("-", " ").split()

        if "zip" in parts:
            return FILE_TYPE_ICONS.get("zip")

        for part in parts:
            if FILE_TYPE_ICONS.get(part):
                return FILE_TYPE_ICONS.get(part)

        return FILE_TYPE_ICONS.get("default")

    def download_asset(self, asset: STACResult):
        folder_path = get_save_location(self.tr("Choose download location"))
        if not folder_path:
            return
        self.info(f"fetching {asset.href}")
        self.download_files([asset], folder_path, asset.collection_name)

    def download_files(self, files: list, folder: str, title: str):
        """In the main thread, without blocking it, the progress in the
        message bar, then add them to the project"""
        # Of the main window: the filter can be deleted meanwhile, its
        #  slot then disconnected, and the progress has to end in any case
        downloads = FileDownloads(files, folder, self.iface.mainWindow())
        downloads.finished.connect(self.files_downloaded)
        DownloadProgress(downloads, self.iface.messageBar(), title)
        downloads.start()

    def files_downloaded(self, downloaded: list, failed: list, canceled: bool):
        if failed:
            msg = self.tr("Unable to download file {}").format(", ".join(failed))
            self.info(msg, Qgis.MessageLevel.Warning)
            self.message_emitted.emit(
                self.displayName(), msg, Qgis.MessageLevel.Warning, None
            )
        for asset in downloaded:
            if isinstance(asset, STACResult):
                self.add_asset_to_qgis(asset)
        files = [file for file in downloaded if isinstance(file, SgdAsset)]
        if files:
            createQgisLayersInTask(
                files,
                lambda layers=None, alreadyAdded=0, exception=None: (
                    self.files_added_to_qgis(files, layers, exception)
                ),
            )

    def files_added_to_qgis(
        self, files: list[SgdAsset], layers: list[QgsMapLayer] | None, exception=None
    ):
        if layers:
            QgsProject.instance().addMapLayers(layers)
        if sip.isdeleted(self):
            return
        msg = self.tr("Downloaded {} files to {}").format(
            len(files), os.path.dirname(files[0].path)
        )
        level = Qgis.MessageLevel.Success
        if exception:
            msg += ". " + self.tr("Unable to add layer to QGIS: {}").format(exception)
            level = Qgis.MessageLevel.Warning
        self.info(msg, level)
        self.message_emitted.emit(self.displayName(), msg, level, None)

    def triggerResultFromAction(self, result: QgsLocatorResult, action_id: int):
        self.clearPreviousResults()
        collection = result_from_data(result)
        if not isinstance(collection, STACResult):
            return
        actions = collection_actions(collection)
        if 0 < action_id <= len(actions):
            stream, asset_format = actions[action_id - 1]
            self.files_in_extent(collection, asset_format, stream)

    def files_in_extent(
        self, collection: STACResult, asset_format: list[str], stream: bool = False
    ):
        """Download or stream the files of a format of a collection in the map
        extent, once their list is received"""
        map_settings = self.map_canvas.mapSettings()
        transform = QgsCoordinateTransform(
            map_settings.destinationCrs(),
            QgsCoordinateReferenceSystem(API_EPSG),
            QgsProject.instance(),
        )
        extent = transform.transformBoundingBox(map_settings.visibleExtent())
        description = self.format_description(asset_format)
        task = GetFileListTask(
            self.catalog,
            self.iface.messageBar(),
            self.tr("Looking for the {} files of {} in the map extent").format(
                description, collection.collection_name
            ),
            collectionId=collection.collection_id,
            bbox=[
                extent.xMinimum(),
                extent.yMinimum(),
                extent.xMaximum(),
                extent.yMaximum(),
            ],
        )
        # Kept until it ends: its slots hold it, which PyQt could collect
        self.running_tasks.add(task)
        task.taskCompleted.connect(
            lambda: self.files_in_extent_received(
                task, collection, asset_format, stream
            )
        )
        task.taskTerminated.connect(lambda: self.running_tasks.discard(task))
        QgsApplication.taskManager().addTask(task)

    @unless_deleted
    def files_in_extent_received(
        self,
        task: QgsTask,
        collection: STACResult,
        asset_format: list[str],
        stream: bool = False,
    ):
        self.running_tasks.discard(task)
        # The file list has each file that can be streamed twice: to download
        #  it, and streamed
        files = most_recent_per_place(
            [
                file
                for file in (task.output or {}).get("files", [])
                if file.isStreamable == stream
                and file_format(file.mediaType(), file.resolution, file.category)
                == asset_format
            ]
        )
        description = self.format_description(asset_format)
        if not files:
            self.message_emitted.emit(
                self.displayName(),
                self.tr("No {} files of {} in the map extent").format(
                    description, collection.collection_name
                ),
                Qgis.MessageLevel.Info,
                None,
            )
            return

        if stream:
            self.stream_files(files, collection, description)
            return

        if len(files) > self.CONFIRM_FILE_COUNT:
            sizes = [file.properties.get("file:size") for file in files]
            question = self.tr("Download {} {} files of {}?").format(
                len(files), description, collection.collection_name
            )
            if all(isinstance(size, int) for size in sizes):
                question += " " + self.tr("About {}.").format(
                    filesizeFormatter(sum(sizes))
                )
            answer = QMessageBox.question(
                self.iface.mainWindow(), self.displayName(), question
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        folder = get_save_location(
            self.tr("Choose download location for {} files").format(len(files))
        )
        if folder:
            self.download_files(files, folder, collection.collection_name)

    def stream_files(
        self, files: list[SgdAsset], collection: STACResult, description: str
    ):
        """Add the files to the project, read over the network: rasters as a
        single layer, a virtual raster, unless the settings say otherwise,
        other files a layer each"""
        for file in files:
            file.path = file.uri().uri
        as_virtual_raster = (
            len(files) > 1
            and self.settings.filters[self.type.value][
                "stream_as_virtual_raster"
            ].value()
            and all(file.uri().layerType == "raster" for file in files)
        )
        if as_virtual_raster:
            limit = self.CONFIRM_VIRTUAL_RASTER_COUNT
            question = self.tr("Stream {} {} files of {} as a single layer?")
        else:
            limit = self.CONFIRM_FILE_COUNT
            question = self.tr("Stream {} {} files of {}, a layer each?")
        if len(files) > limit:
            answer = QMessageBox.question(
                self.iface.mainWindow(),
                self.displayName(),
                question.format(len(files), description, collection.collection_name),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        if not as_virtual_raster:
            createQgisLayersInTask(
                files,
                lambda layers=None, alreadyAdded=0, exception=None: (
                    self.streamed_files_added(collection, layers, alreadyAdded)
                ),
            )
            return

        name = f"{collection.collection_name} {description}"
        hrefs = [file.href for file in files]
        file_name = virtual_raster_file_name(
            f"{collection.collection_id} {description}", hrefs
        )
        # The same files, wherever their virtual raster was saved
        if any(
            os.path.basename(layer.source()) == file_name
            for layer in QgsProject.instance().mapLayers().values()
        ):
            self.message_emitted.emit(
                self.displayName(),
                self.tr("{} is already in the project").format(name),
                Qgis.MessageLevel.Info,
                None,
            )
            return
        path = self.virtual_raster_location(file_name, len(files))
        if not path:
            return
        task = VirtualRasterTask(
            self.tr("Opening the {} {} files of {}").format(
                len(files), description, collection.collection_name
            ),
            hrefs,
            path,
            name,
        )
        # Kept until it ends: its slots hold it, which PyQt could collect
        self.running_tasks.add(task)
        task.taskCompleted.connect(lambda: self.virtual_raster_created(task))
        task.taskTerminated.connect(lambda: self.virtual_raster_failed(task))
        QgsApplication.taskManager().addTask(task)

    def virtual_raster_location(self, file_name: str, count: int) -> str:
        """Where to save a virtual raster: next to the saved project unless
        the settings say otherwise, else where the user chooses, "" if not"""
        project_dir = QgsProject.instance().absolutePath()
        next_to_project = self.settings.filters[self.type.value][
            "virtual_raster_next_to_project"
        ].value()
        if project_dir and next_to_project:
            folder = os.path.join(project_dir, VIRTUAL_RASTER_FOLDER)
            with contextlib.suppress(OSError):
                os.makedirs(folder, exist_ok=True)
            # Asked otherwise
            if os.access(folder, os.W_OK):
                return os.path.join(folder, file_name)
        path, _ = QFileDialog.getSaveFileName(
            self.iface.mainWindow(),
            self.tr("Save the virtual raster of the {} files").format(count),
            os.path.join(project_dir or os.path.expanduser("~"), file_name),
            self.tr("Virtual rasters (*.vrt)"),
        )
        if not path:
            return ""
        return QgsFileUtils.ensureFileNameHasExtension(path, ["vrt"])

    def virtual_raster_created(self, task: VirtualRasterTask):
        self.running_tasks.discard(task)
        QgsProject.instance().addMapLayer(task.layer)
        if sip.isdeleted(self):
            return
        count = len(task.hrefs) - len(task.failed)
        msg = self.tr("Streaming {} files as a single layer: {}").format(
            count, task.layer.name()
        )
        level = Qgis.MessageLevel.Success
        if task.failed:
            msg += ". " + self.tr("Unable to open {}").format(
                ", ".join(href.rsplit("/", 1)[-1] for href in task.failed)
            )
            level = Qgis.MessageLevel.Warning
        self.info(msg, level)
        self.message_emitted.emit(self.displayName(), msg, level, None)

    @unless_deleted
    def virtual_raster_failed(self, task: VirtualRasterTask):
        self.running_tasks.discard(task)
        if task.isCanceled():
            return
        msg = self.tr("Unable to stream the files of {}: {}").format(
            task.name, task.exception
        )
        self.info(msg, Qgis.MessageLevel.Warning)
        self.message_emitted.emit(
            self.displayName(), msg, Qgis.MessageLevel.Warning, None
        )

    def streamed_files_added(
        self,
        collection: STACResult,
        layers: list[QgsMapLayer] | None,
        already_added: int = 0,
    ):
        if layers:
            QgsProject.instance().addMapLayers(layers)
        if sip.isdeleted(self):
            return
        if layers:
            msg = self.tr("Streaming {} files of {}").format(
                len(layers), collection.collection_name
            )
            level = Qgis.MessageLevel.Success
        elif already_added:
            msg = self.tr("The files of {} are already in the project").format(
                collection.collection_name
            )
            level = Qgis.MessageLevel.Info
        else:
            msg = self.tr("Unable to stream the files of {}").format(
                collection.collection_name
            )
            level = Qgis.MessageLevel.Warning
        self.info(msg, level)
        self.message_emitted.emit(self.displayName(), msg, level, None)

    def add_asset_to_qgis(self, asset: STACResult):
        if not os.path.exists(asset.path) and not asset.is_streamed:
            return

        createQgisLayersInTask(
            [asset],
            lambda layers=None, alreadyAdded=0, exception=None: self.qgis_layer_created(
                asset, layers, alreadyAdded, exception
            ),
        )

    def qgis_layer_created(
        self,
        asset: STACResult,
        layers: list[QgsMapLayer] | None = None,
        alreadyAdded: int = 0,
        exception=None,
    ):
        if layers:
            # A zip file can contain several point clouds
            QgsProject.instance().addMapLayers(layers)
        if sip.isdeleted(self):
            return
        msg = ""
        level = Qgis.MessageLevel.Info
        if layers:
            msg = self.tr("Added file {} to QGIS").format(
                ", ".join(layer.name() for layer in layers)
            )
        elif not alreadyAdded and not asset.is_streamed:
            # Downloaded files QGIS cannot open directly, such as most zip files
            msg = self.tr("Download completed: {}").format(asset.asset_id)
            level = Qgis.MessageLevel.Success
            self.message_emitted.emit(self.displayName(), msg, level, None)
        if exception:
            msg = self.tr("Unable to add layer to QGIS: {}").format(exception)
            level = Qgis.MessageLevel.Warning
            self.message_emitted.emit(self.displayName(), msg, level, None)

        self.info(msg, level)

    def open_filter_widget(self, collection: STACResult):
        self.show_filter_widget.emit(self.catalog.CATALOG_ID, collection.collection_id)
