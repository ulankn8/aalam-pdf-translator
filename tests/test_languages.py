# SPDX-License-Identifier: AGPL-3.0-only
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from languages import LANGUAGES, valid_pair, engine_language
from layout_worker import paragraph_regions, text_box, cells
from providers import OpenAITranslator, ProviderError

class LanguageTests(unittest.TestCase):
    def test_allowlist_matches_document_languages(self):
        self.assertEqual(22,len(LANGUAGES))
        for source in LANGUAGES:
            for target in LANGUAGES:self.assertTrue(valid_pair(source,target))
        for value in ('auto','../../font','<img>',None,[],{}):
            self.assertFalse(valid_pair('en',value))
            self.assertFalse(valid_pair(value,'ky'))
        self.assertEqual('ko-KR',engine_language('ko'))
        self.assertEqual('zh-CN',engine_language('zh'))
    def test_text_is_not_html_or_resource_markup(self):
        import pymupdf as fitz
        font=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf')
        with fitz.open() as doc:
            page=doc.new_page()
            text='<img src="file:///private/key"> & <b>Text</b>'
            self.assertGreaterEqual(text_box(page,fitz.Rect(30,30,560,200),text,11,font,'en'),0)
            self.assertIn('<img',page.get_text())
            self.assertIn('<b>Text</b>',page.get_text())
            self.assertFalse(page.get_images())
    def test_shaped_arabic_preserves_copyable_text(self):
        import unicodedata
        import pymupdf as fitz
        font=Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
        with fitz.open() as doc:
            page=doc.new_page()
            self.assertGreaterEqual(text_box(page,fitz.Rect(30,30,400,150),"المنتج",12,font,"ar"),0)
            doc.subset_fonts()
            self.assertEqual("المنتج",unicodedata.normalize("NFKC",page.get_text()).strip())
    def test_rtl_regions_do_not_overlap_table_or_next_block(self):
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'document.pdf'
            with fitz.open() as doc:
                page=doc.new_page()
                page.insert_text((40,50),'Heading')
                page.insert_text((40,100),'Next paragraph')
                doc.save(path)
            regions=paragraph_regions(path,[{'page':0,'rect':[30,110,550,300],'text':'Table'}])
            self.assertEqual(2,len(regions))
            self.assertLess(regions[0]['rect'][3],regions[1]['rect'][1])
            self.assertLess(regions[1]['rect'][3],110)

    def test_arabic_table_source_retains_logical_word_order(self):
        import unicodedata
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"arabic.pdf"
            with fitz.open() as doc:
                page=doc.new_page()
                for x in (30,200,370): page.draw_line((x,30),(x,150))
                for y in (30,90,150): page.draw_line((30,y),(370,y))
                text_box(page,fitz.Rect(37,37,193,83),"المنتج",11,Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),"ar")
                doc.save(path)
            text=cells(path,"ar")[0]["text"]
            self.assertEqual("المنتج",unicodedata.normalize("NFKC",text))
