import os

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QObject, QUrl, pyqtSignal
from qgis.core import Qgis, QgsFileDownloader

from swiss_locator.swissgeodownloader.utils.utilities import log, translate


class FileDownloads(QObject):
    """Download files one after the other into a folder, in the main thread,
    without blocking it: no other thread runs Python, no event loop waits.
    One at a time, since geodienste.ch blocks whoever asks too much at once.

    The files are SgdAsset or STACResult: their href is downloaded to their
    id in the folder, which becomes their path. It deletes itself once
    finished."""

    # Index of the file, its name, the bytes received and the bytes expected,
    #  -1 while unknown
    progressed = pyqtSignal(int, str, int, int)
    # The files downloaded, the names of those that could not be, e.g. those
    #  of geodienste.ch that need a login, and whether it was canceled
    finished = pyqtSignal(list, list, bool)

    def __init__(self, files: list, folder: str, parent: QObject | None = None):
        super().__init__(parent)
        self.files = files
        self.folder = folder
        self.index = -1
        self.downloaded = []
        self.failed: list[str] = []
        self.canceled = False
        self.running = False
        self._downloader: QgsFileDownloader | None = None
        self._errors: list[str] = []

    def start(self):
        self.running = True
        self._next()

    def cancel(self):
        self.canceled = True
        downloader = self._downloader
        if downloader is not None and not sip.isdeleted(downloader):
            # Ends with downloadExited, the partial file removed
            downloader.cancelDownload()

    def _next(self):
        self.index += 1
        if self.canceled or self.index >= len(self.files):
            self.running = False
            self.finished.emit(self.downloaded, self.failed, self.canceled)
            self.deleteLater()
            return
        file = self.files[self.index]
        file.path = os.path.join(self.folder, file.id)
        self._errors = []
        self.progressed.emit(self.index, file.id, 0, -1)
        log(translate("SGD", "Start download of {}").format(file.href))
        downloader = QgsFileDownloader(QUrl(file.href), file.path, delayStart=True)
        # It deletes itself once done, while emitting: Python must not
        #  delete it before
        sip.transferto(downloader, None)
        downloader.downloadProgress.connect(self._progress)
        downloader.downloadError.connect(self._error)
        downloader.downloadExited.connect(self._exited)
        self._downloader = downloader
        downloader.startDownload()

    def _progress(self, received: int, total: int):
        self.progressed.emit(self.index, self.files[self.index].id, received, total)

    def _error(self, errors: list[str]):
        self._errors = list(errors)

    def _exited(self):
        self._downloader = None
        file = self.files[self.index]
        if self.canceled:
            pass
        elif self._errors:
            log("\n".join(self._errors), Qgis.MessageLevel.Critical)
            self.failed.append(file.id)
        else:
            self.downloaded.append(file)
        self._next()
