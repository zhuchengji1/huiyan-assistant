"""Admin-owned real OCR samples, stored apart from student learning records."""
import asyncio,json,re,unicodedata,time
from uuid import UUID,uuid4
from fastapi import BackgroundTasks,Depends,File,Form,HTTPException,Request,UploadFile
from fastapi.responses import FileResponse
from PIL import Image
import io
from . import evaluation as ev,assessment,ai,home

def normalize(text):return re.sub(r'[^\w\u3400-\u9fff]','',unicodedata.normalize('NFKC',text).replace(' [待核对]',''))

def character_error(reference,prediction):
    a,b=normalize(reference),normalize(prediction)
    if not a:return None
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nxt=[i]
        for j,y in enumerate(b,1):nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(x!=y)))
        row=nxt
    return row[-1]/len(a)

def folder(identifier):
    try:key=str(UUID(identifier))
    except ValueError:raise HTTPException(404,'样本不存在')
    return ev.directory()/'samples'/key

def save(path,value):
    tmp=path/'record.pending.json';tmp.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8');tmp.replace(path/'record.json')

async def process(identifier):
    path=folder(identifier);record=json.loads((path/'record.json').read_text(encoding='utf-8'));record['status']='processing';save(path,record)
    try:
        result=await assessment.transcribe((path/'image').read_bytes(),ai.json_model,home.mixed_photo_text)
        record.update(status='ready',result=result,raw_cer=character_error(record['reference'],result['raw']),corrected_cer=character_error(record['reference'],result['corrected']))
        numbers=lambda s:re.findall(r'[-+]?\d+(?:\.\d+)?',s)
        record['raw_numbers_match']=numbers(record['reference'])==numbers(result['raw']);record['corrected_numbers_match']=numbers(record['reference'])==numbers(result['corrected'])
    except Exception as exc:record.update(status='error',error_code=getattr(exc,'code',type(exc).__name__),error='样本识别未完成，请核对图片质量和OCR环境')
    record['finished']=time.time();save(path,record)

def register(app,administrator,get_db):
    @app.get('/api/admin/eval/query-experiment')
    def query_experiment(request:Request,db=Depends(get_db)):
        administrator(request,db);file=ev.directory()/'query-transform-report.json'
        return json.loads(file.read_text(encoding='utf-8')) if file.exists() else {'status':'not_measured'}
    @app.get('/api/admin/eval/integrations')
    def integrations(request:Request,db=Depends(get_db)):
        administrator(request,db);file=ev.directory()/'real-integrations-latest.json'
        return json.loads(file.read_text(encoding='utf-8')) if file.exists() else {'status':'not_measured'}
    @app.get('/api/admin/eval/samples')
    def listing(request:Request,db=Depends(get_db)):
        administrator(request,db);base=ev.directory()/'samples'
        return [json.loads(f.read_text(encoding='utf-8')) for f in sorted(base.glob('*/record.json'),key=lambda x:x.stat().st_mtime,reverse=True)][:100]
    @app.post('/api/admin/eval/samples')
    async def upload(request:Request,background:BackgroundTasks,file:UploadFile=File(...),reference:str=Form(...),kind:str=Form('handwriting'),db=Depends(get_db)):
        administrator(request,db)
        if kind not in ('printed','handwriting','mixed') or not 1<=len(reference.strip())<=6000 or not normalize(reference):raise HTTPException(422,'请填写样本类型和参考文字')
        raw=await file.read(8*1024*1024+1)
        if len(raw)>8*1024*1024:raise HTTPException(413,'图片不能超过8MB')
        try:
            with Image.open(io.BytesIO(raw)) as image:
                if image.format not in ('PNG','JPEG','WEBP') or image.width*image.height>30_000_000:raise ValueError
                mime=Image.MIME[image.format];image.verify()
        except Exception:raise HTTPException(422,'请上传有效PNG、JPG或WebP图片')
        identifier=str(uuid4());path=folder(identifier);path.mkdir(parents=True)
        (path/'image').write_bytes(raw);record={'id':identifier,'kind':kind,'reference':reference.strip(),'mime':mime,'status':'queued','created':time.time(),'label_source':'admin_provided_reference'};save(path,record)
        background.add_task(process,identifier);return record
    @app.get('/api/admin/eval/samples/{identifier}/image')
    def image(identifier:str,request:Request,db=Depends(get_db)):
        administrator(request,db);path=folder(identifier)
        if not (path/'record.json').is_file():raise HTTPException(404,'样本不存在')
        row=json.loads((path/'record.json').read_text(encoding='utf-8'));return FileResponse(path/'image',media_type=row['mime'],headers={'Cache-Control':'private, no-store'})
