# License and integration review

This is the source of a standalone PDF service. It does not include a private Aalam repository,
credentials, customer documents, models, font files, installed dependencies or a built
container. All project code needed for its document-to-result workflow is in this repo.

## Source code

- Our files: AGPL-3.0-only, explicit SPDX headers and root LICENSE.
- BabelDOC 0.7.1: AGPL-3.0. https://github.com/funstory-ai/BabelDOC/blob/main/LICENSE
- PyMuPDF 1.28.2 (MuPDF security patch 3984925)/MuPDF: AGPL/commercial. https://pymupdf.readthedocs.io/en/latest/about.html
- NumPy 2.5.5: BSD-3-Clause plus bundled-component notices. https://numpy.org/doc/stable/license.html

`dependencies-tested.json` records package versions, their license metadata and upstream
project URLs. `requirements-tested.lock` records the exact tested Python environment.
Metadata is not a replacement for auditing each package's actual license files. Installers
must retain upstream notices. Obtain complete corresponding source and build materials
for the actual versions you deploy/distribute; a list of package names alone is not a
complete binary-distribution source offer.

The generated runtime installs these dependencies from their package hosts; this Git
repository does not distribute the installed runtime. Before distributing an image,
resolve the entire source offer, OS-package notices and bundled native libraries.

## Assets

`assets-tested.json` fingerprints the local assets used in verification. Assets are not
vendored. BabelDOC's pinned version embeds asset hashes, but its asset mirrors include
mutable branches. Record and compare downloaded hashes before deployment.

- Font upstreams and license links: https://github.com/funstory-ai/BabelDOC-Assets#fonts-and-licenses
  They include OFL-1.1, Unlicense and font-specific notices. Preserve required notices,
  reserved names and any embedding/redistribution conditions of each actual font.
- ONNX model used: https://huggingface.co/wybxc/DocLayout-YOLO-DocStructBench-onnx
- Original model: https://huggingface.co/juliozhao/DocLayout-YOLO-DocStructBench
  Both the original model card and its converted ONNX model card were checked on 2026-11-28 and declare Apache-2.0. Preserve the model attribution and license. This does not establish rights to arbitrary documents submitted by a user.
- CMaps and tokenizer resources also require their original notices. The inventory
  identifies bytes; it does not assert a single license applies to all assets.
- Example generation uses PyMuPDF's built-in CJK font. No Apple system font is copied.
- The container's DejaVu font is supplied by its OS package; keep that package's notices
  with a distributed runtime. Output PDF attribution/producer metadata is not stripped
  deliberately; do not remove required upstream notices.

## Boundary from Aalam

No private Aalam API route, account token, job protocol, wallet, database schema or
shared document plan is required. The public boundary is a complete input PDF plus
languages and a complete result PDF/report. The program can be used by itself.

The old two-pass messenger integration is not activated or silently replaced by this
repository. The current private-file service exchanges a whole PDF/result with callers and plain text batches with a language broker; internal PDF plans are not part of either interface. Evaluate each client integration as actually implemented.
Do not claim that any use of separate processes, HTTP, containers or servers is
automatically exempt from copyleft obligations.

Relevant primary sources:
- https://www.gnu.org/licenses/gpl-faq.html#MereAggregation
- https://www.gnu.org/licenses/gpl-faq.html#AggregateContainers
- https://www.gnu.org/licenses/agpl-3.0.html (sections 1 and 13)
- https://artifex.com/licensing

For a hosted modified AGPL deployment, offer the corresponding source of the deployed
version prominently to remote users, free of charge, with our modifications, license,
build/run instructions and applicable dependency source/materials. Keep that offer
updated. Buying commercial rights for one dependency does not change another's terms.

This engineering record identifies scope and remaining verification. It is not an
assurance of legal compliance for an as-yet-unimplemented private client integration.

## Hosted service 76 source offer

The `service-76` GitHub release includes the exact project revision, all three native patches, build instructions, upstream source archives and applicable collected notices. Runtime images and customer documents are not published. The dependency manifest identifies upstream archives and versions; ONNX Runtime is an unmodified MIT-licensed wheel whose upstream project URL is recorded separately because the matching source tag was unavailable when this release was assembled. No claim is made that the source bundle is a distributable complete container image. Users of the hosted service can obtain these sources without an account or charge.


### Multilingual update

`service-76-languages-r1` publishes the changed service, renderer, language allowlist and
reproducible tests. Dependency versions, assets and native patches remain those of
`service-76`; its upstream source bundle and notices apply unchanged. No additional
proprietary fonts, user files, API credentials or private Aalam code are included.

### Scan update

`service-76-scans` adds our OCR/reconstruction code, model checksum manifest, provisioning
script and reproducible scan tests. See [OCR.md](OCR.md) for the additional Tesseract,
Leptonica, OpenCV, Pillow and trained-data notices. Existing AGPL upstream source bundles
and native patches are unchanged; no model binaries or customer inputs are published.
