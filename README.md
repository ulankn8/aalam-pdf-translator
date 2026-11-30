# Aalam PDF Translator

Independent PDF translation preview with layout preservation and ruled-table text repair.
It accepts a PDF, JPEG, PNG or WebP and language pair and produces `translated.pdf` and `quality.json`.
It runs without the Aalam messenger, accounts, database, wallet, private server or job API.

**Limited rollout: verify each result before use.** Source and target can be any of the
22 document languages in `languages.py`, including Kyrgyz, Chinese and Arabic.
Scanned PDFs, photos and screenshots use offline coordinate OCR. PDF rotations,
annotations, forms and signed documents are rejected. The current limits are 70 MB,
40 native-text pages (10 pages for scans/mixed PDFs), 50,000 UTF-16 units,
200 text blocks and 4,000 units per block. Complex/unruled tables are not guaranteed.
Check the final PDF visually, especially names, numbers and small text.

## Installation

Use the Docker build below for untrusted documents: it rebuilds MuPDF with the security patch in `patches/`. The following direct Python installation is for development with trusted fixtures only; it installs the unpatched upstream PyMuPDF wheel. Use Python 3.12.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -c requirements-tested.lock
```

`requirements-tested.lock` records the tested Linux environment, not a cross-platform
hash-locked build. `docs/dependencies-tested.json` records installed package metadata.

BabelDOC needs local model/font/CMap/tokenizer assets. Review their independent licenses
in [LICENSING](docs/LICENSING.md) before acquiring or redistributing them. This explicit
preparation step downloads assets; document processing itself does not auto-download:

```sh
python -c 'from babeldoc.assets.assets import warmup; warmup()'
python scripts/inventory_assets.py "$HOME/.cache/babeldoc" > assets-local.json
```

Compare the asset identities to `docs/assets-tested.json`. Use a legally usable Unicode
font with Latin, Cyrillic, Armenian, Georgian and Arabic coverage for table output
(the deployed runtime uses DejaVu Sans). Chinese, Japanese and Korean table output uses
the corresponding Source Han Sans TrueType faces from the verified offline assets.
No fonts, model binaries, documents or container images are distributed in this repository.

## Translate using OpenAI

Provide your own OpenAI API key privately as `OPENAI_API_KEY` in the runner environment;
do not put it in source, shell arguments or document files. Select a text model available
to your account. No paid request is made by installation or the test suite.

Before selecting `--allow-ai-data`, read [PRIVACY](docs/PRIVACY.md). Extracted text,
including table text and any personal data in it, is sent to **OpenAI** for translation.
The original PDF, images, filename and messenger account are not sent to the provider.
Calls are chargeable under your provider agreement. Without the flag, sending is blocked.

```sh
python translate_pdf.py original.pdf result \
  --source en --target ru \
  --font /path/to/DejaVuSans.ttf \
  --openai-model YOUR_AVAILABLE_TEXT_MODEL --allow-ai-data
```

The result directory must not already exist. `quality.json` reports the input hash,
language pair, selected provider, consent disclosure version, table cell count and
whether small text needs review. It contains no extracted or translated document text.
There is no automatic retry or resume; a failed/timeout request can still incur a
provider charge. Do not blindly restart expensive jobs.

## Offline catalog mode and reproducible examples

A local JSON catalog maps exact extracted source strings to translations. This mode
is useful for human-reviewed translation catalogs and deterministic layout tests. It
is **not evidence of live AI translation quality**. Missing entries fail the job.

```sh
python scripts/make_fixtures.py
python translate_pdf.py output/fixtures/en.pdf output/check-en \
  --source en --target ru --catalog output/fixtures/en.json \
  --font /path/to/DejaVuSans.ttf
python translate_pdf.py output/fixtures/zh.pdf output/check-zh \
  --source zh --target ru --catalog output/fixtures/zh.json \
  --font /path/to/DejaVuSans.ttf
python scripts/verify_fixtures.py
python -m unittest discover -s tests -v
```

The generated examples contain invented product names and amounts. Verification checks
all 24 table cells across both documents, table/page geometry and numbers, and exports
page images for inspection. Generated PDFs/images remain ignored by Git.

## Container

Build locally with `docker build -t aalam-pdf-translator:preview .`. Provision assets
separately, then mount only the required input, result folder and immutable assets.
For offline catalogs, use `--network none`, a read-only filesystem, private `/tmp`,
a memory limit and `--cap-drop ALL`. Override the entrypoint to run tests if needed.
The image is not published by this repository.

## Design and boundaries

1. The runner creates a private temporary copy of the input.
2. A bounded subprocess plans layout and collects text, with a fresh per-job cache.
3. The runner translates with its own provider. It does not call the Aalam backend.
4. A second local pass restores layout, repairs detected table cells, preserves numbers
   and checks minimum text size. Missing blocks or overflow fail instead of silently
   returning a partially translated file.
5. Only the complete PDF and quality report leave the tool. Temporary text, plans and
   logs are removed on ordinary success or failure.

Internal plans and segment maps belong entirely to this repository. They are not a
public integration API. A future client should exchange whole documents and results;
it must not import layout internals or manage the internal translation stages.

The parser receives no API credentials. Its Python sockets are disabled as defense in
depth; **this is not a security sandbox against native-code exploits**. For untrusted
documents in production, provision an OS-enforced isolated parser, egress restrictions,
authentication, durable consent/revocation, quotas, cancellation and crash cleanup.
This CLI does not open a web port and is not a ready-to-expose HTTP server.

## Deployed source and security patch

The scan update is published as [service-76-scans](https://github.com/ulankn8/aalam-pdf-translator/releases/tag/service-76-scans). The unchanged upstream source archives, checksums and notices remain available in [service-76](https://github.com/ulankn8/aalam-pdf-translator/releases/tag/service-76). Build instructions, all service modifications and native patches are in this repository. No Aalam account data, credentials or customer PDFs are included.

The Docker build compiles PyMuPDF 1.28.2 against MuPDF 1.28.2 with upstream fix `3984925b660afb8a781ddf504021e91be1bc671e`. Two Python 3 compatibility patches are also included. Native source downloads are SHA-256 verified using `docs/native-source.json`. This backport addresses the identified signature-lock double free; it is not a claim that the parser is free of every vulnerability. Keep the per-document OS isolation enabled.

## License and source availability

This repository's code is **AGPL-3.0-only**, see [LICENSE](LICENSE) and [NOTICE](NOTICE).
Dependencies and assets retain their own terms. This license grant applies only to this
standalone repository; it does not change the license of a separate application.
Publishing this source preview is not a legal conclusion about every future integration.
Before hosting a modified AGPL service or distributing an assembled runtime, establish
the complete corresponding-source/notice offer for that actual deployment and give
users a prominent working source link. See [LICENSING](docs/LICENSING.md).

## Isolated complete-document service

The optional private file service and generic text broker are documented in
[docs/SERVICE.md](docs/SERVICE.md). Parsing and rendering run in separate containers
without network, credentials, other documents, or access to the container engine.
Use the supplied catalog broker to reproduce the full flow without any messenger.
The input limit is 70 MiB. Existing page, text and output limits still apply.

## Language and shaping support

Language codes: `ru ky kk uz uz_cyrl tg az hy be ka uk en zh ko tr de ar ja fr es it pt`.
All are accepted as source and target. Chinese/Japanese/Korean select separate fonts;
Korean and Simplified Chinese are normalized to the layout engine's language codes.
Arabic output uses shaped, bidirectional HTML text regions within the original paragraph
and table bounds. It does not rearrange the original page or mirror table columns.
Regions that cannot fit readably fail instead of silently clipping. Dense documents,
complex mixed-direction layouts, scans and unruled tables still require manual review.

`scripts/verify_languages.py` checks a synthetic ruled table against local translation
catalogs for all 22 targets (page/grid/numbers/text). This validates rendering, not the
quality of machine translation. Run it inside the built image with this repository at
`/translator`, the synthetic English fixture at `/fixtures/en.pdf`, verified assets at
`/assets`, and a fresh writable result directory.

For an OCR update on an already verified service-76 installation,
`docker build -f Dockerfile.update --build-arg BASE_IMAGE=aalam-pdf-translator:1.0.0-76-languages -t pdf-translator:scans .`
reuses the existing patched native runtime and installs Tesseract. Record and verify the base image identity
and dependency versions before using this recipe. It must not be based on an
unpatched upstream wheel. The full Dockerfile remains the from-source build recipe;
its upstream native build may need more than 2 GiB of build RAM. Runtime document
containers still use the independent 2 GiB resource limit.

## Scans, photos and screenshots

See [docs/OCR.md](docs/OCR.md) for limits, offline provisioning, licenses and checks.
Printed text is recognized locally with Tesseract; only recognized text reaches the
selected translation provider after permission. Ruled table cells retain their positions,
and the raster page underlay retains lines, pictures and colors. Output text is searchable.
Small camera tilts are straightened. This is reconstruction, not recovery of the source
Word/Excel file: original fonts, complex perspective, handwriting and every unruled table
are not guaranteed. Every OCR result requires review, especially names and numbers.

### iOS camera compatibility — 30 November 2026

The `service-76-camera` patch accepts raster-only camera PDFs whose longest page
side is at most 2000 PDF points, as produced by Aalam iOS 76. Native text PDFs
retain the 1500-point limit. OCR rasterization still caps the longest side at
3000 pixels and accepts at most 10 scanned pages; the 70 MiB upload limit and
active-content rejection are unchanged. Source and the camera-size regression
test are included here. Build with `Dockerfile.update`, using the verified
`service-76-scans` image as `BASE_IMAGE`.
