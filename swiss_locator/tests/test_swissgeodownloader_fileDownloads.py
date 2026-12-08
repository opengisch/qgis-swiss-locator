import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from qgis.PyQt import sip
from qgis.PyQt.QtCore import QCoreApplication, QEvent
from qgis.PyQt.QtTest import QSignalSpy
from qgis.gui import QgsMessageBar
from qgis.testing import start_app

from swiss_locator.swissgeodownloader.api.file_downloads import FileDownloads
from swiss_locator.swissgeodownloader.ui.download_progress import DownloadProgress

start_app()

CHUNK = 64 * 1024


class File:
    """What is downloaded: an SgdAsset or a STACResult"""

    def __init__(self, server, name: str):
        self.id = name
        self.href = f"{server.url}/{name}"
        self.path = None


class Server:
    """Serves /<size>.bin, that many bytes in chunks, slowly with /slow-,
    and nothing else (404)"""

    def __init__(self):
        self.requested = []
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.lstrip("/")
                server.requested.append(name)
                slow = name.startswith("slow-")
                try:
                    size = int(name.removeprefix("slow-").removesuffix(".bin"))
                except ValueError:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(size))
                self.end_headers()
                try:
                    for start in range(0, size, CHUNK):
                        self.wfile.write(b"x" * min(CHUNK, size - start))
                        self.wfile.flush()
                        if slow:
                            time.sleep(0.05)
                except OSError:
                    # Canceled by the client
                    pass

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class TestFileDownloads(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.addCleanup(self.server.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def download(self, names: list[str], on_progress=None):
        """Download the files, return them, the downloads and the progress"""
        files = [File(self.server, name) for name in names]
        downloads = FileDownloads(files, self.folder)
        progress = []
        downloads.progressed.connect(lambda *args: progress.append(args))
        if on_progress:
            downloads.progressed.connect(on_progress)
        finished = QSignalSpy(downloads.finished)
        downloads.start()
        self.assertTrue(len(finished) or finished.wait(10000))
        return files, downloads, progress, finished[0]

    def test_one_after_the_other(self):
        files, downloads, progress, finished = self.download(["300000.bin", "1000.bin"])
        downloaded, failed, canceled = finished
        self.assertEqual(downloaded, files)
        self.assertEqual((failed, canceled), ([], False))
        self.assertFalse(downloads.running)
        for file, size in zip(files, (300000, 1000)):
            self.assertEqual(file.path, os.path.join(self.folder, file.id))
            self.assertEqual(os.path.getsize(file.path), size)
        # Each file from its start to its end, the size known
        self.assertEqual(progress[0], (0, "300000.bin", 0, -1))
        self.assertIn((0, "300000.bin", 300000, 300000), progress)
        first_of_second = progress.index((1, "1000.bin", 0, -1))
        self.assertTrue(all(index == 0 for index, *_ in progress[:first_of_second]))
        self.assertEqual(progress[-1], (1, "1000.bin", 1000, 1000))
        # Once finished, it deletes itself
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.assertTrue(sip.isdeleted(downloads))

    def test_failed_file_does_not_stop_the_others(self):
        """e.g. a file of geodienste.ch that needs a login"""
        files, _, _, finished = self.download(["missing.zip", "1000.bin"])
        downloaded, failed, canceled = finished
        self.assertEqual(downloaded, [files[1]])
        self.assertEqual((failed, canceled), (["missing.zip"], False))
        self.assertFalse(os.path.exists(files[0].path))

    def test_cancel(self):
        def cancel(index, name, received, total):
            if received > 0:
                downloads.cancel()

        files = [File(self.server, name) for name in ("slow-5000000.bin", "1000.bin")]
        downloads = FileDownloads(files, self.folder)
        downloads.progressed.connect(cancel)
        finished = QSignalSpy(downloads.finished)
        downloads.start()
        self.assertTrue(len(finished) or finished.wait(10000))
        self.assertEqual(finished[0], [[], [], True])
        # The partial file is removed, the next file not requested
        self.assertFalse(os.path.exists(files[0].path))
        self.assertEqual(self.server.requested, ["slow-5000000.bin"])


class TestDownloadProgress(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.addCleanup(self.server.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name

    def test_shown_until_the_end(self):
        bar = QgsMessageBar()
        files = [File(self.server, name) for name in ("300000.bin", "1000.bin")]
        downloads = FileDownloads(files, self.folder)
        progress = DownloadProgress(downloads, bar, "fixpunkte")
        self.assertIs(bar.currentItem(), progress.item)
        self.assertEqual(progress.files_bar.format(), "File 1 of 2")

        shown = []

        def read(index, name, received, total):
            shown.append(
                (
                    progress.item.text(),
                    progress.files_bar.format(),
                    progress.files_bar.value(),
                    progress.file_bar.format(),
                )
            )

        downloads.progressed.connect(read)
        finished = QSignalSpy(downloads.finished)
        downloads.start()
        self.assertTrue(len(finished) or finished.wait(10000))
        self.assertIn(("300000.bin", "File 1 of 2", 500, "293.0 KB / 293.0 KB"), shown)
        self.assertEqual(
            shown[-1], ("1000.bin", "File 2 of 2", 1000, "1000.0 B / 1000.0 B")
        )
        # Removed from the message bar at the end
        self.assertIsNone(bar.currentItem())

    def test_cancel_button(self):
        bar = QgsMessageBar()
        downloads = FileDownloads([File(self.server, "slow-5000000.bin")], self.folder)
        progress = DownloadProgress(downloads, bar, "fixpunkte")
        downloads.progressed.connect(
            lambda index, name, received, total: (
                received and progress.cancel_button.click()
            )
        )
        finished = QSignalSpy(downloads.finished)
        downloads.start()
        self.assertTrue(len(finished) or finished.wait(10000))
        self.assertTrue(finished[0][2])

    def test_closed_by_the_user(self):
        """The downloads go on, without their progress"""
        bar = QgsMessageBar()
        downloads = FileDownloads([File(self.server, "1000.bin")], self.folder)
        progress = DownloadProgress(downloads, bar, "fixpunkte")
        bar.popWidget(progress.item)
        finished = QSignalSpy(downloads.finished)
        downloads.start()
        self.assertTrue(len(finished) or finished.wait(10000))
        self.assertEqual(finished[0][1:], [[], False])


if __name__ == "__main__":
    unittest.main()
