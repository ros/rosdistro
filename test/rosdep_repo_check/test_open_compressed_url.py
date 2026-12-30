import gzip
from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer
import threading
import unittest

from . import open_compressed_url
from . import URLError

CONTENT = b'Package: foo\n' * 1000


class TruncatingHandler(BaseHTTPRequestHandler):
    """Close the connection partway through the first few responses."""

    def do_GET(self):
        body = gzip.compress(CONTENT)
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.server.requests += 1
        if self.server.requests <= self.server.truncated_responses:
            body = body[:len(body) // 2]
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class TestOpenCompressedUrl(unittest.TestCase):

    def setUp(self):
        self.server = HTTPServer(('127.0.0.1', 0), TruncatingHandler)
        self.server.requests = 0
        self.url = 'http://127.0.0.1:%d/Packages.gz' % self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def test_retry_truncated_download(self):
        self.server.truncated_responses = 2
        with open_compressed_url(self.url, retry=2, retry_period=0) as f:
            self.assertEqual(f.read(), CONTENT)
        self.assertEqual(self.server.requests, 3)

    def test_truncated_download_out_of_retries(self):
        self.server.truncated_responses = 3
        with self.assertRaises(URLError):
            open_compressed_url(self.url, retry=2, retry_period=0)
        self.assertEqual(self.server.requests, 3)
