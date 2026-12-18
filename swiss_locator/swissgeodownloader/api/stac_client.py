"""
/***************************************************************************
 SwissGeoDownloader
                                 A QGIS plugin
 This plugin lets you comfortably download swiss geo data.
                             -------------------
        begin                : 2021-03-14
        copyright            : (C) 2025 by Patricia Moll
        email                : pimoll.dev@gmail.com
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

from qgis.PyQt.QtCore import QEventLoop, QTimer, QUrl
from qgis.core import (
    QgsTask,
    QgsBox3D,
    QgsGeometry,
    QgsStacAsset,
    QgsStacCollection,
    QgsStacCollectionList,
    QgsStacController,
    QgsStacItem,
    QgsStacItemCollection,
)

from swiss_locator.swissgeodownloader.api.network_request import fetch, createUrl


class STACClient:
    CACHE: dict[str, list[QgsStacCollection]] = {}

    def __init__(self, url):
        self.url = url
        self.controller = QgsStacController()

    def fetchCollections(
        self, task: QgsTask, params: dict = None
    ) -> list[QgsStacCollection]:
        """Get a list of all available collections."""

        initUrl = createUrl(f"{self.url}/collections", params)

        if self.CACHE.get(initUrl):
            return self.CACHE.get(initUrl)

        collections = []
        url = initUrl

        while url:
            if task.isCanceled():
                raise Exception("User canceled")

            response = self._fetchCollectionsAsync(task, url)

            if not response:
                raise Exception(task.exception or "Failed to fetch collections")

            collections += response.takeCollections()
            url = None
            if (
                not params
                or not params.get("limit")
                or len(collections) < params["limit"]
            ):
                url = response.nextUrl() if not response.nextUrl().isEmpty() else None

        if len(collections) > 0:
            self.CACHE[initUrl] = collections

        return collections

    def _fetchCollectionsAsync(
        self, task: QgsTask, url: str
    ) -> QgsStacCollectionList | None:
        """Fetch collections asynchronously so the request can be cancelled
        when the task is cancelled (e.g. during QGIS shutdown)."""
        loop = QEventLoop()
        result: dict = {"response": None, "error": ""}

        def on_finished(request_id: int, error_message: str):
            if request_id != req_id:
                return
            result["error"] = error_message
            result["response"] = self.controller.takeCollections(request_id)
            loop.quit()

        self.controller.finishedCollectionsRequest.connect(on_finished)
        req_id = self.controller.fetchCollectionsAsync(QUrl(url))

        # Poll for task cancellation while waiting for the network reply
        timer = QTimer()
        timer.setInterval(200)

        def check_canceled():
            if task.isCanceled():
                self.controller.cancelPendingAsyncRequests()
                loop.quit()

        timer.timeout.connect(check_canceled)
        timer.start()

        loop.exec()

        timer.stop()
        self.controller.finishedCollectionsRequest.disconnect(on_finished)

        if task.isCanceled():
            raise Exception("User canceled")

        if result["error"]:
            task.exception = result["error"]
            raise Exception(task.exception)

        return result["response"]

    def fetchItems(
        self,
        task: QgsTask,
        collectionId: str,
        params: dict = None,
        assetProperties: dict | None = None,
    ) -> list[QgsStacItem]:
        """Fetch items from a collection. With assetProperties, the items are
        parsed from the raw response, and the properties of their assets the
        STAC controller does not parse are added to it, by item id and asset id.
        A dict of the caller, not of the client: the catalogs of the locator
        are shared, and several file lists of one can be requested at once."""

        url = createUrl(f"{self.url}/collections/{collectionId}/items", params)
        errorMsg = ""
        items: list[QgsStacItem] = []

        while url:
            if task.isCanceled():
                raise Exception("User canceled")

            if assetProperties is not None:
                rawStacItemResponse: dict = fetch(task, url)

                requestedItems = self._parseItems(
                    task, rawStacItemResponse, assetProperties
                )
                url = next(
                    (
                        link["href"]
                        for link in rawStacItemResponse["links"]
                        if link["rel"] == "next"
                    ),
                    None,
                )

            else:
                response: QgsStacItemCollection = self.controller.fetchItemCollection(
                    url, errorMsg
                )
                if errorMsg or not response:
                    task.exception = errorMsg
                    raise Exception(task.exception)

                requestedItems = response.takeItems()
                url = response.nextUrl() if not response.nextUrl().isEmpty() else None

            items += requestedItems

            if params and params.get("limit") and len(items) >= params["limit"]:
                url = None

        return items

    def _parseItems(
        self, task: QgsTask, rawStacItemResponse: dict, assetProperties: dict
    ) -> list[QgsStacItem]:
        """Parse the raw json response from the stac api into a list of items
        and assets. This is necessary because the STAC controller does not parse
         additional properties of the asset."""
        parsedItems = []
        for rawItem in rawStacItemResponse["features"]:
            if task.isCanceled():
                raise Exception("User canceled")

            bbox = None
            if len(rawItem["bbox"]) == 4:
                bbox = QgsBox3D(*rawItem["bbox"][:2], None, *rawItem["bbox"][2:], None)
            elif len(rawItem["bbox"]) == 6:
                bbox = QgsBox3D(*rawItem["bbox"])

            item = QgsStacItem(
                rawItem.get("id"),
                rawItem.get("version"),
                QgsGeometry(),  # Geometry currently isn't used
                rawItem.get("properties", {}),
                [],  # Links currently aren't used
                {},
                bbox,
            )
            assets = {}
            assetProperties[item.id()] = {}
            for assetId in rawItem.get("assets"):
                rawAsset = rawItem["assets"][assetId]
                asset = QgsStacAsset(
                    rawAsset.get("href"),
                    rawAsset.get("title"),
                    rawAsset.get("description"),
                    rawAsset.get("type"),
                    [],
                )
                assets[assetId] = asset

                # Collect any additional properties of the asset and save them
                #   separately
                for k in ["href", "title", "description", "type"]:
                    rawAsset.pop(k, None)
                assetProperties[item.id()][assetId] = rawAsset

            item.setAssets(assets)
            parsedItems.append(item)
        return parsedItems
