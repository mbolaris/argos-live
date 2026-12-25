"""Pages must only use symbols the image's own fonts can draw; others show as an empty box."""
import html
import re
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / 'runtime/argoslive/web'
# Checked with fc-list on Toronado on 2026-12-24. A few characters inside these ranges do have
# a glyph; the ranges are kept simple on purpose.
NO_FONT = [
    (0x23E9, 0x23FA, 'media control symbols, such as pause and stop'),
    (0x27C0, 0x27EF, 'miscellaneous mathematical symbols A'),
    (0xFF00, 0xFFEF, 'full-width forms'),
]


def symbols(text):
    text = re.sub(r'\\u([0-9a-fA-F]{4})', lambda match: chr(int(match[1], 16)), text)
    text = re.sub(r'\\u\{([0-9a-fA-F]{1,6})\}', lambda match: chr(int(match[1], 16)), text)
    return set(html.unescape(text))


def missing(text):
    return sorted(f'U+{ord(char):04X} ({label})' for char in symbols(text)
                  for low, high, label in NO_FONT if low <= ord(char) <= high)


class PageSymbolTests(unittest.TestCase):
    def test_every_page_gets_dark_scrollbars(self):
        shared = (WEB / 'static/workspace.css').read_text(encoding='utf-8')
        self.assertRegex(shared, r'(?m)^html \{[^}]*scrollbar-color: #[0-9a-f]{6} transparent;')

    def test_pages_use_only_symbols_the_image_can_draw(self):
        pages = [path for path in WEB.rglob('*') if path.suffix in ('.html', '.js', '.css')]
        self.assertGreater(len(pages), 10)
        for path in pages:
            with self.subTest(page=path.name):
                self.assertEqual(missing(path.read_text(encoding='utf-8')), [])

    def test_the_check_notices_written_and_escaped_symbols(self):
        for text in ('Pause \u23f8', r"icon: '\u27d0'", '&#x23F9;', '\uff0b'):
            with self.subTest(text=text):
                self.assertEqual(len(missing(text)), 1)
        self.assertEqual(missing('Open → ◬ ◈ + −'), [])


if __name__ == '__main__':
    unittest.main()
