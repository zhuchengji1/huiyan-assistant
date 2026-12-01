"""Small, owner-scoped prompt inputs, separate from the course knowledge base."""
import base64
import io
import time
import zipfile
from pathlib import Path
import fitz
from fastapi import Depends, File, HTTPException, UploadFile
from sqlalchemy import String, Text, Integer
from sqlalchemy.orm import Mapped, mapped_column
from PIL import Image, ImageOps
from .database import Base, get_db
from .models import uuid
from .config import settings

class PromptFile(Base):
    __tablename__='prompt_files'
    id:Mapped[str]=mapped_column(String(36),primary_key=True,default=uuid)
    user_id:Mapped[str]=mapped_column(String(36),index=True)
    name:Mapped[str]=mapped_column(String(160))
    text:Mapped[str]=mapped_column(Text,default='')
    image:Mapped[str]=mapped_column(Text,default='')
    created:Mapped[int]=mapped_column(Integer)

def extract(raw,name):
    suffix=Path(name).suffix.lower()
    text='';image=''
    if suffix in {'.txt','.md','.csv','.json'}:
        for encoding in ('utf-8-sig','gb18030'):
            try: text=raw.decode(encoding);break
            except UnicodeDecodeError: continue
        if not text: raise ValueError('文字编码无法识别，请另存为 UTF-8')
        if '\x00' in text: raise ValueError('请上传文本文件')
    elif suffix=='.pdf':
        with fitz.open(stream=raw,filetype='pdf') as pdf:
            if pdf.needs_pass: raise ValueError('请先解除 PDF 密码')
            if len(pdf)>10: raise ValueError('小文件附件支持最多 10 页 PDF；完整教材请导入资料库')
            text='\n'.join('第 '+str(i+1)+' 页\n'+page.get_text() for i,page in enumerate(pdf))
            if sum(len(page.get_text().strip()) for page in pdf)<10: raise ValueError('扫描 PDF 未取得文字，请上传对应页面图片')
    elif suffix=='.docx':
        from docx import Document
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if len(archive.infolist())>2000 or sum(item.file_size for item in archive.infolist())>20*1024*1024:
                raise ValueError('文件解压后过大')
        doc=Document(io.BytesIO(raw))
        text='\n'.join([*(p.text for p in doc.paragraphs),*(' | '.join(c.text for c in row.cells) for t in doc.tables for row in t.rows)])
    elif suffix in {'.png','.jpg','.jpeg','.webp'}:
        with Image.open(io.BytesIO(raw)) as source:
            if source.width*source.height>25000000: raise ValueError('图片尺寸过大，请压缩后上传')
            photo=ImageOps.exif_transpose(source).convert('RGB')
            photo.thumbnail((1800,1800))
            if settings.model.get('vision_model') and settings.model.get('api_key'):
                output=io.BytesIO();photo.save(output,format='JPEG',quality=85)
                image='data:image/jpeg;base64,'+base64.b64encode(output.getvalue()).decode()
                text='用户上传的图片，请结合实际画面理解。'
            else:
                import pytesseract
                from .tasks import ocr_languages
                try: text=pytesseract.image_to_string(photo,lang=ocr_languages(),timeout=20).strip()
                except Exception as exc: raise ValueError('图片文字识别暂不可用，请粘贴文字或配置读图模型') from exc
                if not text: raise ValueError('未识别到图片文字，图形解读需要支持读图的模型')
    else: raise ValueError('支持图片、TXT、MD、CSV、JSON、PDF 和 DOCX')
    if not text.strip(): raise ValueError('文件没有可读取的文字')
    if len(text)>16000: raise ValueError('文件文字超过 16000 字，请截取需要提问的部分')
    return text,image

def resolve(db,uid,ids):
    if not isinstance(ids,list) or len(ids)>3 or any(not isinstance(i,str) for i in ids):
        raise HTTPException(422,'每次最多添加 3 个附件')
    files=[];images=[]
    for identifier in dict.fromkeys(ids):
        row=db.get(PromptFile,identifier)
        if not row or row.user_id!=uid: raise HTTPException(404,'附件不存在')
        files.append({'id':row.id,'name':row.name,'text':row.text})
        if row.image: images.append(row.image)
    if sum(len(row['text']) for row in files)>24000: raise HTTPException(422,'附件合计文字超过 24000 字，请减少附件')
    return files,images

def install(app,current_user):
    @app.post('/api/prompt-files')
    async def upload(file:UploadFile=File(...),user=Depends(current_user),db=Depends(get_db)):
        import asyncio
        raw=await file.read(2*1024*1024+1)
        if len(raw)>2*1024*1024: raise HTTPException(413,'每个附件最多 2 MB')
        name=Path((file.filename or '附件').replace('\\','/')).name[:160]
        try: text,image=await asyncio.to_thread(extract,raw,name)
        except Exception as exc: raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else '无法读取该文件，请检查格式或换一份文件') from exc
        row=PromptFile(user_id=user.id,name=name,text=text,image=image,created=int(time.time()))
        db.add(row);db.commit()
        return {'id':row.id,'name':row.name,'characters':len(text),'image':bool(image)}
