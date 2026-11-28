# Data processing in this standalone preview

Disclosure version: `openai-text-v1`. Reviewed: 2026-11-28.

## Local catalog

The original PDF is parsed locally. Source blocks are looked up in a local JSON file.
No third-party AI request is made. Models/fonts must be provisioned beforehand.
Scanned PDF, photos and screenshots are recognized with local Tesseract. Images are
not sent to an OCR cloud service. Recognized text has the same privacy implications
as native document text and requires permission before the selected AI provider call.

## OpenAI mode

Recipient: **OpenAI**, using its API at `api.openai.com`.
Purpose: translate document text into the selected target language.
Data: extracted paragraphs and table text, which may include names, addresses, amounts
or any other personal/confidential data present in the selected document. No automatic
redaction is promised. Source/target language and model are included. This adapter does
not send the PDF file, images, original filename or a messenger account identifier.

The CLI requires `--allow-ai-data` for each invocation. Closing/cancelling a command or
omitting that option is not consent. The provider also checks permission on every
request; `revoke()` blocks subsequent requests in that instance. Already transmitted
data cannot be recalled. A hosted client must implement its own authenticated,
versioned, durable end-user consent and revocation checks before every request; the
CLI flag is not a substitute for an in-app consent screen.

Requests use HTTPS, disallow redirects, disable environment HTTP proxies and set
`store: false`. The adapter does not log requests or raw error responses. No automatic
retry is performed.

OpenAI states that API data is not used for training by default unless the customer
opts in. Standard abuse-monitoring logs may retain content for up to 30 days, with
exceptions described in its terms. `store: false` does not eliminate all provider
retention. Retention/caching depends on model, account settings and applicable terms;
this tool does not assert that Zero Data Retention is enabled.

Primary sources:
- https://developers.openai.com/api/docs/guides/your-data
- https://openai.com/policies/privacy-policy/

## Local retention and deletion

Input files remain where their owner placed them. Private temporary copies, plans,
translation maps, parser logs and per-job metadata are deleted on normal return and
handled exceptions. The output directory contains only the final PDF and quality
report. Delete that directory to remove results. A hard kill, machine crash or power
failure can leave temporary files: production operators must supply startup/expiry
cleanup and encrypted storage. File deletion is not guaranteed secure disk erasure.

Asset warmup downloads model/font resources separately and must not be run while
processing confidential documents. It sends download requests to upstream asset hosts,
not document contents. No analytics or telemetry has been added by this repository.
