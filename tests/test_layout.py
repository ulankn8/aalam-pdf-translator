# SPDX-License-Identifier: AGPL-3.0-only
import tempfile
from pathlib import Path
import unittest
from layout_worker import check_translation, make_translator, needs_translation, preflight, render, segment_id

class LayoutContractTest(unittest.TestCase):
    def test_numeric_and_empty_cells_never_go_to_ai(self):
        collected = {}
        translator = make_translator("en", "ru", collected)
        for value in ("", "120", "1,500.00", "30%", "—"):
            self.assertFalse(needs_translation(value))
            self.assertEqual(value, translator.translate(value))
        self.assertEqual({}, collected)
        translator.translate("Item")
        translator.translate("Item")
        self.assertEqual({segment_id("Item"): "Item"}, collected)

    def test_missing_translation_is_not_a_silent_original_fallback(self):
        translator = make_translator("en", "ru", {}, {})
        with self.assertRaises(ValueError):
            translator.translate("Item")
        self.assertTrue(translator.errors)

    def test_numbers_and_formula_placeholders_must_survive(self):
        check_translation("Cost <b1>1,500.00", "Стоимость <b1>1,500.00")
        for value in ("Стоимость 1,500.00", "Стоимость <b2>1,500.00", "Стоимость <b1>1 500,00", ""):
            with self.assertRaises(ValueError):
                check_translation("Cost <b1>1,500.00", value)

    def test_bounds_are_checked_before_translation_submission(self):
        translator = make_translator("en", "ru", {})
        with self.assertRaises(ValueError):
            translator.translate("a" * 4001)
        with self.assertRaises(ValueError):
            translator.translate("𠀀" * 2001)  # Same UTF-16 limit as Java, not Python length.

    def test_changed_pdf_cannot_receive_old_translations(self):
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "original.pdf"
            with fitz.open() as doc:
                page = doc.new_page()
                page.insert_text((40, 80), "Example document with enough native text")
                doc.save(path)
            with self.assertRaisesRegex(ValueError, "changed"):
                render(path, {"version": "pdf-layout-v1", "sha256": "wrong"}, {},
                       Path(temp), Path(temp) / "out.pdf", Path(temp) / "unused.ttf")
            self.assertFalse((Path(temp) / "out.pdf").exists())

    def test_scanned_and_rotated_files_use_existing_workflow(self):
        import pymupdf as fitz
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "scan.pdf"
            with fitz.open() as original:
                p = original.new_page()
                p.insert_text((40, 80), "Image-only scanned page")
                image = p.get_pixmap().tobytes("png")
            with fitz.open() as doc:
                p = doc.new_page()
                p.insert_image(p.rect, stream=image)
                doc.save(path)
            with self.assertRaisesRegex(ValueError, "Scanned"):
                preflight(path)
            path.unlink()
            with fitz.open() as doc:
                p = doc.new_page()
                p.insert_text((40, 80), "Long enough text for a native page")
                p.set_rotation(90)
                doc.save(path)
            with self.assertRaisesRegex(ValueError, "Rotated"):
                preflight(path)
