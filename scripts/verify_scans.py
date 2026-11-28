# SPDX-License-Identifier: AGPL-3.0-only
"""Synthetic OCR/layout checks with human catalogs, not an AI-quality benchmark."""
import json
from pathlib import Path
import sys
import numpy as np
import pymupdf as fitz
from PIL import Image,ImageOps
from translate_pdf import translate
from providers import CatalogTranslator
from scripts.verify_languages import CASES,norm
from ocr_layout import ruled_cells


def verify(root):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    original=Path('/fixtures/en.pdf')
    with fitz.open(original) as source:
        pix=source[0].get_pixmap(matrix=fitz.Matrix(200/72,200/72),alpha=False)
        image=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
        image.save(root/'screenshot.png')
        ImageOps.invert(image).save(root/'dark.png')
        image.rotate(3,expand=True,fillcolor='white').save(root/'photo.jpg',quality=87)
        with fitz.open() as scan:
            page=scan.new_page(width=source[0].rect.width,height=source[0].rect.height)
            page.insert_image(page.rect,filename=str(root/'screenshot.png'))
            scan.save(root/'scan.pdf')
            scan.insert_pdf(source);scan.save(root/'mixed.pdf')
    keys=['SUPPLY PROPOSAL','Delivery within 15 days. Warranty: 12 months.','Item','Quantity','Total','Desktop lamp','Replacement cable']
    cases=[('screenshot.png',lang) for lang in CASES]+[(name,'ky') for name in ('scan.pdf','mixed.pdf','photo.jpg','dark.png')]
    results=[]
    for name,lang in cases:
        try:
            catalog=dict(zip(keys,CASES[lang]))
            # A known OCR ambiguity in the tilted synthetic photo. This reviewed
            # catalog entry tests layout only; it is NOT an automatic OCR correction.
            catalog['ltem']=CASES[lang][2]
            catalog_path=root/(lang+'.json');catalog_path.write_text(json.dumps(catalog,ensure_ascii=False))
            dest=root/(name+'-'+lang)
            quality=translate(root/name,dest,'en',lang,Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),Path('/assets'),CatalogTranslator(catalog_path))
            count=2 if name=='mixed.pdf' else 1
            assert quality['pages']==count and quality['tableCells']==12*count,quality
            assert quality['ocrUsed'] and quality['reviewRequired']
            assert quality['minimumTextSize']>=8
            with fitz.open(dest/'translated.pdf') as doc:
                for page in doc:
                    text=norm(page.get_text())
                    for number in ('120','40','160','2,400.00','160.00','2,560.00'):
                        assert number in text,number
                    for value in CASES[lang][2:]:
                        assert norm(value) in text or (lang=='ar' and norm(value[::-1]) in text),(lang,value)
                    assert '\ufffd' not in text
                if lang=='ky':doc[0].get_pixmap(matrix=fitz.Matrix(1.4,1.4)).save(root/(name+'-preview.png'))
                if name=='screenshot.png':
                    # The raster underlay must retain the exact ruled grid and
                    # unchanged pixels outside the text-containing top half.
                    info=doc[0].get_images(full=True)[0]
                    pix=fitz.Pixmap(doc,info[0]);underlay=np.frombuffer(pix.samples,dtype=np.uint8).reshape(pix.height,pix.width,pix.n)[:,:,:3]
                    _,grid=ruled_cells(image)
                    assert np.array_equal(underlay[grid>0],np.asarray(image)[grid>0])
                    assert np.array_equal(underlay[-500:],np.asarray(image)[-500:])
            results.append({'input':name,'target':lang,'passed':True,'quality':quality})
        except Exception as error:
            results.append({'input':name,'target':lang,'passed':False,'error':str(error)})
        print(json.dumps(results[-1],ensure_ascii=False),flush=True)
        (root/'report.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    if not all(r['passed'] for r in results):raise SystemExit(1)

if __name__=='__main__':verify(sys.argv[1])
