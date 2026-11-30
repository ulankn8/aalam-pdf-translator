# SPDX-License-Identifier: AGPL-3.0-only
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw
from ocr_layout import image_input, load_image, pages, ruled_cells, regions, OCR_LANGUAGES
from languages import LANGUAGES
from layout_worker import preflight


class ScanTests(unittest.TestCase):
    def test_all_document_languages_have_offline_ocr_models(self):
        self.assertEqual(set(LANGUAGES),set(OCR_LANGUAGES))

    def test_magic_not_filename_and_image_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'original.pdf'
            Image.new('RGB',(400,500),'white').save(path,format='PNG')
            self.assertTrue(image_input(path))
            self.assertEqual((400,500),load_image(path).size)
            self.assertEqual(1,preflight(path,allow_scans=True))
            Image.new('RGB',(100,100),'white').save(path,format='PNG')
            with self.assertRaisesRegex(ValueError,'dimensions'):load_image(path)
            Image.new('RGB',(400,500),'white').save(path,format='GIF')
            with self.assertRaisesRegex(ValueError,'format'):load_image(path)
            self.assertFalse(image_input(path))

    def test_animation_is_not_silently_treated_as_a_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'input.png'
            Image.new('RGB',(400,500),'white').save(path,save_all=True,append_images=[Image.new('RGB',(400,500),'black')],duration=200)
            with self.assertRaisesRegex(ValueError,'format'):load_image(path)

    def test_scan_page_limit(self):
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'scan.pdf'
            with fitz.open() as doc:
                for _ in range(11):doc.new_page()
                doc.save(path)
            with self.assertRaisesRegex(ValueError,'10 pages'):list(pages(path))

    def test_ios_camera_pdf_dimensions_remain_bounded(self):
        import io
        import pymupdf as fitz
        from ocr_layout import MAX_SIDE
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'camera.pdf'
            image=io.BytesIO()
            Image.new('RGB',(100,100),'white').save(image,format='JPEG')
            for height in (2000,2001):
                with fitz.open() as doc:
                    page=doc.new_page(width=1500,height=height)
                    page.insert_image(page.rect,stream=image.getvalue(),keep_proportion=False)
                    doc.save(path)
                if height==2000:
                    self.assertEqual(1,preflight(path,allow_scans=True))
                    rendered=list(pages(path))
                    self.assertEqual((1500,2000),rendered[0][1:])
                    self.assertLessEqual(max(rendered[0][0].size),MAX_SIDE)
                    with self.assertRaises(ValueError):preflight(path)
                else:
                    with self.assertRaisesRegex(ValueError,'oversized'):preflight(path,allow_scans=True)
                path.unlink()
            with fitz.open() as doc:
                page=doc.new_page(width=1500,height=2000)
                page.insert_text((40,40),'A native text document keeps the stricter layout limit.')
                doc.save(path)
            with self.assertRaisesRegex(ValueError,'oversized'):preflight(path,allow_scans=True)

    def test_table_regions_keep_columns_and_numbers(self):
        image=Image.new('RGB',(600,800),'white');draw=ImageDraw.Draw(image)
        for x in (40,210,380,550):draw.line((x,100,x,420),fill='black',width=2)
        for y in (100,180,260,340,420):draw.line((40,y,550,y),fill='black',width=2)
        cells,grid=ruled_cells(image)
        self.assertEqual(12,len(cells))
        words=[{'text':str(n),'rect':[r[0]+8,r[1]+8,r[0]+25,r[1]+25], 'confidence':95,'block':(str(n),'1')} for n,r in enumerate(cells)]
        with patch('ocr_layout.words',return_value=words):blocks=regions(image,'en',Path('/unused'))
        self.assertEqual(12,len(blocks))
        self.assertEqual([str(n) for n in range(12)],[b['text'] for b in blocks])
        self.assertTrue(all(b['table'] for b in blocks))
        self.assertEqual(cells,[b['rect'] for b in blocks])
