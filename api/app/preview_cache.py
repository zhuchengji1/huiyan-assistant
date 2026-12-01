"""Versioned on-disk previews. Authentication remains in the API endpoint."""
import hashlib
import threading
import time
from pathlib import Path
from uuid import uuid4
import fitz
from fastapi import HTTPException
from .config import settings

render_lock=threading.Lock()
last_sweep=0.0
LIMIT=256*1024*1024

def revision(doc):
    if not doc.preview_path:return ''
    try:
        stat=Path(doc.preview_path).stat()
    except OSError:return ''
    return hashlib.sha256(f'{doc.version}:{stat.st_mtime_ns}:{stat.st_size}'.encode()).hexdigest()[:20]

def render(doc,page,thumbnail,format):
    with fitz.open(doc.preview_path) as pdf:
        if not 1<=page<=len(pdf):raise HTTPException(422,'页码超出范围')
        pixels=pdf[page-1].get_pixmap(matrix=fitz.Matrix(.33 if thumbnail else 1.5,.33 if thumbnail else 1.5))
        return pixels.pil_tobytes(format='WEBP',quality=90,method=2) if format=='webp' else pixels.tobytes('png')

def image(doc,page,thumbnail,format):
    global last_sweep
    key=hashlib.sha256(f'{doc.preview_path}:{revision(doc)}:{page}:{thumbnail}:{format}:1'.encode()).hexdigest()
    directory=settings.storage_root/'preview-cache'
    try:directory.mkdir(parents=True,exist_ok=True)
    except OSError:
        with render_lock:return render(doc,page,thumbnail,format)
    target=directory/(key+'.'+format)
    try:return target.read_bytes()
    except OSError:pass
    with render_lock:
        try:return target.read_bytes()
        except OSError:pass
        data=render(doc,page,thumbnail,format)
        temporary=target.with_suffix('.'+uuid4().hex+'.tmp')
        try:temporary.write_bytes(data);temporary.replace(target)
        except OSError:return data
        finally:
            try:temporary.unlink(missing_ok=True)
            except OSError:pass
        if time.monotonic()-last_sweep>300:
            last_sweep=time.monotonic()
            try:
                files=sorted([p for p in directory.iterdir() if p.suffix in ('.webp','.png')],key=lambda p:p.stat().st_mtime)
                sizes=[p.stat().st_size for p in files];total=sum(sizes)
                for path,size in zip(files,sizes):
                    if total<=LIMIT:break
                    if path!=target:path.unlink(missing_ok=True);total-=size
            except OSError:pass
        return data
