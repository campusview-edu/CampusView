"""Every place that takes a file sits in a .ui-drop box, so dragging a file there works too (ui.js)."""
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / 'app/web'


class Uploads(unittest.TestCase):
    def test_every_file_input_is_inside_a_drop_box(self):
        found = []
        for f in sorted([*WEB.glob('*.js'), WEB / 'index.html']):
            text = re.sub(r'(?m)^\s*//.*$', '', f.read_text(encoding='utf-8'))
            for m in re.finditer(r'<input\b[^>]*type="file"[^>]*>', text):
                name = re.search(r'\b(?:id|name)="([^"]+)"', m[0])[1]
                found.append(name)
                if name == 'jsonFile':                      # home.js moves this hidden one into its own box
                    self.assertIn("z.className = 'ui-drop'", (WEB / 'home.js').read_text(encoding='utf-8'))
                    continue
                before = text[:m.start()]
                box = before.rfind('class="ui-drop"')
                self.assertGreater(box, -1, f'{f.name}: {name}')
                self.assertNotIn('</div>', before[box:], f'{f.name}: {name}')
                self.assertRegex(before[box:box + 80], r'data-kind="[^"]+"')
        self.assertGreaterEqual(len(found), 11)


if __name__ == '__main__':
    unittest.main()
