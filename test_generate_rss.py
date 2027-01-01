import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import requests

import generate_rss as rss


def card(name):
    return f'<div class="news-item"><a class="title" href="/post-{name}/">{name}</a></div>'


def http_error(status):
    response = requests.Response()
    response.status_code = status
    return requests.HTTPError(response=response)


class FeedTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "feed.xml"
        self.previous = b"<rss><channel><item><title>Last</title></item></channel></rss>"

    def generate(self, feed, pages):
        self.file.write_bytes(self.previous)
        self.errors = io.StringIO()
        with patch.object(sys, "argv", ["rss", "--feed", feed, "-o", str(self.file)]), \
                patch.object(rss, "fetch", side_effect=pages), \
                patch.object(rss.time, "sleep"), \
                redirect_stdout(io.StringIO()), redirect_stderr(self.errors):
            return rss.main()

    def test_incomplete_sources_keep_previous_file(self):
        for feed, pages in [
            ("vestnik", [http_error(403)]),
            ("vestnik", [http_error(404)]),
            ("vestnik", ["<html></html>"]),
            ("vestnik", [card("new"), requests.Timeout()]),
            ("vestnik", [card("new"), http_error(403)]),
            ("blog", [card("blog"), http_error(404), http_error(403)]),
            ("blog", [card("blog"), http_error(404), ""]),
        ]:
            with self.subTest(feed=feed, pages=pages):
                self.assertNotEqual(self.generate(feed, pages), 0)
                self.assertEqual(self.file.read_bytes(), self.previous)
                if any(isinstance(p, requests.HTTPError) and p.response.status_code == 403 for p in pages):
                    self.assertIn("403", self.errors.getvalue())

    def test_second_page_and_end_of_archive(self):
        for feed, pages, titles in [
            ("vestnik", [card("issue12"), card("issue1")], ["issue12", "issue1"]),
            ("vestnik", [card("issue12"), http_error(404)], ["issue12"]),
            ("blog", [card("blog"), http_error(404), card("tips"), http_error(404)], ["blog", "tips"]),
        ]:
            with self.subTest(feed=feed, titles=titles):
                self.assertEqual(self.generate(feed, pages), 0)
                items = ET.parse(self.file).findall("./channel/item")
                self.assertEqual([item.findtext("title") for item in items], titles)

    def test_invalid_xml_never_overwrites_previous_file(self):
        with patch.object(rss, "build_rss", return_value="<rss>"):
            self.assertNotEqual(self.generate("vestnik", [card("new"), http_error(404)]), 0)
        self.assertEqual(self.file.read_bytes(), self.previous)
