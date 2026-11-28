# SPDX-License-Identifier: AGPL-3.0-only
"""Verify geometry and every ruled-table cell; render pages for human inspection."""
import json
from pathlib import Path
import sys
import pymupdf as fitz

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('output')
report = []
expected = {
    'en': [['Товар','Количество','Итого'], ['Настольная лампа','120','2,400.00'],
           ['Запасной кабель','40','160.00'], ['Итого','160','2,560.00']],
    'zh': [['Наименование','Количество','Сумма'], ['Настольная лампа','120','2,400.00'],
           ['Запасной кабель','40','160.00'], ['Итого','160','2,560.00']],
}
for lang in ('en','zh'):
    with fitz.open(root/'fixtures'/f'{lang}.pdf') as original, fitz.open(root/f'check-{lang}'/'translated.pdf') as translated:
        assert len(original) == len(translated) == 1
        source_page, output_page = original[0], translated[0]
        assert source_page.rect == output_page.rect
        source_table = source_page.find_tables().tables[0]
        output_table = output_page.find_tables().tables[0]
        actual = [[' '.join((v or '').split()) for v in row] for row in output_table.extract()]
        assert actual == expected[lang], (lang, actual)
        # Table detection merges nearby fill-rectangle edges. Compare actual stroked
        # vector lines, rather than those inferred/snap-adjusted detection boxes.
        def stroked_lines(page):
            return sorted(tuple(tuple(point) for point in item[1:])
                          for path in page.get_drawings() if path['type'] == 's'
                          for item in path['items'] if item[0] == 'l')
        assert stroked_lines(source_page) == stroked_lines(output_page)
        source_page.get_pixmap(matrix=fitz.Matrix(1.3,1.3)).save(root/f'{lang}-original.png')
        output_page.get_pixmap(matrix=fitz.Matrix(1.3,1.3)).save(root/f'{lang}-translated.png')
        quality = json.loads((root/f'check-{lang}'/'quality.json').read_text())
        assert quality['tableCells'] == 12
        # The Chinese sentence expands in Russian; this known case must warn about
        # the engine's 7.8pt body text, never silently report perfect formatting.
        assert quality['reviewRequired'] == (lang == 'zh')
        assert quality['smallTextPages'] == ([1] if lang == 'zh' else [])
        report.append({'source':lang,'target':'ru','pages':1,'tableCellsVerified':12,
                       'geometryPreserved':True,'numbersPreserved':True,
                       'provider':'local catalog, no live AI','minimumTextSize':quality['minimumTextSize'],
                       'reviewRequired':quality['reviewRequired']})
(root/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(report,ensure_ascii=False))
