# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit asset provisioning only; never called while processing a document."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import urllib.request


def provision(destination):
    manifest = json.loads((Path(__file__).resolve().parents[1]/'docs/ocr-models.json').read_text())
    destination.mkdir(parents=True, exist_ok=True)
    for name, record in manifest.items():
        target = destination/(name+'.traineddata')
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == record['sha256']:
            continue
        with urllib.request.urlopen(record['url'], timeout=90) as response:
            compressed = response.read(32*1024*1024+1)
        if len(compressed)>32*1024*1024:
            raise ValueError('Compressed asset limit')
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
            data=stream.read(record['bytes']+1)
        if len(data)!=record['bytes'] or hashlib.sha256(data).hexdigest()!=record['sha256']:
            raise ValueError('Asset checksum mismatch: '+name)
        temporary=target.with_suffix('.part')
        temporary.write_bytes(data)
        temporary.chmod(0o644)
        temporary.replace(target)
    print('Verified OCR models: '+str(len(manifest)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination',type=Path)
    provision(parser.parse_args().destination)
