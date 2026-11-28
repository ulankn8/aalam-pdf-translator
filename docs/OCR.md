# Offline OCR layout reconstruction

The `service-76-scans` revision adds scanned PDF, JPEG, PNG and WebP input. Animated
images are rejected. Source and target use the same 22-language allowlist as native PDF.
OCR models are required for the source language and English. Recognition quality varies
by language, typeface, sharpness, shadows and perspective; language support is not a
guarantee of error-free recognition.

## Provision separately from document handling

Install the OS Tesseract package using the Dockerfiles. Then run:

```sh
python scripts/provision_ocr.py /path/to/verified-assets/ocr
```

The manifest `ocr-models.json` specifies immutable expected SHA-256 and uncompressed
sizes for 22 trained-data files. Provisioning is an explicit network operation; it
never sends documents. On the host, mount the parent asset directory at `/assets:ro`.
Missing models fail closed; the parser never downloads them while processing.
The runtime uses Tesseract 5.3.0 and Leptonica 1.82.0 from Debian bookworm packages.
Keep those packages updated for security and record installed versions on deployment.

## Processing and limits

Magic bytes determine image input, not the `.pdf` staging filename. Images are bounded
to 40 million input pixels, with a 3,000-pixel processing side. The 70 MiB upload limit
still applies. Scan and mixed-PDF documents are limited to 10 pages, 6,000 recognized
words per page, 200 regions per page, 500 regions total and the existing 200 unique
translation-block / 50,000-character limits. Parsing remains in per-document containers
without networking, credentials or other documents, with 2 GiB RAM, CPU/time/pid limits.
Output remains limited to 10 MiB by the service.

Table lines are separated before recognition. Word coordinates are grouped into ruled
cells; other blocks keep their relative position. Recognized word footprints are
inpainted in the image, preserving ruled grid pixels, and translated text is fitted into
the same bounded regions with a minimum 8-point font. Numeric-only regions are copied
from OCR without sending them to AI; numbers embedded in translated text are checked
against the recognized source. **These checks cannot prove OCR read the source number
correctly.** Inpainting can leave artifacts on patterned backgrounds. Unrecognized text
can remain in the background; this is not an image redaction tool.

`ocrUsed` and `reviewRequired` are always true. `ocrLowConfidencePages` lists pages with
regions below a heuristic 90% confidence. Absence of a warning is not proof of accuracy.
The UI must show the review warning before approving translation and on the result.
Hard failures never silently fall back to a plain-text PDF.

## Reproduction

Generate the synthetic English fixture with `scripts/make_fixtures.py`, then run
`python -m scripts.verify_scans /results/fresh-folder` inside the runtime with the
fixture folder at `/fixtures`, read-only assets at `/assets` and a writable `/results`.
The check exercises 22 output languages on a PNG, plus scanned/mixed PDF, a tilted
JPEG and a dark screenshot. It checks counts, table text, amounts and pixel preservation
of ruled grids/nontext regions. Review generated previews visually too.

The catalogs are human-authored layout tests, not evidence of live AI quality. The
tilted synthetic photo has a known `Item`/`ltem` OCR ambiguity; its reviewed catalog
accepts both for testing. Production does not hard-code that correction.

## Third-party notices and source

- Tesseract: Apache-2.0, https://github.com/tesseract-ocr/tesseract/blob/5.3.0/LICENSE
- Tesseract trained data: Apache-2.0, https://github.com/tesseract-ocr/tessdata_best/blob/main/LICENSE
- The verified compressed model distribution: https://github.com/naptha/tessdata
- Leptonica: BSD-2-Clause, https://github.com/DanBloomberg/leptonica/blob/1.82.0/leptonica-license.txt
- OpenCV: Apache-2.0, https://github.com/opencv/opencv/blob/5.x/LICENSE
- Pillow: HPND (with bundled component notices), https://github.com/python-pillow/Pillow/blob/main/LICENSE

System package notices are retained under `/usr/share/doc` in the runtime. No model
binaries, API keys, customer files or private Aalam code are published in this repository.
The new service source and build/provision instructions are included in this release.
Unchanged BabelDOC/PyMuPDF/MuPDF source archives and patches remain linked from service-76.
