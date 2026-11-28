# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise non-English sources using the synthetic target fixtures, offline."""
import json
from pathlib import Path
import sys
import pymupdf as fitz
from scripts.verify_languages import CASES, norm, verify_result
from translate_pdf import translate


class ReverseCatalog:
    name = "local-catalog"

    def __init__(self, source):
        self.catalog = dict(zip(map(norm, CASES[source]), CASES['en']))

    def translate(self, text, source, target):
        return self.catalog[norm(text)]


if __name__ == '__main__':
    root = Path(sys.argv[1])
    report = []
    for source in ('ky', 'zh', 'ar'):
        original = root / (source + '-source-fixture.pdf')
        # The test reuses synthetic drawing geometry but creates a fresh source
        # fixture. BabelDOC deliberately refuses its own marked output.
        with fitz.open(root / source / 'translated.pdf') as document:
            document.set_metadata({})
            document.del_xml_metadata()
            document.save(original)
        output = root / (source + '-en')
        translate(original, output, source, 'en',
                  Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
                  Path('/assets'), ReverseCatalog(source))
        verify_result(original, output / 'translated.pdf', 'en', root / (source + '-en.png'))
        report.append({'source': source, 'target': 'en', 'passed': True})
        print(json.dumps(report[-1]), flush=True)
    (root / 'reverse-report.json').write_text(json.dumps(report, indent=2))
