# SPDX-License-Identifier: AGPL-3.0-only
"""Reference language-service broker. Works without a messenger or private API."""
import argparse
from pathlib import Path
import time
from languages import valid_pair
from providers import CatalogTranslator, OpenAITranslator, DISCLOSURE
from service import JOB, read_json, write_json


def process(spool,provider):
    for job in Path(spool).iterdir():
        if not JOB.fullmatch(job.name) or job.is_symlink() or not job.is_dir(): continue
        if not (job/'approve').exists() or (job/'cancel').exists() or (job/'translation-response.json').exists(): continue
        if not (job/'translation-request.json').exists(): continue
        try:
            task=read_json(job,'task.json',4096)
            if time.time()>task['expires']: continue
            request=read_json(job,'translation-request.json',1024*1024)
            if not valid_pair(request['source'], request['target']) or not 1<=len(request['texts'])<=200:
                raise ValueError('Invalid batch')
            if any(not isinstance(t,str) or not t or len(t.encode('utf-16-le'))//2>4000 for t in request['texts']):
                raise ValueError('Invalid text')
            if sum(len(t.encode('utf-16-le'))//2 for t in request['texts'])+len(request['texts'])-1>50000:
                raise ValueError('Batch limit')
            translations=[]
            for text in request['texts']:
                if not job.is_dir() or (job/'cancel').exists(): raise ValueError('Cancelled')
                translations.append(provider.translate(text,request['source'],request['target']))
            write_json(job,'translation-response.json',{'translations':translations})
        except Exception:
            if job.is_dir() and not job.is_symlink(): write_json(job,'translation-response.json',{'error':'TRANSLATION_FAILED'})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__,epilog=DISCLOSURE)
    parser.add_argument('--spool',type=Path,required=True)
    choice=parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--catalog',type=Path)
    choice.add_argument('--openai-model')
    parser.add_argument('--allow-ai-data',action='store_true')
    args=parser.parse_args()
    provider=CatalogTranslator(args.catalog) if args.catalog else OpenAITranslator(args.openai_model,allow_ai_data=args.allow_ai_data)
    while True:
        process(args.spool,provider)
        time.sleep(1)
