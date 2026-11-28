# SPDX-License-Identifier: AGPL-3.0-only
"""Offline PDF planner/renderer. No credentials, translator API or persistent text cache.

The independent runner translates segments using its own selected provider.
This process may only read local model/font assets and a private per-job directory.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import threading

MAX_BYTES = 70 * 1024 * 1024
MAX_PAGES = 40
MAX_PARTS = 200
VERSION = "pdf-layout-v1"


def utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


def segment_id(text):
    return hashlib.sha256(text.encode()).hexdigest()


def needs_translation(text):
    return any(c.isalpha() for c in text)


def check_translation(source, target):
    if not isinstance(target, str) or not target.strip() or len(target) > 16000:
        raise ValueError("Missing or oversized translated block")
    # BabelDOC placeholders carry formulae and rich text. Losing them corrupts PDF layout.
    placeholders = r"</?b\d+>"
    if sorted(re.findall(placeholders, source)) != sorted(re.findall(placeholders, target)):
        raise ValueError("Translation changed PDF placeholders")
    numbers = r"\d+(?:[.,]\d+)*"
    if re.findall(numbers, re.sub(placeholders, "", source)) != re.findall(numbers, re.sub(placeholders, "", target)):
        raise ValueError("Translation changed numeric values; review required")


def private_json(path, value):
    with open(path, "x", encoding="utf-8") as stream:
        os.chmod(path, 0o600)
        json.dump(value, stream, ensure_ascii=False)


def offline():
    # Defense in depth for the local pilot. A deployed worker also needs OS/container egress denial.
    def deny(*args, **kwargs):
        raise RuntimeError("PDF layout worker has no network access; provision model/font assets first")
    socket.socket.connect = deny
    socket.socket.connect_ex = deny
    socket.create_connection = deny


def preflight(path):
    import pymupdf as fitz
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("Choose a PDF no larger than 70 MB")
    with fitz.open(path) as doc:
        if not doc.is_pdf or doc.needs_pass or not 0 < len(doc) <= MAX_PAGES:
            raise ValueError("Choose an unencrypted PDF with 1–40 pages")
        if doc.embfile_count() or doc.get_sigflags() > 0:
            raise ValueError("Attachments/signed PDFs are outside the layout pilot")
        reject_active_content(doc)
        characters = 0
        for page in doc:
            text = page.get_text().strip()
            characters += utf16_length(text)
            if len(text) < 15 and page.get_images():
                raise ValueError("Scanned or mixed PDF: use an OCR tool instead")
            if any((fitz.Rect(image["bbox"]) & page.rect).get_area() > page.rect.get_area() * .6
                   for image in page.get_image_info()):
                raise ValueError("Scanned/full-page image PDF: use an OCR tool instead")
            if page.rotation or page.rect.width > 1500 or page.rect.height > 1500:
                raise ValueError("Rotated/oversized pages are outside the layout pilot")
            if page.first_widget or page.first_annot:
                raise ValueError("Interactive/annotated PDFs are not supported by this tool")
        if not 1 <= characters <= 50000:
            raise ValueError("PDF must contain 1–50,000 characters")
        return len(doc)


def reject_active_content(doc):
    # Reject document-level actions as well as forms/annotations. Network isolation
    # protects the parser, but exported PDFs must not carry active content to a viewer.
    forbidden = re.compile(r"/(?:JavaScript|JS|Launch|OpenAction|AA|EmbeddedFile|RichMedia|XFA|SubmitForm|ImportData|GoToR)(?=[\s/<>()\[\]]|$)")
    if doc.xref_length() > 100000:
        raise ValueError("PDF object limit exceeded")
    for number in range(1, doc.xref_length()):
        value = doc.xref_object(number)
        # PDF names can spell letters as #xx; decode before checking keys.
        value = re.sub(r"#([0-9A-Fa-f]{2})", lambda match: chr(int(match[1],16)), value)
        if forbidden.search(value):
            raise ValueError("Active PDF content is unsupported")


def cells(path):
    import pymupdf as fitz
    result = []
    with fitz.open(path) as doc:
        for index, page in enumerate(doc):
            for table in page.find_tables().tables:
                for row, texts in zip(table.rows, table.extract()):
                    for rect, text in zip(row.cells, texts):
                        if rect is not None:
                            result.append({"page": index, "rect": list(rect), "text": " ".join((text or "").split())})
    # Tables are not assumed to exist. Unruled tables remain under BabelDOC's paragraph layout.
    return result


def make_translator(source, target, collected, translations=None):
    from babeldoc.translator.translator import BaseTranslator

    class MapTranslator(BaseTranslator):
        name = "pdf-map"
        model = "offline-layout"

        def __init__(self):
            # Do not initialize BaseTranslator's shared on-disk translation cache.
            self.lang_in, self.lang_out = source, target
            self.ignore_cache = True
            self.translate_call_count = self.translate_cache_call_count = 0
            self.lock = threading.Lock()
            self.errors = []

        def translate(self, text, **kwargs):
            try:
                if not needs_translation(text):
                    return text
                if utf16_length(text) > 4000:
                    raise ValueError("PDF block exceeds 4,000 characters; split the document before translation")
                with self.lock:
                    collected[segment_id(text)] = text
                    if len(collected) > MAX_PARTS or sum(map(utf16_length, collected.values())) + len(collected) - 1 > 50000:
                        raise ValueError("PDF exceeds the layout pilot's block/character limit")
                if translations is None:
                    return text
                result = translations.get(segment_id(text))
                check_translation(text, result)
                return result
            except Exception as exc:
                # Upstream may swallow translator failures and keep original text. Fail the entire
                # render afterwards, never deliver a silently partly untranslated file.
                self.errors.append(str(exc))
                raise

        def do_translate(self, text, rate_limit_params=None):
            return self.translate(text)

        def llm_translate(self, *args, **kwargs):
            self.errors.append("Unexpected LLM translation path")
            raise ValueError(self.errors[-1])

        def do_llm_translate(self, text, **kwargs):
            if text is None:  # BabelDOC probes this to choose its non-LLM translator path.
                raise NotImplementedError
            return self.llm_translate(text, **kwargs)

    return MapTranslator()


def layout(path, source, target, work, collected, translations=None):
    from babeldoc.format.pdf.high_level import translate
    from babeldoc.format.pdf.translation_config import TranslationConfig, WatermarkOutputMode
    translator = make_translator(source, target, collected, translations)
    engine_language = lambda value: "zh-CN" if value == "zh" else value
    config = TranslationConfig(
        translator=translator, input_file=path, lang_in=engine_language(source), lang_out=engine_language(target),
        doc_layout_model=None, output_dir=work / "output", working_dir=work / "work",
        no_dual=True, min_text_length=1, auto_extract_glossary=False,
        save_auto_extracted_glossary=False, disable_rich_text_translate=True,
        disable_same_text_fallback=True, deterministic_output=True,
        auto_enable_ocr_workaround=False, watermark_output_mode=WatermarkOutputMode.NoWatermark,
        pool_max_workers=1, use_rich_pbar=False,
    )
    result = translate(config)
    if translator.errors:
        raise ValueError(translator.errors[0])
    if not result.mono_pdf_path or not Path(result.mono_pdf_path).is_file():
        raise ValueError("Layout engine produced no PDF")
    return Path(result.mono_pdf_path)


def prepare(path, source, target, work, destination):
    pages = preflight(path)
    collected = {}
    layout(path, source, target, work, collected)
    table_cells = cells(path)
    collector = make_translator(source, target, collected)
    for cell in table_cells:
        if cell["text"]:
            collector.translate(cell["text"])
    if not collected:
        raise ValueError("No translatable text found")
    plan = {"version": VERSION, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source": source, "target": target, "pages": pages, "cells": table_cells,
            "segments": [{"id": key, "text": collected[key]} for key in sorted(collected)]}
    private_json(destination, plan)
    return plan


def restore_cells(original, base, destination, table_cells, translations, font_path):
    import numpy as np
    import pymupdf as fitz
    font = fitz.Font(fontfile=str(font_path))
    audit = []
    with fitz.open(original) as source, fitz.open(base) as result:
        if len(source) != len(result):
            raise ValueError("Page count changed")
        for page_index, page in enumerate(source):
            target = result[page_index]
            if page.rect != target.rect or page.rotation != target.rotation:
                raise ValueError("Page geometry changed")
            staged = []
            for cell in (c for c in table_cells if c["page"] == page_index):
                text = cell["text"]
                translated = translations.get(segment_id(text)) if needs_translation(text) else text
                if needs_translation(text):
                    check_translation(text, translated)
                if any(not font.has_glyph(ord(c)) for c in translated if not c.isspace()):
                    raise ValueError("Configured font does not cover the translated cell")
                rect = fitz.Rect(cell["rect"])
                content = rect + (7, 7, -7, -5)
                if content.is_empty:
                    raise ValueError("Cell too small to render readably")
                pix = page.get_pixmap(clip=rect + (2, 2, -2, -2), colorspace=fitz.csRGB)
                pixels = np.frombuffer(pix.samples, np.uint8).reshape(-1, 3)
                colors, counts = np.unique(pixels, axis=0, return_counts=True)
                at = counts.argmax()
                if counts[at] / len(pixels) < .5:
                    raise ValueError("Table background requires manual review")
                fill = tuple(float(c) / 255 for c in colors[at])
                with fitz.open() as probe:
                    probe_page = probe.new_page(width=page.rect.width, height=page.rect.height)
                    probe_page.insert_font(fontname="PdfTable", fontfile=str(font_path))
                    size = next((n / 4 for n in range(44, 31, -1)
                                 if probe_page.new_shape().insert_textbox(content, translated,
                                    fontname="PdfTable", fontsize=n / 4) >= 0), None)
                if size is None:
                    raise ValueError("Table translation does not fit at 8pt or larger")
                staged.append((rect, content, translated, size, fill))
                audit.append({"page": page_index + 1, "cell": list(rect), "fontSize": size,
                              "numericUnchanged": bool(text) and not needs_translation(text)})
            for rect, _, _, _, fill in staged:
                target.add_redact_annot(rect + (1.5, 1.5, -1.5, -1.5), fill=fill)
            if staged:
                target.apply_redactions(images=0, graphics=0)
                target.insert_font(fontname="PdfTable", fontfile=str(font_path))
            for _, content, text, size, fill in staged:
                color = (1, 1, 1) if sum(fill) < 1.5 else (0, 0, 0)
                if target.insert_textbox(content, text, fontname="PdfTable", fontsize=size, color=color) < 0:
                    raise ValueError("Table overflow")
        result.subset_fonts()
        result.save(destination, garbage=4, deflate=True)
    return audit


def render(path, plan, translations, work, destination, font):
    preflight(path)
    if destination.exists() or destination.resolve() == path.resolve():
        raise ValueError("Output must be a new file")
    if plan["version"] != VERSION or plan["sha256"] != hashlib.sha256(path.read_bytes()).hexdigest():
        raise ValueError("PDF changed after planning")
    segments = {s["id"]: s["text"] for s in plan["segments"]}
    if set(segments) != set(translations):
        raise ValueError("Missing or unexpected translated blocks")
    for key, text in segments.items():
        if key != segment_id(text):
            raise ValueError("Invalid segment identity")
        check_translation(text, translations[key])
    if plan["cells"] != cells(path):
        raise ValueError("Table plan no longer matches PDF")
    collected = {}
    base = layout(path, plan["source"], plan["target"], work, collected, translations)
    if set(collected) - set(segments):
        raise ValueError("Layout engine changed translation requests")
    audit = restore_cells(path, base, destination, plan["cells"], translations, font)
    import pymupdf as fitz
    with fitz.open(destination) as doc:
        reject_active_content(doc)
        small_pages = []
        minimum = None
        for index, page in enumerate(doc):
            sizes = [span["size"] for block in page.get_text("dict")["blocks"]
                     for line in block.get("lines", []) for span in line["spans"]
                     if any(c.isalpha() for c in span["text"])]
            if sizes:
                minimum = min(minimum if minimum is not None else 1000, min(sizes))
                if min(sizes) < 8:
                    small_pages.append(index + 1)
    quality = {"version": VERSION, "pages": plan["pages"], "tableCells": len(audit),
               "minimumTextSize": round(minimum, 2) if minimum is not None else None,
               "reviewRequired": bool(small_pages), "smallTextPages": small_pages}
    private_json(destination.with_suffix(".quality.json"), quality)
    return quality


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["plan", "render"])
    parser.add_argument("input", type=Path)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--source")
    parser.add_argument("--target")
    parser.add_argument("--translations", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--font", type=Path)
    args = parser.parse_args()
    offline()
    if args.operation == "plan":
        if not args.source or not args.target:
            parser.error("source and target required")
        prepare(args.input, args.source, args.target, args.work, args.plan)
    else:
        if not args.translations or not args.output or not args.font:
            parser.error("translations, output and font required")
        render(args.input, json.loads(args.plan.read_text()), json.loads(args.translations.read_text()),
               args.work, args.output, args.font)
