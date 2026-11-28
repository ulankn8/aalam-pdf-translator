# SPDX-License-Identifier: AGPL-3.0-only
import hashlib,json,urllib.request
from pathlib import Path
for item in json.loads(Path('/build/native-source.json').read_text()):
    with urllib.request.urlopen(item['url'],timeout=180) as response:data=response.read()
    if hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('Source checksum mismatch')
    Path('/build',item['file']).write_bytes(data)
