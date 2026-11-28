# SPDX-License-Identifier: AGPL-3.0-only
"""Private file service: complete document in, complete document out.

All PDF plans, cell geometry, segment identities and rendering stay in this program.
An optional separate language service receives only ordinary text batches.
"""
import argparse
import base64
import hashlib
from languages import valid_pair
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import tempfile
import threading
import time

from layout_worker import check_translation, segment_id, utf16_length
from sandbox import parse_in_container,cleanup_parsers

JOB=re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


def read_file(directory,name,limit):
    if '/' in name or name in ('.','..'): raise ValueError('Invalid filename')
    parent=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fd=os.open(name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=parent)
        with os.fdopen(fd,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>limit:
                raise ValueError('Invalid service file')
            data=stream.read(limit+1)
        if len(data)>limit: raise ValueError('Service file limit')
        return data
    finally:
        os.close(parent)


def read_json(directory,name,limit=1024*1024):
    return json.loads(read_file(directory,name,limit))


def write_file(directory,name,data):
    if '/' in name or name in ('.','..'): raise ValueError('Invalid filename')
    parent=os.open(directory,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    temp='.write-'+os.urandom(12).hex()
    try:
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=parent)
        with os.fdopen(fd,'wb') as stream: stream.write(data)
        if os.geteuid()==0: os.chown(temp,1000,1000,dir_fd=parent,follow_symlinks=False)
        os.replace(temp,name,src_dir_fd=parent,dst_dir_fd=parent)
    finally:
        try: os.unlink(temp,dir_fd=parent)
        except FileNotFoundError: pass
        os.close(parent)


def write_json(directory,name,value):
    write_file(directory,name,json.dumps(value,ensure_ascii=False).encode())


def validate_plan(plan,content,source,target):
    if not isinstance(plan,dict) or plan.get('version')!='pdf-layout-v1' or plan.get('sha256')!=hashlib.sha256(content).hexdigest():
        raise ValueError('Invalid parser plan')
    if plan.get('source')!=source or plan.get('target')!=target or type(plan.get('pages')) is not int or not 1<=plan['pages']<=40:
        raise ValueError('Invalid parser metadata')
    segments=plan.get('segments')
    if not isinstance(segments,list) or not 1<=len(segments)<=200: raise ValueError('Invalid segment count')
    texts=[]
    for item in segments:
        if not isinstance(item,dict) or not isinstance(item.get('text'),str) or not 1<=utf16_length(item['text'])<=4000 or item.get('id')!=segment_id(item['text']):
            raise ValueError('Invalid segment')
        texts.append(item['text'])
    if len({x['id'] for x in segments})!=len(segments) or sum(map(utf16_length,texts))+len(texts)-1>50000:
        raise ValueError('Invalid document size')
    return texts


class DocumentService:
    def __init__(self,spool,work,assets,image):
        self.spool,self.work,self.assets=map(Path,(spool,work,assets))
        self.image=image
        self.spool.mkdir(parents=True,exist_ok=True)
        self.work.mkdir(parents=True,exist_ok=True,mode=0o700)

    def active(self,job):
        return job.is_dir() and not job.is_symlink() and not (job/'cancel').exists()

    def stage(self,operation,work,job):
        result=parse_in_container(operation,work,self.assets,self.image,lambda:not self.active(job))
        if 'error' in result: raise ValueError(result['error'])
        return result

    def process(self,job):
        if not JOB.fullmatch(job.name) or not self.active(job): return
        # The client publishes task.json last. An upload directory alone is not a job.
        if not (job/'task.json').exists(): return
        task=read_json(job,'task.json',4096)
        if not valid_pair(task.get('source'), task.get('target')): raise ValueError('Unsupported pair')
        if type(task.get('expires')) not in (int,float) or time.time()>task['expires'] or task['expires']>time.time()+8*86400:
            raise ValueError('Expired job')
        state=read_json(job,'state.json',4096) if (job/'state.json').exists() else {'status':'QUEUED'}
        if state.get('status') in ('DONE','FAILED'): return
        if state.get('status')=='REVIEW' and not (job/'approve').exists(): return
        if state.get('status')=='TRANSLATING' and (job/'translation-request.json').exists() and not (job/'translation-response.json').exists(): return
        work=self.work/job.name
        if not work.exists():
            work.mkdir(mode=0o700)
            if os.geteuid()==0: os.chown(work,1000,1000)
        if work.is_symlink(): raise ValueError('Unsafe working directory')
        if not (work/'original.pdf').exists():
            write_file(work,'original.pdf',read_file(job,'input.pdf',70*1024*1024))
            write_json(work,'task.json',{'source':task['source'],'target':task['target']})
        content=read_file(work,'original.pdf',70*1024*1024)
        if not (work/'plan.json').exists():
            write_json(job,'state.json',{'status':'PREPARING'})
            plan=self.stage('plan',work,job)['plan']
            texts=validate_plan(plan,content,task['source'],task['target'])
            write_json(work,'plan.json',plan)
            state={'status':'REVIEW','pages':plan['pages'],'characters':sum(map(utf16_length,texts)),
                   'totalParts':len(texts),'completedParts':0}
            if plan.get('mode') == 'ocr-layout-v1':
                state['quality']={'version':'pdf-layout-v1','pages':plan['pages'],'tableCells':sum(r['table'] for p in plan['rasterPages'] for r in p['regions']), 'minimumTextSize':None,'reviewRequired':True,'smallTextPages':[], 'ocrUsed':True,'ocrLowConfidencePages':[i+1 for i,p in enumerate(plan['rasterPages']) if any(r['confidence']<90 for r in p['regions'])]}
            write_json(job,'state.json',state)
        else:
            plan=read_json(work,'plan.json',2*1024*1024)
            texts=validate_plan(plan,content,task['source'],task['target'])
        state={**state,'pages':plan['pages'],'characters':sum(map(utf16_length,texts)),
               'totalParts':len(texts),'completedParts':state.get('completedParts',0)}
        if not (job/'approve').exists():
            write_json(job,'state.json',{**state,'status':'REVIEW'})
            return
        # Ordinary language-service request. No PDF structures, filename, account or keys.
        if not (work/'translations.json').exists():
            request={'source':task['source'],'target':task['target'],'texts':texts}
            if not (job/'translation-request.json').exists(): write_json(job,'translation-request.json',request)
            state={**state,'status':'TRANSLATING','totalParts':len(texts)}
            write_json(job,'state.json',state)
            if not (job/'translation-response.json').exists(): return
            response=read_json(job,'translation-response.json',4*1024*1024)
            if response.get('error'): raise ValueError('TRANSLATION_FAILED')
            translations=response.get('translations')
            if not isinstance(translations,list) or len(translations)!=len(texts): raise ValueError('Incomplete translation')
            for source,target in zip(texts,translations): check_translation(source,target)
            write_json(work,'translations.json',{segment_id(text):value for text,value in zip(texts,translations)})
        write_json(job,'state.json',{**state,'status':'RENDERING','completedParts':len(texts)})
        result=self.stage('render',work,job)
        pdf=base64.b64decode(result['pdf'],validate=True)
        if not pdf.startswith(b'%PDF-') or len(pdf)>10*1024*1024: raise ValueError('Invalid output')
        if not self.active(job): return
        write_file(job,'output.pdf',pdf)
        write_json(job,'state.json',{**state,'status':'DONE','completedParts':len(texts),'quality':result['quality']})
        shutil.rmtree(work)

    def tick(self):
        jobs={p.name:p for p in self.spool.iterdir() if JOB.fullmatch(p.name) and not p.is_symlink() and p.is_dir()}
        for path in self.work.iterdir():
            if JOB.fullmatch(path.name) and (path.name not in jobs or not self.active(jobs[path.name])):
                if path.is_symlink(): path.unlink()
                else: shutil.rmtree(path)
        active_count=0
        for job in jobs.values():
            try:
                if not (job/'task.json').exists(): continue
                if (job/'state.json').exists() and read_json(job,'state.json',4096).get('status') in ('DONE','FAILED'): continue
                if active_count>=8: break
                active_count+=1
                self.process(job)
            except Exception as error:
                code=str(error)
                safe={'SCAN','OCR_MODELS','OCR_QUALITY','OVERFLOW','FONT','CHANGED_VALUES','LIMIT','TRANSLATION_FAILED'}
                try: write_json(job,'state.json',{'status':'FAILED','error':code if code in safe else 'LAYOUT_FAILED'})
                except (OSError,ValueError): pass
                work=self.work/job.name
                if work.exists() and not work.is_symlink(): shutil.rmtree(work)


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spool',type=Path,required=True)
    parser.add_argument('--work',type=Path,required=True)
    parser.add_argument('--assets',type=Path,required=True)
    parser.add_argument('--image',required=True)
    args=parser.parse_args()
    service=DocumentService(args.spool,args.work,args.assets,args.image)
    cleanup_parsers(args.work)
    def stop(signum,frame): raise SystemExit(0)
    signal.signal(signal.SIGTERM,stop)
    def heartbeat():
        while True:
            write_json(args.spool,'.service-live',{'version':1,'time':time.time()})
            time.sleep(5)
    threading.Thread(target=heartbeat,daemon=True).start()
    try:
        while True:
            service.tick()
            time.sleep(1)
    finally:
        cleanup_parsers(args.work)


if __name__=='__main__': main()
