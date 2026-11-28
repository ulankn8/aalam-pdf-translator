# SPDX-License-Identifier: AGPL-3.0-only
"""Record asset identities; this does not grant rights to redistribute assets."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1]).resolve()
rows = []
for directory in ('cmap', 'fonts', 'models', 'tiktoken'):
    for path in sorted((root / directory).rglob('*')):
        if path.is_file():
            digest = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024*1024), b''):
                    digest.update(chunk)
            rows.append({'file': str(path.relative_to(root)), 'bytes': path.stat().st_size,
                         'sha256': digest.hexdigest()})
print(json.dumps({'babeldoc': '0.7.1', 'files': rows}, indent=2))
