# SPDX-License-Identifier: AGPL-3.0-only
"""Trusted host launcher. No daemon socket or other documents enter the parser."""
import json
import hashlib
import os
from pathlib import Path
import selectors
import subprocess
import time
import uuid


def scope_label(work):
    return 'org.aalam.pdf.scope='+hashlib.sha256(str(Path(work).resolve()).encode()).hexdigest()


def cleanup_parsers(work):
    result=subprocess.run(['docker','ps','-aq','--filter','label='+scope_label(work)],
                          capture_output=True,text=True,check=True,timeout=20)
    ids=result.stdout.split()
    if any(not value or any(c not in '0123456789abcdef' for c in value) for value in ids):
        raise ValueError('Invalid container identity')
    if ids:
        subprocess.run(['docker','rm','-f',*ids],stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,check=True,timeout=30)


def parse_in_container(operation, directory, assets, image, cancelled=lambda:False):
    if operation not in ('plan','render'):
        raise ValueError('Unsupported operation')
    # All paths are trusted host-created working directories, never taken from a job.
    directory,assets=Path(directory).resolve(strict=True),Path(assets).resolve(strict=True)
    if any(',' in str(p) for p in (directory,assets)):
        raise ValueError('Unsupported mount path')
    name='pdf-layout-'+uuid.uuid4().hex
    command=['docker','run','--rm','--name',name,'--network','none','--read-only',
             '--pull','never','--label',scope_label(directory.parent),
             '--user','1000:1000','--cap-drop','ALL','--security-opt','no-new-privileges:true',
             '--memory','2g','--memory-swap','2g','--cpus','2','--pids-limit','96',
             '--log-driver','none','--tmpfs','/tmp:rw,size=768m,mode=1777',
             '--mount',f'type=bind,src={directory},dst=/input,readonly',
             '--mount',f'type=bind,src={assets},dst=/assets,readonly',
             '--entrypoint','python',image,'-B','/translator/sandbox_entry.py',operation]
    process=subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    output=bytearray()
    deadline=time.monotonic()+310
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout,selectors.EVENT_READ)
            while True:
                if cancelled() or time.monotonic()>deadline:
                    raise ValueError('Cancelled or timed out')
                ready=selector.select(.25)
                if not ready:
                    continue
                chunk=os.read(process.stdout.fileno(),65536)
                if not chunk: break
                output.extend(chunk)
                if len(output)>16*1024*1024:
                    raise ValueError('Parser response exceeded limit')
        if process.wait(timeout=5)!=0:
            raise ValueError('Parser container stopped')
        result=json.loads(output)
        if not isinstance(result,dict): raise ValueError('Invalid parser response')
        return result
    finally:
        subprocess.run(['docker','rm','-f',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        process.stdout.close()
