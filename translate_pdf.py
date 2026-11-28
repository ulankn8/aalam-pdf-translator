# SPDX-License-Identifier: AGPL-3.0-only
"""Translate a PDF independently: document + languages -> PDF and quality report."""
import argparse
import hashlib
from languages import LANGUAGES, valid_pair
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

from layout_worker import MAX_BYTES, check_translation, private_json, segment_id
from providers import CatalogTranslator, DISCLOSURE, DISCLOSURE_VERSION, OpenAITranslator
from runtime import run_worker


def translate(input_path, output_dir, source, target, font, assets, provider):
    """No internal plan/segments cross this tool's public file boundary."""
    if not valid_pair(source, target):
        raise ValueError("Unsupported document language")
    input_path, output_dir, font, assets = map(Path, (input_path, output_dir, font, assets))
    if output_dir.exists():
        raise ValueError("Choose a new result directory; existing files are never overwritten")
    if not font.is_file() or not assets.is_dir():
        raise ValueError("Provision local model assets and a legally usable Unicode font first")
    if not input_path.is_file() or not 0 < input_path.stat().st_size <= MAX_BYTES:
        raise ValueError("Choose a PDF no larger than 70 MB")
    # All temporary documents, plans, text and logs are private and removed on return/error.
    with tempfile.TemporaryDirectory(prefix="pdf-translate-") as temp:
        root = Path(temp)
        original = root / "original.pdf"
        with input_path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        if not 0 < len(data) <= MAX_BYTES:
            raise ValueError("PDF exceeds the size limit")
        original.write_bytes(data)
        original.chmod(0o600)
        plan_path = root / "plan.json"
        run_worker(["plan", original, "--source", source, "--target", target,
                    "--work", root / "planning", "--plan", plan_path], root, assets.resolve())
        plan = json.loads(plan_path.read_text())
        translations = {}
        deadline = time.monotonic() + 1200
        for segment in plan["segments"]:
            if time.monotonic() > deadline:
                raise ValueError("Document translation timed out; partial results were discarded")
            text = segment["text"]
            if segment["id"] != segment_id(text):
                raise ValueError("Invalid internal segment identity")
            translated = provider.translate(text, source, target)
            check_translation(text, translated)
            translations[segment["id"]] = translated
        translated_path = root / "translations.json"
        private_json(translated_path, translations)
        rendered = root / "translated.pdf"
        run_worker(["render", original, "--work", root / "rendering", "--plan", plan_path,
                    "--translations", translated_path, "--output", rendered,
                    "--font", font.resolve()], root, assets.resolve())
        quality = json.loads(rendered.with_suffix(".quality.json").read_text())
        quality.update({"provider": provider.name, "source": source, "target": target,
                        "inputSha256": hashlib.sha256(data).hexdigest(),
                        "aiDisclosureVersion": DISCLOSURE_VERSION if provider.name == "openai" else None})
        # Exclusive directory creation reserves the result. Remove a partial result on failure.
        output_dir.mkdir(mode=0o700)
        try:
            with (output_dir / "translated.pdf").open("xb") as stream:
                stream.write(rendered.read_bytes())
            (output_dir / "translated.pdf").chmod(0o600)
            private_json(output_dir / "quality.json", quality)
        except BaseException:
            shutil.rmtree(output_dir)
            raise
    return quality


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, epilog=DISCLOSURE)
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--source", choices=LANGUAGES, required=True)
    parser.add_argument("--target", choices=LANGUAGES, required=True)
    parser.add_argument("--font", type=Path, required=True)
    parser.add_argument("--assets", type=Path, default=Path.home() / ".cache/babeldoc")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--catalog", type=Path, help="local source-text -> translated-text JSON; no AI requests")
    group.add_argument("--openai-model", help="operator-selected OpenAI API model; requires explicit permission")
    parser.add_argument("--allow-ai-data", action="store_true", help=DISCLOSURE)
    args = parser.parse_args()
    try:
        provider = (CatalogTranslator(args.catalog) if args.catalog else
                    OpenAITranslator(args.openai_model, allow_ai_data=args.allow_ai_data))
        quality = translate(args.input, args.output_dir, args.source, args.target,
                            args.font, args.assets, provider)
        print(json.dumps({"status": "complete", "reviewRequired": quality["reviewRequired"]}))
    except (ValueError, OSError):
        # Errors in parser/provider libraries can contain document text or secrets.
        # CLI intentionally exposes no exception text; it never dumps request bodies/logs.
        print("Translation failed. Check consent, provider settings, supported PDF and font. "
              "No partial result was published.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
