# SPDX-License-Identifier: AGPL-3.0-only
"""Generate synthetic native-text documents, never customer data."""
import json
from pathlib import Path
import sys
import pymupdf as fitz

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('output/fixtures')
ROOT.mkdir(parents=True, exist_ok=True)
CASES = {
    'en': {
        'title': 'SUPPLY PROPOSAL', 'description': 'Delivery within 15 days. Warranty: 12 months.',
        'rows': [['Item', 'Quantity', 'Total'], ['Desktop lamp', '120', '2,400.00'],
                 ['Replacement cable', '40', '160.00'], ['Total', '160', '2,560.00']],
        'translation': {
            'SUPPLY PROPOSAL': 'ПРЕДЛОЖЕНИЕ О ПОСТАВКЕ',
            'Delivery within 15 days. Warranty: 12 months.': 'Поставка за 15 дней. Гарантия: 12 месяцев.',
            'Item': 'Товар', 'Quantity': 'Количество', 'Total': 'Итого',
            'Desktop lamp': 'Настольная лампа', 'Replacement cable': 'Запасной кабель',
        },
    },
    'zh': {
        'title': '产品报价单', 'description': '交货时间为15天，保修期为12个月。',
        'rows': [['产品名称', '数量', '金额'], ['台灯', '120', '2,400.00'],
                 ['备用电缆', '40', '160.00'], ['合计', '160', '2,560.00']],
        'translation': {
            '产品报价单': 'Предложение на поставку',
            '交货时间为15天，保修期为12个月。': 'Поставка за 15 дней, гарантия 12 месяцев.',
            # BabelDOC normalizes this full-width punctuation during extraction.
            '交货时间为15天,保修期为12个月。': 'Поставка за 15 дней, гарантия 12 месяцев.',
            '产品名称': 'Наименование', '数量': 'Количество', '金额': 'Сумма',
            '台灯': 'Настольная лампа', '备用电缆': 'Запасной кабель', '合计': 'Итого',
        },
    },
}
for language, case in CASES.items():
    with fitz.open() as doc:
        page = doc.new_page(width=595, height=842)
        font_name = 'helv'
        if language == 'zh':
            # Use the font supplied by PyMuPDF, not an Apple system font.
            page.insert_font(fontname='FixtureCJK', fontbuffer=fitz.Font('cjk').buffer)
            font_name = 'FixtureCJK'
        page.insert_text((42, 72), case['title'], fontname=font_name, fontsize=22, color=(.08,.16,.28))
        page.insert_text((42, 120), case['description'], fontname=font_name, fontsize=12)
        xs, ys = [42, 270, 390, 553], [175, 235, 295, 355, 415]
        page.draw_rect(fitz.Rect(xs[0], ys[0], xs[-1], ys[1]), color=None, fill=(.90,.94,.97))
        for x in xs:
            page.draw_line((x, ys[0]), (x, ys[-1]), color=(.2,.3,.4), width=.7)
        for y in ys:
            page.draw_line((xs[0], y), (xs[-1], y), color=(.2,.3,.4), width=.7)
        for r, row in enumerate(case['rows']):
            for c, value in enumerate(row):
                page.insert_text((xs[c]+10, ys[r]+30), value, fontname=font_name, fontsize=12)
        doc.subset_fonts()
        doc.save(ROOT/f'{language}.pdf')
    (ROOT/f'{language}.json').write_text(json.dumps(case['translation'], ensure_ascii=False, indent=2)+'\n')
print('Created two synthetic fixtures (en, zh). No AI requests.')
