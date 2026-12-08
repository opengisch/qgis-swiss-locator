"""Unit tests of the use of the harvest on GitLab, on fake responses."""

import json
import unittest
from datetime import UTC, datetime
from unittest import mock

from scripts import gitlab_harvest, summary
from scripts.http_client import HttpError
from swiss_locator.remote_data import spec

FILE = spec.OPENDATA_SWISS_WMS_LAYERS
DATA = {"services": []}
# Half an hour after the harvest of the night
NOW = datetime(2026, 12, 9, 2, 15, tzinfo=UTC)


def pipeline(status="success", created_at="2026-12-09T01:30:04.123Z"):
    """A pipeline as listed by the API of GitLab."""
    return {
        "id": 7,
        "status": status,
        "created_at": created_at,
        "web_url": "https://gitlab.opencode.de/p/-/pipelines/7",
    }


def pipelines_api(test, response):
    def get_json(url, params):
        test.assertEqual(url, f"{gitlab_harvest.API_URL}/pipelines")
        test.assertEqual(params, {"ref": "main", "source": "schedule", "per_page": 1})
        if isinstance(response, Exception):
            raise response
        return response

    return get_json


def harvested_file(test, generated="2026-12-09T01:41:00Z", content=None):
    def get(url):
        test.assertEqual(
            url,
            f"{gitlab_harvest.API_URL}/jobs/artifacts/main/raw/{FILE}?job=harvest",
        )
        if isinstance(content, Exception):
            raise content
        return content or json.dumps(spec.wrap(DATA, generated)).encode()

    return get


class TestHarvestedData(unittest.TestCase):
    def test_data(self):
        self.assertEqual(
            gitlab_harvest.harvested_data(FILE, harvested_file(self)), DATA
        )

    def test_not_available(self):
        for content in (
            HttpError("HTTP error 404", status=404),
            HttpError("unreachable"),
            b"<html>",
            json.dumps({"version": 0, "data": DATA}).encode(),
        ):
            with self.subTest(content=content):
                with self.assertLogs(summary, "WARNING") as logs:
                    data = gitlab_harvest.harvested_data(
                        FILE, harvested_file(self, content=content)
                    )
                self.assertIsNone(data)
                self.assertIn("harvest on GitLab not available", logs.output[0])


class TestProblems(unittest.TestCase):
    def problems(self, pipelines=None, get=None):
        return gitlab_harvest.problems(
            FILE,
            NOW,
            pipelines_api(self, [pipeline()] if pipelines is None else pipelines),
            get or harvested_file(self),
        )

    def test_works(self):
        self.assertEqual(self.problems(), [])

    def test_pipeline_in_progress(self):
        # The file of the night before is used meanwhile
        for status in ("created", "pending", "running"):
            with self.subTest(status=status):
                self.assertEqual(self.problems([pipeline(status)]), [])

    def test_failed_pipeline(self):
        for status in ("failed", "canceled", "skipped"):
            with self.subTest(status=status):
                self.assertEqual(
                    self.problems([pipeline(status)]),
                    [
                        f"the last scheduled pipeline {status}: "
                        "https://gitlab.opencode.de/p/-/pipelines/7"
                    ],
                )

    def test_stopped_schedule(self):
        problems = self.problems([pipeline(created_at="2026-12-06T01:30:04.123Z")])
        self.assertEqual(len(problems), 1)
        self.assertIn("no scheduled pipeline since 2026-12-06", problems[0])

    def test_no_pipeline(self):
        self.assertEqual(self.problems([]), ["no scheduled pipeline on main"])

    def test_pipelines_cannot_be_read(self):
        for response in (HttpError("HTTP error 503", status=503), [{}]):
            with self.subTest(response=response):
                problems = self.problems(response)
                self.assertEqual(len(problems), 1)
                self.assertTrue(problems[0].startswith("the pipelines cannot be read"))

    def test_file_missing(self):
        get = harvested_file(self, content=HttpError("HTTP error 404", status=404))
        self.assertEqual(
            self.problems(get=get), [f"{FILE} cannot be downloaded: HTTP error 404"]
        )

    def test_old_file(self):
        # e.g. the job was renamed: the pipeline succeeds without it
        get = harvested_file(self, generated="2026-12-05T01:41:00Z")
        self.assertEqual(
            self.problems(get=get), [f"{FILE} is from 2026-12-05T01:41:00Z"]
        )


class TestCheck(unittest.TestCase):
    def test_works(self):
        with (
            mock.patch.object(gitlab_harvest, "problems", return_value=[]),
            self.assertLogs(gitlab_harvest.log, "INFO") as logs,
        ):
            self.assertTrue(gitlab_harvest.check())
        self.assertIn("The harvest on GitLab works", logs.output[0])

    def test_problems_are_errors(self):
        with (
            mock.patch.object(gitlab_harvest, "problems", return_value=["a", "b"]),
            self.assertLogs(gitlab_harvest.log, "ERROR") as logs,
        ):
            self.assertFalse(gitlab_harvest.check())
        self.assertEqual(
            logs.output,
            [
                "ERROR:scripts.gitlab_harvest:Harvest on GitLab: a",
                "ERROR:scripts.gitlab_harvest:Harvest on GitLab: b",
            ],
        )


if __name__ == "__main__":
    unittest.main()
