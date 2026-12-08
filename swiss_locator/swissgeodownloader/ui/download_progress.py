from qgis.PyQt import sip
from qgis.PyQt.QtCore import QObject
from qgis.PyQt.QtWidgets import QProgressBar, QPushButton
from qgis.core import Qgis
from qgis.gui import QgsMessageBar

from swiss_locator.swissgeodownloader.api.file_downloads import FileDownloads
from swiss_locator.swissgeodownloader.utils.utilities import (
    filesizeFormatter,
    translate,
)

# Steps of the progress bars
STEPS = 1000


class DownloadProgress(QObject):
    """The progress of downloads in the message bar of QGIS, until they end:
    the file downloading, how many files out of all, how much of the file,
    and a button to cancel them."""

    def __init__(self, downloads: FileDownloads, message_bar: QgsMessageBar, title):
        # Deleted with the downloads
        super().__init__(downloads)
        self.message_bar = message_bar
        self.count = len(downloads.files)

        self.item = QgsMessageBar.createMessage(title, "")
        # Closed by the user, the message bar deletes it: the downloads go on
        self.item.destroyed.connect(self.forget_item)
        # Of a fixed width: the name of the file takes the rest
        self.files_bar = QProgressBar()
        self.files_bar.setRange(0, STEPS)
        self.files_bar.setFixedWidth(140)
        self.file_bar = QProgressBar()
        self.file_bar.setFixedWidth(180)
        self.cancel_button = QPushButton(translate("SGD", "Cancel"))
        self.cancel_button.clicked.connect(downloads.cancel)
        layout = self.item.layout()
        layout.addWidget(self.files_bar)
        layout.addWidget(self.file_bar)
        layout.addWidget(self.cancel_button)

        downloads.progressed.connect(self.show_progress)
        downloads.finished.connect(self.close)
        self.show_progress(0, "", 0, -1)
        message_bar.pushWidget(self.item, Qgis.MessageLevel.Info)

    def forget_item(self):
        self.item = None

    def show_progress(self, index: int, name: str, received: int, total: int):
        if self.item is None or sip.isdeleted(self.item):
            return
        self.item.setText(name)
        fraction = received / total if total > 0 else 0
        self.files_bar.setValue(round((index + fraction) / self.count * STEPS))
        self.files_bar.setFormat(
            translate("SGD", "File {} of {}").format(index + 1, self.count)
        )
        if total > 0:
            self.file_bar.setRange(0, STEPS)
            self.file_bar.setValue(round(fraction * STEPS))
            self.file_bar.setFormat(
                f"{filesizeFormatter(received)} / {filesizeFormatter(total)}"
            )
        else:
            # Busy until the size is known
            self.file_bar.setRange(0, 0)

    def close(self, *_):
        if self.item is not None and not sip.isdeleted(self.item):
            self.message_bar.popWidget(self.item)
