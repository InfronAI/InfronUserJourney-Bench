"""Offline checks for packaged icons, local navigation and published evidence."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re
import struct
import unittest

from live_scenarios.portal import ICONS, collection_bar, unpack_screens
from live_scenarios.report import export_live_report
from live_scenarios.storage import connect_live


class ReportPortalTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.out = self.root / 'work/live_infron/report'
        self.out.mkdir(parents=True)
        self.web = self.out / 'reports'
        self.db = connect_live(self.root / 'empty.sqlite')
        self.addCleanup(self.db.close)

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding='utf-8')
        return path

    def lab(self, version, count=42):
        screen = b'\xff\xd8\xff\xe0sample\xff\xd9'
        key = sha256(screen).hexdigest()
        url = 'data:image/jpeg;base64,' + b64encode(screen).decode()
        folder = 'export/' + version + '/'
        self.put(folder + 'summary.json', json.dumps({
            'stats': {'roles': 12, 'missions': count, 'issues': 30, 'steps': 183}
        }))
        self.put(folder + 'issues.csv', 'id\nUX01\n')
        self.put(folder + 'index.html', (
            '<html><head><title>Lab</title></head><body>infron.journey.lab.notes.v1'
            '<script type="application/json" id="bank">' + json.dumps({key: url}) +
            '</script></body></html>'
        ))
        return key, screen

    def test_standalone_icons_and_manifest(self):
        page = export_live_report(self.db, self.out).read_text()
        self.assertNotIn('reports/index.html', page)
        self.assertNotIn('__ICON_TAGS__', page)
        self.assertNotIn('__COLLECTION__', page)
        self.assertEqual(page.count('class="ui-icon"'), 9)
        for name in ICONS:
            self.assertTrue((self.out / name).is_file())
        for tag in ('favicon.ico', 'favicon.svg', 'apple-touch-icon.png', 'manifest.json'):
            self.assertIn(f'href="{tag}"', page)
        sizes = {'favicon-16x16.png': 16, 'favicon-32x32.png': 32, 'apple-touch-icon.png': 180}
        manifest = json.loads((self.out / 'manifest.json').read_text())
        for icon in manifest['icons']:
            sizes[icon['src']] = int(icon['sizes'].split('x')[0])
        self.assertEqual({icon['sizes'] for icon in manifest['icons']}, {'192x192', '512x512'})
        for name, size in sizes.items():
            data = (self.out / name).read_bytes()
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            self.assertEqual(struct.unpack_from('>II', data, 16), (size, size))
        ico = (self.out / 'favicon.ico').read_bytes()
        self.assertEqual(struct.unpack_from('<HHH', ico), (0, 1, 4))
        for i, size in enumerate((16, 32, 48, 64)):
            w, h, length, off = struct.unpack_from('<BB6xII', ico, 6 + 16 * i)
            self.assertEqual((w, h), (size, size))
            self.assertLessEqual(off + length, len(ico))
            self.assertEqual(struct.unpack_from('>II', ico, off + 16), (size, size))

    def test_local_index_limits_and_original_files(self):
        digest, screen = self.lab('v0.7')
        self.lab('v0.6', 26)
        self.put('export/v0.5/attempt/index.html', '<head></head><body>Blocked</body>')
        self.put('export/v0.4/index.html', '<head></head><body><a href="trials.sqlite">DB</a></body>')
        self.put('export/v0.4/trials.sqlite', 'private')
        self.put('export/v0.7/registration.md', 'private')
        self.put('results/index.html', '<head></head><body>Replays</body>')
        self.put('results/media/0123456789abcdef.mp4', 'movie')
        private = self.put('results/media/other.jpg', 'not public')
        (self.root / 'results/media/aaaaaaaaaaaaaaaa.jpg').symlink_to(private)
        original = (self.root / 'export/v0.7/index.html').read_bytes()
        page = export_live_report(self.db, self.out).read_text()
        self.assertIn('href="reports/index.html"', page)
        self.assertIn('href="reports/v0.7/index.html"', page)
        self.assertIn('42 条任务', page)
        index = (self.web / 'index.html').read_text()
        self.assertIn('26 条任务', index)
        self.assertIn('v0.7/index.html#issues', index)
        self.assertIn('v0.7/issues.csv', index)
        self.assertNotIn('public.pdf', index)
        for file in self.out.rglob('*.html'):
            doc = file.read_text()
            self.assertIn('favicon.svg', doc)
            for href in re.findall('(?:src|href)="([^"#]+)', doc.split('<script')[0]):
                target = (file.parent / href).resolve()
                self.assertTrue(target.is_relative_to(self.out) and target.is_file(), href)
        self.assertNotIn('trials.sqlite', (self.web / 'v0.4/index.html').read_text())
        self.assertFalse(list(self.out.rglob('*.sqlite')))
        self.assertFalse(list(self.out.rglob('registration.md')))
        self.assertEqual([p.name for p in (self.web / 'replay/media').iterdir()], ['0123456789abcdef.mp4'])
        self.assertIn('notes.v1.archive06', (self.web / 'v0.6/index.html').read_text())
        self.assertNotIn('archive06', (self.web / 'v0.7/index.html').read_text())
        self.assertIn('../screens/' + digest + '.jpg', (self.web / 'v0.7/index.html').read_text())
        self.assertEqual(len(list((self.web / 'screens').iterdir())), 1)
        self.assertEqual((self.web / 'screens' / (digest + '.jpg')).read_bytes(), screen)
        self.assertEqual((self.root / 'export/v0.7/index.html').read_bytes(), original)
        self.assertEqual(export_live_report(self.db, self.out).read_text(), page)
        other = self.root / 'shared'
        self.assertNotIn('reports/index.html', export_live_report(self.db, other).read_text())
        self.assertFalse((other / 'reports').exists())

    def test_bad_image_digest_and_redirected_destination_rejected(self):
        self.lab('v0.7')
        bad = b'<script type="application/json" id="bank">{"bad":"data:image/jpeg;base64,YQ=="}</script>'
        with self.assertRaisesRegex(ValueError, 'digest'):
            unpack_screens(bad, self.web / 'screens')
        self.web.symlink_to(self.root / 'export')
        with self.assertRaises(ValueError):
            collection_bar(self.out, [])
        self.assertFalse((self.root / 'export/index.html').exists())


if __name__ == '__main__':
    unittest.main()
