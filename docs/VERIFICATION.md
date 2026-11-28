# Standalone verification — 2026-11-28

## Verified

- A newly built `python:3.12-slim-bookworm` container installs dependencies and copies
  only the four independent runtime source files and license/notice. It contains no
  Aalam messenger checkout or private API adapter.
- All 18 unit/contract tests passed in that clean container.
- Two synthetic native-text PDFs (English and Chinese) completed the entire pipeline
  in the clean container with networking disabled, read-only root, dropped capabilities,
  2 GiB memory limit and a private temporary filesystem.
- The provider was a local reviewed translation catalog. No AI keys, messenger account,
  database, account API or payment was needed.
- All 24 table cells across the two examples match expected Russian text/numbers.
  The page sizes and original stroked table-grid coordinates remain unchanged.
- English minimum text size: 10.2pt, no small-text warning.
- Chinese minimum text size: 7.8pt in an expanded body sentence. The quality report
  correctly sets `reviewRequired: true` and identifies page 1. Table text remains 11pt.
- Output page images were inspected: no missing table translations, clipped cell text
  or altered numeric values were observed. The Chinese body-text size is a limitation.
- Temporary work directories are removed on normal success and handled failure.
  Existing output directories are refused; failed renders publish no partial output.
- The mocked provider tests verify denial/revocation, outbound payload, error redaction,
  refusal/truncation, number preservation, no retries and rejection of redirects.
- The parser environment excludes provider credentials, account variables and proxies.

## Not established by these tests

- Actual OpenAI model translation quality/availability/cost: no paid live call was made.
- Robustness for arbitrary documents, scans, complex typography or all languages.
- A production HTTP service, OS-level parser isolation for networked AI mode, crash
  recovery, persistent end-user consent, account quotas or cancellation.
- A legal conclusion about a future private application's integration or a complete
  corresponding-source offer for a distributed runtime with all native dependencies.

This preview is independently runnable source. It does not enable the old private
two-pass integration in Aalam and does not claim that such an integration is cleared.

## Private file-service checks, 2026-11-28

24 Python tests passed, including unpublished-upload races, symlink rejection, bounded
reads, confirmation before publishing text, malformed plans and active PDF actions.
The isolated service processed English and Chinese synthetic PDFs with a local catalog.
The English input was padded to exactly 70 MiB to exercise the input boundary. Both
finished with 12 table cells. English minimum text was 10.2 pt; Chinese 7.8 pt and correctly
reported reviewRequired. No customer files or external translation requests were used.
The package audit found the base image's old pip; the Dockerfile and lock now update it
before installing dependencies. Subsequent build/audit results must be recorded separately.


## Multilingual update — 2026-11-28

- The allowlist accepts all 22 document languages as source or target. This replaces
  the initial en/zh-to-ru restriction; it is not a claim of perfect layout on every PDF.
- The final synthetic catalog run passed 22 targets: 264 table cells, all headings
  and paragraphs, unchanged page/grid geometry and numeric values.
- Kyrgyz, Chinese and Arabic source fixtures also passed translation back to English.
  These are fresh synthetic fixtures; the upstream engine rejects its own marked PDFs.
- Arabic uses HarfBuzz-shaped text with Unicode-normalized copyable text, including
  lam/alif ligatures. Table extraction's visual glyph order is accounted for only in
  the test comparator; the document text stream is checked in logical reading order.
- Inspected rendered Kyrgyz, Chinese, Japanese, Korean, Armenian, Georgian and Arabic
  pages. No clipped table text or missing characters in these examples.
- 30 unit/security tests pass, including escaped HTML, font mapping, RTL source
  extraction, explicit language validation and non-overlapping paragraph regions.
- The public tests use local catalogs. They do not contact an AI or validate the
  linguistic quality of arbitrary machine translations.

Limits remain: native-text PDFs only, 70 MiB input, 40 pages, 50,000 UTF-16 units,
10 MiB output. Dense, scanned, interactive and mixed-direction documents require
separate handling or manual review. Dependencies and native security patches unchanged.
