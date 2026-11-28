# SPDX-License-Identifier: AGPL-3.0-only
"""Offline coordinate OCR and raster-page reconstruction. No network or AI keys."""
import csv
import hashlib
import io
import math
import os
from pathlib import Path
import subprocess
import warnings

OCR_LANGUAGES = dict(zip(
    ('ru','ky','kk','uz','uz_cyrl','tg','az','hy','be','ka','uk','en','zh','ko','tr','de','ar','ja','fr','es','it','pt'),
    ('rus','kir','kaz','uzb','uzb_cyrl','tgk','aze','hye','bel','kat','ukr','eng','chi_sim','kor','tur','deu','ara','jpn','fra','spa','ita','por')))
MAX_PIXELS = 40_000_000
MAX_SIDE = 3000
MAX_SCAN_PAGES = 10


def image_input(path):
    with open(path, 'rb') as stream:
        head = stream.read(16)
    return head.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff')) or (head[:4] == b'RIFF' and head[8:12] == b'WEBP')


def load_image(path):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        with Image.open(path) as source:
            if source.format not in ('PNG', 'JPEG', 'WEBP') or getattr(source, 'n_frames', 1) != 1:
                raise ValueError('Unsupported image format')
            if source.width * source.height > MAX_PIXELS or min(source.size) < 160:
                raise ValueError('Image dimensions limit')
            image = ImageOps.exif_transpose(source).convert('RGBA')
            background = Image.new('RGBA', image.size, 'white')
            background.alpha_composite(image)
            image = background.convert('RGB')
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            return image


def deskew(image):
    """Straighten small camera tilts using ruled lines; preserve the whole frame."""
    import cv2
    import numpy as np
    from PIL import Image
    pixels = np.asarray(image)
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    edges = cv2.Canny(gray, 60, 180)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 1800, 100,
                            minLineLength=max(100, image.width // 6), maxLineGap=15)
    angles = []
    if lines is not None:
        for x1,y1,x2,y2 in lines.reshape(-1,4):
            angle = math.degrees(math.atan2(int(y2)-int(y1), int(x2)-int(x1)))
            if abs(angle) < 10: angles.append(angle)
    if len(angles) >= 3:
        angle = float(np.median(angles))
        if .35 < abs(angle) < 8:
            # Positive image-space slopes need a positive Pillow rotation.
            image = image.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor='white')
    return image


def pages(path):
    """Yield bounded RGB pages. Original metadata is never copied to the result."""
    import pymupdf as fitz
    from PIL import Image
    if image_input(path):
        image = deskew(load_image(path))
        yield image, image.width * 72 / 200, image.height * 72 / 200
        return
    with fitz.open(path) as doc:
        if len(doc) > MAX_SCAN_PAGES:
            raise ValueError('Scan page limit: 10 pages')
        for page in doc:
            scale = min(200 / 72, MAX_SIDE / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
            image = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
            # PDF pages keep their dimensions; raw camera images may be deskewed.
            yield image, page.rect.width, page.rect.height


def raster_required(path):
    import pymupdf as fitz
    if image_input(path): return True
    with fitz.open(path) as doc:
        for page in doc:
            if page.get_images() and (len(page.get_text().strip()) < 15 or any(
                (fitz.Rect(item['bbox']) & page.rect).get_area() > page.rect.get_area() * .6
                for item in page.get_image_info())):
                return True
    return False


def ruled_cells(image):
    import cv2
    import numpy as np
    gray = cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2GRAY)
    polarity = cv2.THRESH_BINARY if float(np.median(gray)) < 120 else cv2.THRESH_BINARY_INV
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, polarity, 31, 13)
    h = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(35, image.width//30),1)))
    v = cv2.morphologyEx(binary, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1,max(30,image.height//40))))
    grid = cv2.dilate(cv2.bitwise_or(h,v), np.ones((3,3),np.uint8))
    contours, hierarchy = cv2.findContours(grid, cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    if hierarchy is not None:
        for contour, tree in zip(contours,hierarchy[0]):
            if tree[3] < 0: continue
            x,y,w,h = cv2.boundingRect(contour)
            if w > 30 and h > 18 and cv2.contourArea(contour) > .8*w*h and w*h < image.width*image.height*.8:
                found.append([x+2,y+2,x+w-2,y+h-2])
    if len(found)>1000: raise ValueError('Table cell limit')
    return sorted(found,key=lambda r:(r[1],r[0])),grid


def words(image, source, scratch, grid):
    import cv2
    import numpy as np
    from PIL import Image
    model = OCR_LANGUAGES[source]
    directory = Path.home()/'.cache/babeldoc/ocr'
    if not (directory/(model+'.traineddata')).is_file() or not (directory/'eng.traineddata').is_file():
        raise ValueError('OCR models unavailable')
    # Remove long rules only from the OCR input. The result retains the originals.
    pixels = np.asarray(image).copy()
    if float(np.median(pixels)) < 120: pixels = 255 - pixels
    pixels[grid>0] = 255
    input_path = scratch/'ocr.png'
    Image.fromarray(pixels).save(input_path)
    output = scratch/'recognized'
    subprocess.run(['tesseract',str(input_path),str(output),'--tessdata-dir',str(directory),
                    '-l',model+('+eng' if model!='eng' else ''),'--psm','11',
                    '-c','tessedit_create_tsv=1'],
                   stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                   env={'PATH':os.environ.get('PATH','/usr/bin:/bin'),'OMP_THREAD_LIMIT':'2'},
                   check=True,timeout=60)
    tsv=output.with_suffix('.tsv')
    if tsv.stat().st_size>4*1024*1024: raise ValueError('OCR output limit')
    result=[]
    with tsv.open(encoding='utf-8') as stream:
        for row in csv.DictReader(stream,delimiter='\t',quoting=csv.QUOTE_NONE):
            text=(row.get('text') or '').strip()
            if row['level']!='5' or not text or not any(c.isalnum() for c in text):continue
            x,y,w,h=(int(row[k]) for k in ('left','top','width','height'))
            confidence=float(row['conf'])
            if confidence<0:continue
            if not (0<=x<x+w<=image.width and 0<=y<y+h<=image.height):raise ValueError('Invalid OCR coordinates')
            result.append({'text':text,'rect':[x,y,x+w,y+h], 'confidence':confidence,
                           'block':(row['block_num'],row['par_num'])})
    if len(result)>6000:raise ValueError('OCR word limit')
    if not result or sum(w['confidence'] for w in result)/len(result)<40:
        raise ValueError('OCR quality too low')
    return result


def regions(image, source, scratch):
    import numpy as np
    table,grid=ruled_cells(image)
    recognized=words(image,source,scratch,grid)
    groups={}
    for word in recognized:
        r=word['rect'];cx=(r[0]+r[2])/2;cy=(r[1]+r[3])/2
        cell=next((i for i,t in enumerate(table) if t[0]<=cx<=t[2] and t[1]<=cy<=t[3]),None)
        key=('table',cell) if cell is not None else ('text',*word['block'])
        groups.setdefault(key,[]).append(word)
    result=[]
    for key,items in groups.items():
        bbox=[min(w['rect'][0] for w in items),min(w['rect'][1] for w in items),max(w['rect'][2] for w in items),max(w['rect'][3] for w in items)]
        # TSV order retains script reading order; do not sort Arabic glyphs by x.
        text=' '.join(w['text'] for w in items)
        rect=table[key[1]] if key[0]=='table' else bbox[:]
        result.append({'rect':rect,'bbox':bbox,'text':text,'table':key[0]=='table',
                       'words':[w['rect'] for w in items],
                       'fontPixels':float(np.median([w['rect'][3]-w['rect'][1] for w in items]))*1.25,
                       'confidence':round(sum(w['confidence'] for w in items)/len(items),1)})
    table_sizes=[r["fontPixels"] for r in result if r["table"]]
    for region in result:
        if region["table"]:
            region["fontPixels"]=float(np.median(table_sizes))
            continue
        r=region['rect'];others=[b['rect'] for b in result if b is not region]+table
        right=[o[0] for o in others if o[0]>=r[2] and o[1]<r[3] and o[3]>r[1]]
        r[2]=min(max(r[2]+20,r[0]+(r[2]-r[0])*1.7),min(right,default=image.width-15)-5)
        below=[o[1] for o in others if o[1]>=r[3] and o[0]<r[2] and o[2]>r[0]]
        r[3]=min(r[3]+max(20,region['fontPixels']*1.8),min(below,default=image.height-15)-5)
    if len(result)>200:raise ValueError('OCR region limit')
    return result


def prepare_scan(path,source,target,work,destination):
    from layout_worker import make_translator,private_json,MAX_PARTS
    work.mkdir(parents=True,exist_ok=True)
    collected={};collect=make_translator(source,target,collected);planned=[]
    for index,(image,width,height) in enumerate(pages(path)):
        directory=work/str(index);directory.mkdir()
        blocks=regions(image,source,directory)
        for block in blocks:collect.translate(block['text'])
        if sum(len(p['regions']) for p in planned)+len(blocks)>500:raise ValueError('OCR region limit')
        planned.append({'width':width,'height':height,'pixels':list(image.size),
                        'sha256':hashlib.sha256(image.tobytes()).hexdigest(),'regions':blocks})
    if not collected or len(collected)>MAX_PARTS:raise ValueError('No translatable text or block limit')
    plan={'version':'pdf-layout-v1','mode':'ocr-layout-v1','sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
          'source':source,'target':target,'pages':len(planned),'cells':[],'rasterPages':planned,
          'segments':[{'id':key,'text':collected[key]} for key in sorted(collected)]}
    private_json(destination,plan)
    return plan


def render_scan(path,plan,translations,destination,font_path):
    import cv2
    import numpy as np
    import pymupdf as fitz
    from PIL import Image
    from layout_worker import cell_font,text_box,needs_translation,segment_id,check_translation,private_json
    font_path=cell_font(font_path,plan['target']);font=fitz.Font(fontfile=str(font_path))
    if not isinstance(plan.get('rasterPages'),list) or not 1<=len(plan['rasterPages'])<=MAX_SCAN_PAGES or sum(len(p['regions']) for p in plan['rasterPages'])>500:raise ValueError('OCR plan limit')
    minimum=None;table_count=0;low=[]
    with fitz.open() as output:
        for index,(image,width,height) in enumerate(pages(path)):
            meta=plan['rasterPages'][index]
            if meta['sha256']!=hashlib.sha256(image.tobytes()).hexdigest() or meta['pixels']!=list(image.size) or meta['width']!=width or meta['height']!=height:
                raise ValueError('Scan changed after planning')
            blocks=meta['regions'];mask=np.zeros((image.height,image.width),np.uint8)
            _,grid=ruled_cells(image)
            sx,sy=width/image.width,height/image.height
            staged=[]
            for block in blocks:
                text=block['text'];translated=translations.get(segment_id(text)) if needs_translation(text) else text
                if needs_translation(text):check_translation(text,translated)
                if any(not font.has_glyph(ord(c)) for c in translated if not c.isspace()):raise ValueError('Font glyph unavailable')
                r=block['rect']
                if len(r)!=4 or not all(isinstance(v,(float,int)) and math.isfinite(v) for v in r) or not (0<=r[0]<r[2]<=image.width and 0<=r[1]<r[3]<=image.height):raise ValueError('Invalid OCR region')
                rect=fitz.Rect(r[0]*sx,r[1]*sy,r[2]*sx,r[3]*sy)
                if block['table']:rect=rect+(3,3,-3,-3);table_count+=1
                largest=max(8,min(28,block['fontPixels']*sy));chosen=None
                for quarter in range(round(largest*4),31,-1):
                    with fitz.open() as probe:
                        page=probe.new_page(width=width,height=height)
                        if text_box(page,rect,translated,quarter/4,font_path,plan['target'])>=0:
                            chosen=quarter/4;break
                if chosen is None:raise ValueError('OCR translation does not fit readably')
                minimum=min(minimum or chosen,chosen)
                if block['confidence']<90:low.append(index+1)
                for x0,y0,x1,y1 in block['words']:
                    if not (0<=x0<x1<=image.width and 0<=y0<y1<=image.height):raise ValueError('Invalid OCR word')
                    mask[max(0,y0-2):min(image.height,y1+3),max(0,x0-2):min(image.width,x1+3)]=255
                crop=np.asarray(image)[int(r[1]):int(r[3]),int(r[0]):int(r[2])]
                color=(1,1,1) if float(np.median(crop)) < 128 else (0,0,0)
                staged.append((rect,translated,chosen,color))
            mask[grid>0]=0
            cleaned=cv2.inpaint(np.asarray(image),mask,3,cv2.INPAINT_TELEA)
            stream=io.BytesIO();Image.fromarray(cleaned).save(stream,format='PNG')
            page=output.new_page(width=width,height=height)
            page.insert_image(page.rect,stream=stream.getvalue())
            for rect,text,size,color in staged:
                if text_box(page,rect,text,size,font_path,plan['target'],color)<0:raise ValueError('OCR text overflow')
        if len(output)!=plan['pages']:raise ValueError('Scan page count changed')
        output.subset_fonts();output.save(destination,deflate=True,garbage=4)
    quality={'version':'pdf-layout-v1','pages':plan['pages'],'tableCells':table_count,
             'minimumTextSize':round(minimum,2) if minimum else None,'smallTextPages':[],
             'reviewRequired':True,'ocrUsed':True,'ocrLowConfidencePages':sorted(set(low))}
    private_json(destination.with_suffix('.quality.json'),quality)
    return quality
