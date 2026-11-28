# SPDX-License-Identifier: AGPL-3.0-only
"""One document, no network, readonly input. Only bounded JSON leaves stdout."""
import base64
import contextlib
import json
import os
from pathlib import Path
import resource
import sys

os.umask(0o077)
resource.setrlimit(resource.RLIMIT_CPU, (240, 240))
resource.setrlimit(resource.RLIMIT_FSIZE, (100 * 1024 * 1024, 100 * 1024 * 1024))
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
home = Path('/tmp/private-home')
cache = home / '.cache/babeldoc'
cache.mkdir(parents=True)
for name in ('fonts','models','cmap','tiktoken','ocr'):
    (cache/name).symlink_to(Path('/assets')/name)
os.environ['HOME'] = str(home)
result = {'error': 'LAYOUT_FAILED'}
try:
    with open('/tmp/layout.log','w') as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
        from layout_worker import offline, prepare, render
        offline()
        if sys.argv[1] == 'plan':
            task=json.loads(Path('/input/task.json').read_text())
            plan=prepare(Path('/input/original.pdf'),task['source'],task['target'],Path('/tmp/work'),Path('/tmp/plan.json'))
            result={'plan':plan}
        elif sys.argv[1] == 'render':
            quality=render(Path('/input/original.pdf'),json.loads(Path('/input/plan.json').read_text()),
                           json.loads(Path('/input/translations.json').read_text()),Path('/tmp/work'),
                           Path('/tmp/translated.pdf'),Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'))
            output=Path('/tmp/translated.pdf')
            if output.stat().st_size > 10*1024*1024:
                raise ValueError('output limit')
            result={'pdf':base64.b64encode(output.read_bytes()).decode(), 'quality':quality}
        else:
            raise ValueError('Unsupported operation')
except Exception as error:
    message=str(error).lower()
    code='LAYOUT_FAILED'
    if 'ocr models' in message: code='OCR_MODELS'
    elif 'ocr quality' in message: code='OCR_QUALITY'
    elif 'scan' in message: code='SCAN'
    elif any(x in message for x in ('overflow','does not fit','too small')): code='OVERFLOW'
    elif any(x in message for x in ('font','glyph')): code='FONT'
    elif any(x in message for x in ('numeric','placeholders')): code='CHANGED_VALUES'
    elif any(x in message for x in ('limit','characters','oversized')): code='LIMIT'
    result={'error':code}
sys.stdout.write(json.dumps(result,ensure_ascii=False))
