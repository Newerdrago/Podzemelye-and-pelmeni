"""Проверка HTML-клиента и его доступа к серверу из локального файла."""
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from aiohttp.test_utils import TestClient, TestServer
import build_download
import server


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.external = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'script' and attrs.get('src'):
            self.external.append(attrs['src'])
        if tag == 'link' and attrs.get('rel') == 'stylesheet':
            self.external.append(attrs.get('href'))


class DownloadTest(unittest.IsolatedAsyncioTestCase):
    async def test_embedded_assets_and_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'game.html'
            build_download.build('https://example.org', dest)
            html = dest.read_text(encoding='utf-8')
            parser = Assets()
            parser.feed(html)
            self.assertEqual(parser.external, [])
            self.assertIn('file:" ? "https://example.org"', html)
            self.assertGreater(len(html), 250_000)

    async def test_local_file_can_restart_session(self):
        async with TestClient(TestServer(server.create_app())) as client:
            result = await client.options('/restart', headers={
                'Origin': 'null', 'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'content-type',
            })
            self.assertEqual(result.status, 204)
            self.assertEqual(result.headers['Access-Control-Allow-Origin'], '*')
            response = await client.post('/restart', json={'session': 'test-session-0123456789'})
            self.assertEqual(response.headers['Access-Control-Allow-Origin'], '*')
