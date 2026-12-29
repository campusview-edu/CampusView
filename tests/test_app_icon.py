"""앱 아이콘(ICO, 웹 favicon, 설치 스크립트) 검증 시험."""
import http.client
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_staff import REPO, Base  # noqa: E402

WEB = REPO / 'app/web'
ICO = REPO / 'app/tray/CampusTray.ico'


class AppIcon(Base):
    def test_favicon_served_with_200(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request('GET', '/favicon.svg')
        res = conn.getresponse()
        body = res.read()
        ctype = res.getheader('Content-Type', '')
        conn.close()
        self.assertEqual(res.status, 200)
        self.assertTrue(ctype.startswith('image/svg+xml'), ctype)
        self.assertEqual(body, (WEB / 'favicon.svg').read_bytes())

    def test_html_pages_link_favicon(self):
        for name in ('index.html', 'welcome.html', 'lock.html'):
            head = (WEB / name).read_text(encoding='utf-8').split('</head>', 1)[0]
            self.assertIn('rel="icon"', head, name)
            self.assertIn('href="/favicon.svg"', head, name)

    def test_tray_ico_contains_required_png_sizes(self):
        data = ICO.read_bytes()
        reserved, kind, count = struct.unpack_from('<HHH', data, 0)
        self.assertEqual((reserved, kind, count), (0, 1, 7))
        sizes = []
        for i in range(count):
            wb, hb, _, _, planes, bpp, sz, off = struct.unpack_from('<BBBBHHII', data, 6 + i * 16)
            w = 256 if wb == 0 else wb
            h = 256 if hb == 0 else hb
            self.assertEqual((w, h, planes, bpp), (w, w, 1, 32))
            png = data[off:off + sz]
            self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
            pw, ph, _, color_type = struct.unpack_from('>IIBB', png, 16)
            self.assertEqual((pw, ph, color_type), (w, w, 6))
            sizes.append(w)
        self.assertEqual(sizes, [16, 20, 24, 32, 48, 64, 256])

    def test_installer_and_build_wire_icon(self):
        iss = (REPO / 'build/installer.iss').read_text(encoding='utf-8-sig')
        self.assertIn('SetupIconFile=CampusTray.ico', iss)
        self.assertIn('IconFilename: "{app}\\CampusTray.ico"', iss)
        build = (REPO / 'build/build.ps1').read_text(encoding='ascii')
        self.assertIn("CampusTray.ico", build)
        self.assertIn("'favicon.svg'", build)


if __name__ == '__main__':
    unittest.main()
