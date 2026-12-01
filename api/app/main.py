import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from uuid import uuid4

import fitz
from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .config import settings
from .database import Base, engine, SessionLocal, get_db
from .models import User, Document, DocumentChunk, LearningProfile, ReadingProgress
from .platform_models import SessionToken, Conversation, Message, RequestRecord, Task, Activity, SavedItem, Feedback, Exercise, Submission, TutoringTurn, QuestionTutoringTurn, ReviewFavorite, PracticePin
from .ai import retrieve, prompt_messages, stream_model, json_model, model_status, ModelUnavailable, ModelOutputLimit, ModelFormatError, validate_citations, model_task, model_operation
from .retrieval import retrieve_with_trace
from . import videos
from . import articles
from . import home, reading, ink, reader_annotations, news_diagnostics, course803, assessment, practice_scope, question_tutoring, scoring_scope, news_assistant, assistant_hub, assistant_subjects, prompt_files, preview_cache, learning_task, teaching, query_pipeline, learning_events

app = FastAPI(title='慧研助手·独立工作台', version='0.2.0')
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=4)
TZ = ZoneInfo('Asia/Shanghai')
VERSION = hashlib.sha256(''.join(p.read_text(encoding='utf-8') for p in Path(__file__).parent.glob('*.py')).encode()).hexdigest()[:12]
busy = set()
STUDENTS=settings.student_ids
login_failures={}

def student_number(user):
    return user.email.removeprefix('student-').removesuffix('@huiyan.invalid') if user.email.startswith('student-') else None

def seed_textbooks(db,uid):
    """Copy shared教材 mappings only; never inherit another account's activity."""
    if course803.active() or not settings.legacy_bridge_enabled:
        return
    sources=list(db.scalars(select(Task).where(Task.category=='document',Task.detail['source'].as_string().in_(['zhishu_textbooks','course_pptx'])).order_by(Task.created)))
    seen=set()
    for task in sources:
        sha=(task.detail or {}).get('sha256')
        if not sha or sha in seen:continue
        seen.add(sha)
        existing=db.scalar(select(Task).where(Task.user_id==uid,Task.category=='document',Task.detail['sha256'].as_string()==sha))
        if existing:continue
        source=db.get(Document,task.document_id)
        if not source:continue
        doc=Document(user_id=uid,title=source.title,original_name=source.original_name,media_type=source.media_type,storage_path=source.storage_path,preview_path=source.preview_path,status=source.status,version=source.version)
        db.add(doc);db.flush()
        db.add(Task(user_id=uid,document_id=doc.id,category='document',status=task.status,detail={**task.detail,'shared_material':True},created=stamp()))
        for chunk in db.scalars(select(DocumentChunk).where(DocumentChunk.document_id==source.id)):
            db.add(DocumentChunk(document_id=doc.id,page=chunk.page,section=chunk.section,text=chunk.text,keywords=chunk.keywords))

def stamp(): return int(time.time())
def digest(value): return hashlib.sha256(value.encode()).hexdigest()
def dump(row, exclude=()): return {c.name: getattr(row,c.name) for c in row.__table__.columns if c.name not in exclude}
def bounded(value, low, high):
    try: result = int(value)
    except (TypeError, ValueError): raise HTTPException(422, '请输入有效整数')
    if not low <= result <= high: raise HTTPException(422, f'数值应在 {low}–{high} 之间')
    return result

@app.on_event('startup')
def startup():
    Base.metadata.create_all(engine)
    if settings.database_url.startswith('sqlite'):
        with engine.begin() as c: c.exec_driver_sql('PRAGMA journal_mode=WAL')
    password = settings.storage_root/'admin-password.txt'
    if not password.exists(): password.write_text(secrets.token_urlsafe(24),encoding='utf-8')
    with SessionLocal() as db:
        for msg in db.scalars(select(Message).where(Message.status=='streaming')): msg.status='interrupted'
        for req in db.scalars(select(RequestRecord).where(RequestRecord.status=='streaming')): req.status='interrupted'
        for task in db.scalars(select(Task).where(Task.status=='processing')): task.status='interrupted'
        for record in db.scalars(select(home.OfflineRecord).where(home.OfflineRecord.status=='queued')):
            record.status='failed'; record.error='服务重启中断识别，原图已保存，可手动补充文字。'
        db.commit()

@app.on_event('startup')
async def resume_uploaded_documents():
    def resume():
        with SessionLocal() as db:
            pending=list(db.scalars(select(Task.document_id).where(Task.category=='document',
                Task.status.in_(('queued','interrupted')),Task.detail['auto_ingest'].as_boolean()==True)))
        for did in pending:
            process_document(did)
    app.state.document_ingest_recovery=asyncio.create_task(asyncio.to_thread(resume))


def session_user(request, db, role='user'):
    token = request.cookies.get('huiyan_admin' if role=='admin' else 'huiyan_session','')
    row = db.get(SessionToken,digest(token)) if token else None
    if not row or row.expires < stamp() or row.role != role: raise HTTPException(401,'请先登录管理后台' if role=='admin' else '请先使用学号登录')
    return row.user_id

def current_user(request: Request, db: Session=Depends(get_db)):
    uid = session_user(request,db)
    user = db.get(User,uid)
    if not user or student_number(user) not in STUDENTS: raise HTTPException(401,'请使用学号登录')
    return user

videos.install(app, current_user)
articles.install(app, current_user)
home.install(app, current_user)
course803.install(app, current_user)
assistant_hub.install(app, current_user)
prompt_files.install(app,current_user)
learning_events.install(app,current_user)

@app.on_event('startup')
async def start_video_scheduler():
    app.state.video_scheduler = asyncio.create_task(videos.scheduler())
    app.state.article_scheduler = asyncio.create_task(articles.scheduler())
    learning_events.recover_pending()
    with SessionLocal() as db:
        from .video_models import VideoEntry
        for entry in db.scalars(select(VideoEntry).where(VideoEntry.status=='processing')):
            entry.status='failed'; entry.stage='服务重启，处理已中断，可重试'
        db.commit()

@app.on_event('shutdown')
async def stop_video_scheduler():
    app.state.video_scheduler.cancel()
    app.state.article_scheduler.cancel()

def owner_doc(db, uid, did):
    doc = db.get(Document,did)
    if not doc or doc.user_id != uid: raise HTTPException(404,'资料不存在或无权访问')
    return doc

def owner_conv(db,uid,cid):
    row=db.get(Conversation,cid)
    if not row or row.user_id!=uid: raise HTTPException(404,'会话不存在')
    return row

@app.middleware('http')
async def headers(request, next):
    if request.method in {'POST','PUT','DELETE'} and request.headers.get('origin'):
        from urllib.parse import urlsplit
        origin=urlsplit(request.headers['origin'])
        if request.headers['origin'] not in settings.origins and (origin.hostname not in {'127.0.0.1','localhost'} or origin.port not in {8790,8791,int(os.environ.get('HUIYAN_WEB_PORT','8790'))}):
            return Response('请求来源不匹配',403)
    res=await next(request)
    if 'Cache-Control' not in res.headers:
        res.headers['Cache-Control']='no-store'
    res.headers['X-Content-Type-Options']='nosniff'
    return res

@app.get('/api/health')
def health(): return {'name':'慧研助手','status':'ready','version':VERSION,'model':model_status(),'deployment':'仅本机开发，独立数据'}

@app.post('/api/session/local')
def local_session(request: Request, response: Response, db: Session=Depends(get_db)):
    user=current_user(request,db)
    return {'user_id':user.id,'student_id':student_number(user),'identity_mode':'student'}

@app.get('/api/auth/me')
def auth_me(request:Request,db:Session=Depends(get_db)):
    try:user=current_user(request,db)
    except HTTPException:return {'authenticated':False,'student_id':None}
    return {'authenticated':True,'student_id':student_number(user),'user_id':user.id}

@app.post('/api/auth/login')
def student_login(payload:dict,request:Request,response:Response,db:Session=Depends(get_db)):
    address=request.client.host;now=stamp();attempts=[t for t in login_failures.get(address,[]) if now-t<60]
    if len(attempts)>=20:raise HTTPException(429,'尝试过于频繁，请一分钟后重试')
    number=payload.get('student_id')
    if not isinstance(number,str) or number.strip() not in STUDENTS:
        login_failures[address]=attempts+[now];raise HTTPException(403,'学号不在允许名单中，请核对后重试')
    if settings.database_url.startswith('sqlite'):db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    number=number.strip();email='student-'+number+'@huiyan.invalid'
    user=db.scalar(select(User).where(User.email==email))
    if not user:user=User(email=email);db.add(user);db.flush()
    old=request.cookies.get('huiyan_session','')
    if old:
        previous=db.get(SessionToken,digest(old))
        if previous and previous.role=='user':db.delete(previous)
    seed_textbooks(db,user.id)
    token=secrets.token_urlsafe(32)
    db.add(SessionToken(token_hash=digest(token),user_id=user.id,role='user',expires=stamp()+86400*7));db.commit()
    response.set_cookie('huiyan_session',token,httponly=True,samesite='strict',max_age=86400*7,secure=request.headers.get('x-forwarded-proto')=='https')
    login_failures.pop(address,None)
    return {'authenticated':True,'student_id':number,'user_id':user.id}

@app.post('/api/auth/logout')
def student_logout(request:Request,response:Response,db:Session=Depends(get_db)):
    token=request.cookies.get('huiyan_session','')
    row=db.get(SessionToken,digest(token)) if token else None
    if row and row.role=='user':db.delete(row);db.commit()
    response.delete_cookie('huiyan_session');return {'logged_out':True}

@app.get('/api/profile')
def profile(user=Depends(current_user),db:Session=Depends(get_db)):
    row=db.scalar(select(LearningProfile).where(LearningProfile.user_id==user.id))
    return dump(row) if row else None

@app.put('/api/profile')
def save_profile(payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    date=str(payload.get('exam_date',''))
    if date:
        try: datetime.strptime(date,'%Y-%m-%d')
        except ValueError: raise HTTPException(422,'考试日期无效，请自行确认日期')
    school=str(payload.get('target_school','')).strip()[:160];major=str(payload.get('major','')).strip()[:120]
    if not school or not major: raise HTTPException(422,'请填写目标院校和专业')
    minutes=bounded(payload.get('daily_minutes',120),15,1440)
    score=bounded(payload.get('target_course_score',0),0,300)
    row=db.scalar(select(LearningProfile).where(LearningProfile.user_id==user.id))
    if not row: row=LearningProfile(user_id=user.id);db.add(row)
    row.exam_date=date;row.target_school=school;row.major=major;row.daily_minutes=minutes;row.target_course_score=score;db.commit()
    return dump(row)

def day_bounds(now=None):
    local=(now or datetime.now(TZ)).astimezone(TZ);start=local.replace(hour=0,minute=0,second=0,microsecond=0)
    return int(start.timestamp()),int((start+timedelta(days=1)).timestamp())

def union_seconds(intervals):
    total=0;left=right=None
    for a,b in sorted(intervals):
        if left is None: left,right=a,b
        elif a<=right: right=max(right,b)
        else: total+=right-left;left,right=a,b
    return total+(right-left if left is not None else 0)

@app.post('/api/activities')
def activity(payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    event=str(payload.get('event_id',''))[:64];kind=payload.get('kind')
    if not event or kind not in {'reading','chat','practice'}: raise HTTPException(422,'活动类型无效')
    start=bounded(payload.get('start'),stamp()-86400,stamp()+10);end=bounded(payload.get('end'),start,start+60)
    did=payload.get('document_id');page=payload.get('page')
    if did: owner_doc(db,user.id,did)
    existing=db.get(Activity,event)
    if existing:
        if existing.user_id!=user.id: raise HTTPException(409,'活动标识冲突')
        return {'saved':True,'duplicate':True}
    db.add(Activity(id=event,user_id=user.id,kind=kind,document_id=did,page=page,start=start,end=end));db.commit()
    return {'saved':True}

@app.get('/api/dashboard')
def dashboard(user=Depends(current_user),db:Session=Depends(get_db)):
    start,end=day_bounds();events=list(db.scalars(select(Activity).where(Activity.user_id==user.id,Activity.end>start,Activity.start<end)))
    secs=union_seconds([(max(start,e.start),min(end,e.end)) for e in events])
    home_state = db.get(home.HomeState, user.id)
    units = (home_state.plan or {}).get('units', []) if home_state else []
    course_documents = {item.get('document_id') for unit in units for item in [unit, *unit.get('references', [])]}
    course_documents.discard(None)
    course_seconds = union_seconds([
        (max(start, event.start), min(end, event.end)) for event in events
        if event.document_id in course_documents and event.kind in {'reading', 'practice'}
    ])
    reading={}
    for e in events:
        if e.kind=='reading' and e.document_id and e.page: reading.setdefault(e.document_id,set()).add(e.page)
    records=[]
    for did,pages in reading.items():
        d=db.get(Document,did)
        if d: records.append({'document_id':did,'title':d.title,'original_name':d.original_name,'pages':sorted(pages)})
    attempts=list(db.scalars(select(Submission).where(Submission.user_id==user.id,Submission.created>=start,Submission.created<end)))
    return {'date':datetime.now(TZ).date().isoformat(),'seconds':secs,'course_seconds':course_seconds,'reading':records,'practice_count':len(attempts),
            'chat_seconds':union_seconds([(max(start,e.start),min(end,e.end)) for e in events if e.kind=='chat']),
            'assessment':'尚无充分记录评估薄弱点。','suggestion':'继续上次阅读，核对一个不理解的概念，再做一次有来源的练习。' if records else '先完善学习档案，导入一份你正在复习的资料。',
            'basis':'依据当天有效活动生成行动建议；未做掌握程度诊断。'}

@app.get('/api/home/overview')
def home_overview(user=Depends(current_user), db: Session = Depends(get_db)):
    data = home.home_view(db, user.id, compact=True)
    return {'target': data['target'], 'plan': data['plan'], 'offline': data['offline'], 'today': dashboard(user, db)}


def task_for(db,did): return db.scalar(select(Task).where(Task.document_id==did,Task.category=='document').order_by(Task.created.desc()))

def document_out(db, doc):
    task = task_for(db, doc.id)
    progress = db.scalar(select(ReadingProgress).where(ReadingProgress.user_id == doc.user_id, ReadingProgress.document_id == doc.id))
    return document_card(doc, task, progress)


def document_card(doc, task, progress):
    revision=preview_cache.revision(doc)
    return {**dump(doc,('storage_path','preview_path')),'preview_revision':revision,'preview_ready':bool(revision),'processing':task.detail if task else {},'last_page':progress.page if progress else 1}

def process_document(did):
    from .tasks import make_preview,extract_pdf_pages,OCRUnavailableError
    from . import document_ingest
    with SessionLocal() as db:
        doc=db.get(Document,did);task=task_for(db,did)
        if not doc or not task or task.status not in {'queued','interrupted','failed'}: return
        status=task.status
        claim=db.execute(Task.__table__.update().where(Task.id==task.id,Task.status==status).values(status='processing'))
        if not claim.rowcount:
            return
        task.status='processing';doc.status='processing';db.commit()
        started=time.perf_counter()
        try:
            suffix=Path(doc.original_name).suffix.lower()
            preview=Path(doc.preview_path) if doc.preview_path and Path(doc.preview_path).is_file() else make_preview(Path(doc.storage_path),suffix)
            doc.preview_path=str(preview)
            with fitz.open(preview) as pdf:
                count=len(pdf)
                headings=[row[1] for row in pdf.get_toc()][:220] if task.detail.get('auto_ingest') else []
            task.detail={**task.detail,'preview':'ready','index':'processing','page_count':count,'version':doc.version,
                         'page_mapping':'physical_pdf','slide_mapping':suffix=='.pptx'}
            db.commit()
            if not task.detail.get('text_extracted'):
                stage=time.perf_counter()
                task.detail={**task.detail,'ocr':'processing'};db.commit()
                existing=set(db.scalars(select(DocumentChunk.page).where(DocumentChunk.document_id==did)))
                for page,text in enumerate(extract_pdf_pages(preview),1):
                    if page not in existing and text.strip():
                        db.add(DocumentChunk(document_id=did,page=page,text=text,keywords=[]))
                    if page%8==0 or page==count:
                        task.detail={**task.detail,'indexed_pages':page};db.commit()
                task.detail={**task.detail,'text_extracted':True,'ocr':'ready','extraction_seconds':round(time.perf_counter()-stage,2)}
                db.commit()
            retrieval='lexical'
            if task.detail.get('auto_ingest'):
                texts=list(db.scalars(select(DocumentChunk.text).where(DocumentChunk.document_id==did).order_by(DocumentChunk.page)))
                if not texts:
                    raise ValueError('未提取到可用正文')
                stage=time.perf_counter()
                info=document_ingest.classify(doc.title,suffix,headings,'\n'.join(texts[:16])[:16000])
                task.detail={**task.detail,'subject_classification':info,'classification_seconds':round(time.perf_counter()-stage,3),'text_pages':len(texts)}
                if info['status']=='matched':
                    task.detail={**task.detail,'course_role':info['role'],'course_module':info['module'],'index':'embedding'}
                    db.commit()
                    def update_progress(stats):
                        task.detail={**task.detail,'embedding':dict(stats)};db.commit()
                    stats=document_ingest.index_pages(texts,update_progress)
                    task.detail={**task.detail,'embedding':stats}
                    retrieval='hybrid'
            task.status='ready';doc.status='ready'
            task.detail={k:v for k,v in task.detail.items() if k!='error'}
            task.detail={**task.detail,'index':'ready','retrieval':retrieval,'processing_seconds':round(time.perf_counter()-started,2)}
            db.commit()
        except Exception as exc:
            db.rollback()
            task.status='failed';doc.status='needs_ocr' if isinstance(exc,OCRUnavailableError) else 'failed'
            vector_failed=task.detail.get('index')=='embedding'
            task.detail={**task.detail,'error':('本地向量化失败，可重试并复用已完成向量。' if vector_failed else str(exc)[:370]),
                         'ocr':'ready' if task.detail.get('text_extracted') else doc.status,
                         'index':'vector_failed' if vector_failed else 'partial' if doc.preview_path else 'unavailable'}
            if vector_failed:
                logging.getLogger(__name__).warning('Document ingestion embedding failed: %s',type(exc).__name__)
            db.commit()


def document_catalog(db,uid,*,ready_only=False):
    statement=select(Document).where(Document.user_id==uid).order_by(Document.created_at.desc())
    if ready_only:
        statement=statement.where(Document.status=='ready')
    documents=list(db.scalars(statement))
    if not documents:
        return []
    latest_tasks=select(
        Task.id.label('id'),
        func.row_number().over(partition_by=Task.document_id,order_by=(Task.created.desc(),Task.id.desc())).label('rank'),
    ).where(Task.user_id==uid,Task.category=='document').subquery()
    tasks={task.document_id:task for task in db.scalars(select(Task).join(latest_tasks,latest_tasks.c.id==Task.id)
                                                      .where(latest_tasks.c.rank==1))}
    return [(doc,tasks.get(doc.id)) for doc in documents]


@app.get('/api/documents')
def documents(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=document_catalog(db,user.id)
    if not rows:
        return []
    progress = {p.document_id: p for p in db.scalars(select(ReadingProgress).where(ReadingProgress.user_id == user.id))}
    return [document_card(doc,task,progress.get(doc.id)) for doc,task in rows
            if not (task and task.detail.get('archived'))]


@app.get('/api/documents/{did}')
def document_detail(did: str, user=Depends(current_user), db: Session = Depends(get_db)):
    return document_out(db, owner_doc(db, user.id, did))


@app.get('/api/bootstrap')
def bootstrap(request: Request, db: Session = Depends(get_db)):
    try:
        user = current_user(request, db)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        return {'authenticated': False, 'student_id': None}
    return {'authenticated': True, 'student_id': student_number(user), 'documents': documents(user, db),
            'profile': profile(user, db), 'health': health()}

@app.post('/api/documents',status_code=201)
async def upload(background_tasks:BackgroundTasks,file:UploadFile=File(...),user=Depends(current_user),db:Session=Depends(get_db)):
    name=Path(file.filename or '').name;suffix=Path(name).suffix.lower()
    if suffix not in {'.pdf','.pptx','.docx'}: raise HTTPException(422,'支持 PDF、PPTX、DOCX；旧版 PPT 请先另存为 PPTX 或 PDF。')
    did=str(uuid4());folder=settings.storage_root/'documents'/user.id/did;folder.mkdir(parents=True)
    target=folder/('original'+suffix);size=0;sha=hashlib.sha256()
    with target.open('wb') as out:
        while chunk:=await file.read(1024*1024):
            size+=len(chunk)
            if size>128*1024*1024: target.unlink(missing_ok=True);raise HTTPException(413,'单份资料请小于 128 MB')
            sha.update(chunk);out.write(chunk)
    if size==0: raise HTTPException(422,'文件为空')
    previous=db.scalar(select(Task).where(Task.user_id==user.id,Task.category=='document',Task.detail['sha256'].as_string()==sha.hexdigest()))
    if previous:
        target.unlink(missing_ok=True)
        return {**document_out(db,db.get(Document,previous.document_id)),'duplicate':True}
    versions=list(db.scalars(select(Document).where(Document.user_id==user.id,Document.original_name==name)))
    doc=Document(id=did,user_id=user.id,title=Path(name).stem,original_name=name,media_type=file.content_type or 'application/octet-stream',storage_path=str(target),version=max([d.version for d in versions],default=0)+1)
    db.add(doc);db.add(Task(user_id=user.id,document_id=did,category='document',status='queued',detail={'sha256':sha.hexdigest(),'auto_ingest':True,'upload_bytes':size,'preview':'queued','ocr':'queued','index':'queued'},created=stamp()));db.commit()
    background_tasks.add_task(process_document,did)
    return document_out(db,doc)

@app.post('/api/documents/{did}/retry')
def retry_document(did:str,background_tasks:BackgroundTasks,user=Depends(current_user),db:Session=Depends(get_db)):
    doc=owner_doc(db,user.id,did);task=task_for(db,did)
    if task.status in {'processing','queued'}: return {'status':task.status}
    task.status='queued';doc.status='queued';db.commit();background_tasks.add_task(process_document,did);return {'status':'queued'}

@app.get('/api/documents/{did}/preview')
def preview(did:str,user=Depends(current_user),db:Session=Depends(get_db)):
    d=owner_doc(db,user.id,did)
    if not d.preview_path: raise HTTPException(409,'预览正在处理，稍后重试')
    return FileResponse(d.preview_path,media_type='application/pdf')

@app.get('/api/documents/{did}/pages/{page}/image')
def page_image(did: str, page: int, request: Request, thumbnail: bool = False, format: str = 'png', revision: str = '',
               user=Depends(current_user), db: Session=Depends(get_db)):
    d=owner_doc(db,user.id,did)
    if not d.preview_path: raise HTTPException(409,'预览未准备好')
    if format not in {'png', 'webp'}:
        raise HTTPException(422, '不支持的图片格式')
    info = Path(d.preview_path).stat()
    fingerprint = f'{did}:{d.version}:{info.st_mtime_ns}:{info.st_size}:{page}:{thumbnail}:{format}:1'
    etag = '"' + digest(fingerprint) + '"'
    headers = {'Cache-Control': 'private, max-age=86400, immutable' if revision and revision==preview_cache.revision(d) else 'private, no-cache', 'ETag': etag, 'Vary': 'Cookie'}
    if etag in [value.strip().removeprefix('W/') for value in request.headers.get('If-None-Match', '').split(',')]:
        return Response(status_code=304, headers=headers)
    image=preview_cache.image(d,page,thumbnail,format)
    return Response(image, media_type='image/'+format, headers=headers)

@app.get('/api/documents/{did}/pages/{page}/text')
def page_text(did:str,page:int,user=Depends(current_user),db:Session=Depends(get_db)):
    owner_doc(db,user.id,did);c=db.scalar(select(DocumentChunk).where(DocumentChunk.document_id==did,DocumentChunk.page==page))
    return {'physical_page':page,'text':c.text if c else '', 'ready':bool(c)}


@app.get('/api/documents/{did}/reading')
def reader_structure(did: str, user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    location = db.get(reading.ReadingLocation, did)
    progress = db.scalar(select(ReadingProgress).where(ReadingProgress.document_id == did))
    mapping = Path(doc.storage_path).parent/'slides-map.json' if doc.media_type=='application/vnd.huiyan.slides+pdf' else None
    original_pages = json.loads(mapping.read_text(encoding='utf-8')) if mapping and mapping.is_file() else []
    return {'kind': reading.kind(doc), **reading.structure(doc), 'original_pages': original_pages,
            'location': {'block': location.block if location else None, 'ratio': progress.scroll_ratio if progress else 0},
            'vision': bool(settings.model.get('api_key') and settings.model.get('vision_model'))}


@app.get('/api/documents/{did}/reading/images/{image_id}')
def reader_word_image(did: str, image_id: str, user=Depends(current_user), db: Session=Depends(get_db)):
    body, media_type = reading.word_image(owner_doc(db, user.id, did), image_id)
    return Response(body, media_type=media_type)


@app.get('/api/documents/{did}/pages/{page}/layout')
def reader_page_layout(did: str, page: int, user=Depends(current_user), db: Session=Depends(get_db)):
    return reading.page_layout(owner_doc(db, user.id, did), page)


@app.get('/api/documents/{did}/pages/{page}/region')
def reader_page_region(did: str, page: int, rect: str, user=Depends(current_user), db: Session=Depends(get_db)):
    _, image = reading.page_region(owner_doc(db, user.id, did), page, rect.split(','))
    return Response(image, media_type='image/png')



@app.get('/api/documents/{did}/pages/{page}/ink')
def reader_ink(did: str, page: int, user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    task = task_for(db, did)
    bounded(page, 1, (task.detail or {}).get('page_count', 1) if task else 1)
    return ink.load_page(db, doc, page)


@app.put('/api/documents/{did}/pages/{page}/ink')
def write_reader_ink(did: str, page: int, payload: ink.InkUpdate, user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    task = task_for(db, did)
    bounded(page, 1, (task.detail or {}).get('page_count', 1) if task else 1)
    return ink.save_page(db, doc, page, payload)



@app.get('/api/documents/{did}/reading/annotations/{scope}')
def get_reader_annotations(did: str, scope: str, user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    task = task_for(db, did)
    reader_annotations.validate_scope(doc, scope, (task.detail or {}).get('page_count', 1) if task else 1)
    return reader_annotations.load_annotations(db, doc, scope)


@app.put('/api/documents/{did}/reading/annotations/{scope}/{key}')
def put_reader_annotation(did: str, scope: str, key: str, payload: reader_annotations.Edit,
                          user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    task = task_for(db, did)
    reader_annotations.validate_scope(doc, scope, (task.detail or {}).get('page_count', 1) if task else 1)
    return reader_annotations.save_annotation(db, doc, scope, key, payload.value)


@app.get('/api/documents/{did}/reading/search')
def reader_search(did: str, q: str, user=Depends(current_user), db: Session=Depends(get_db)):
    doc = owner_doc(db, user.id, did)
    term = q.strip().casefold()[:150]
    if not term:
        return []
    matches = []
    if reading.kind(doc) == 'article':
        blocks = reading.word_blocks(doc)
    else:
        chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == did).order_by(DocumentChunk.page))
        blocks = ({'text': row.text, 'page': row.page} for row in chunks)
    for block in blocks:
        text = block['text']
        offset = text.casefold().find(term)
        if offset >= 0:
            matches.append({'page': block.get('page'), 'block': block.get('id'),
                            'text': text[max(0, offset - 35):offset + len(term) + 65]})
        if len(matches) == 60:
            break
    return matches


@app.put('/api/documents/{did}/progress')
def progress(did:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    doc=owner_doc(db,user.id,did);task=task_for(db,did);page=bounded(payload.get('page'),1,(task.detail or {}).get('page_count',1))
    block = payload.get('block')
    if block is not None and not any(block == part['id'] for part in reading.word_blocks(doc)):
        raise HTTPException(422, '段落位置无效')
    from sqlalchemy.dialects.sqlite import insert
    ratio=max(0,min(1,float(payload.get('scroll_ratio',0))))
    statement=insert(ReadingProgress).values(document_id=did,user_id=user.id,page=page,scroll_ratio=ratio)
    statement=statement.on_conflict_do_update(index_elements=['document_id'],set_={'page':page,'scroll_ratio':ratio,'updated_at':datetime.now(timezone.utc).replace(tzinfo=None)})
    db.execute(statement)
    if 'block' in payload:
        location = db.get(reading.ReadingLocation, did)
        if block:
            if location: location.block = block
            else: db.add(reading.ReadingLocation(document_id=did, block=block))
        elif location:
            db.delete(location)
    db.commit()
    return {'saved':True,'page':page}


def note_output(row, detail):
    return {**dump(row), **reading.note_data(detail)}


def validated_note_detail(db, uid, payload, previous=None):
    data = dict(previous or {})
    if 'tags' in payload:
        tags = payload['tags']
        if not isinstance(tags, list) or len(tags) > 12:
            raise HTTPException(422, '最多可添加 12 个标签')
        data['tags'] = list(dict.fromkeys(str(tag).strip()[:24] for tag in tags if str(tag).strip()))
    if 'state' in payload:
        if payload['state'] not in ('open', 'understood'):
            raise HTTPException(422, '笔记状态无效')
        data['state'] = payload['state']
    if 'type' in payload:
        if payload['type'] not in ('note', 'topic', 'highlight', 'excerpt', 'ai'):
            raise HTTPException(422, '笔记类型无效')
        data['type'] = payload['type']
    if 'sources' in payload:
        sources = payload['sources']
        if not isinstance(sources, list) or len(sources) > 30:
            raise HTTPException(422, '一条笔记最多可保存 30 个来源')
        data['sources'] = []
        for source in sources:
            if not isinstance(source, dict):
                raise HTTPException(422, '来源格式无效')
            doc = owner_doc(db, uid, source.get('document_id'))
            block = source.get('block')
            page = source.get('page')
            if block:
                part = next((part for part in reading.word_blocks(doc) if part['id'] == block), None)
                if not part: raise HTTPException(422, '段落位置无效')
                page = part.get('page')
            if page is not None:
                page = bounded(page, 1, (task_for(db, doc.id).detail or {}).get('page_count', 1))
            if not page and not block:
                raise HTTPException(422, '来源需要可定位的位置')
            rect = source.get('rect')
            if rect is not None and (not page or block):
                raise HTTPException(422, '请在原页选择图片区域')
            rect = reading.checked_rect(rect) if rect is not None else None
            boxes = source.get('boxes', [])
            if not isinstance(boxes, list) or len(boxes) > 60:
                raise HTTPException(422, '文字选区过长，请分段保存')
            color = source.get('color', 'yellow')
            data['sources'].append({'document_id': doc.id, 'title': doc.title, 'version': doc.version,
                                    'kind': reading.kind(doc), 'page': page, 'block': block, 'rect': rect,
                                    'boxes': [reading.checked_rect(box) for box in boxes],
                                    'color': color if color in ('yellow', 'rose', 'blue') else 'yellow',
                                    'quote': str(source.get('quote') or '')[:4000]})
    return data


@app.get('/api/notes')
def notes(document_id: str | None = None, q: str = '', user=Depends(current_user), db: Session=Depends(get_db)):
    if document_id:
        owner_doc(db, user.id, document_id)
    query = (select(SavedItem, reading.NoteDetail).outerjoin(reading.NoteDetail)
             .where(SavedItem.user_id == user.id).order_by(SavedItem.updated.desc()))
    result = []
    for row, detail in db.execute(query):
        item = note_output(row, detail)
        if document_id and row.document_id != document_id and not any(a['document_id'] == document_id for a in item['sources']):
            continue
        if q.casefold() in ' '.join([row.title, row.note, row.content, *item['tags'],
                                    *(a['quote'] for a in item['sources'])]).casefold():
            result.append(item)
    return result


@app.post('/api/notes')
def save_note(payload: dict, user=Depends(current_user), db: Session=Depends(get_db)):
    did = payload.get('document_id')
    mid = payload.get('message_id')
    version = page = None
    content = ''
    if did:
        doc = owner_doc(db, user.id, did)
        version = doc.version
        page = bounded(payload.get('page', 1), 1, (task_for(db, did).detail or {}).get('page_count', 1))
    if mid:
        msg = db.get(Message, mid)
        if not msg or msg.role != 'assistant': raise HTTPException(404, '回答不存在')
        owner_conv(db, user.id, msg.conversation_id)
        excerpt = payload.get('excerpt')
        if excerpt and (not isinstance(excerpt, str) or excerpt not in msg.content):
            raise HTTPException(422, '选中内容与原回答不一致')
        content = (excerpt or msg.content)[:16000]
        citations = [dict(c, page=c.get('physical_page'), block=c.get('block_id'), quote=c.get('text', ''))
                     for c in (msg.context or {}).get('citations', [])
                     if c.get('document_id') and (c.get('physical_page') or c.get('block_id'))]
        payload = {**payload, 'type': 'ai', 'sources': citations}
    data = validated_note_detail(db, user.id, payload)
    if not did and not mid and not data.get('sources') and data.get('type') != 'topic':
        raise HTTPException(422, '需要资料来源或专题笔记类型')
    row = SavedItem(user_id=user.id, message_id=mid, document_id=did, version=version, page=page,
                    title=str(payload.get('title') or '学习笔记')[:200], note=str(payload.get('note') or '')[:10000],
                    content=content, updated=stamp())
    db.add(row)
    db.flush()
    detail = reading.NoteDetail(note_id=row.id, data=data)
    db.add(detail)
    db.commit()
    return note_output(row, detail)


@app.put('/api/notes/{nid}')
def edit_note(nid: str, payload: dict, user=Depends(current_user), db: Session=Depends(get_db)):
    row = db.get(SavedItem, nid)
    if not row or row.user_id != user.id: raise HTTPException(404, '笔记不存在')
    detail = db.get(reading.NoteDetail, nid)
    data = validated_note_detail(db, user.id, payload, detail.data if detail else {})
    if detail:
        detail.data = data
    else:
        detail = reading.NoteDetail(note_id=nid, data=data)
        db.add(detail)
    row.note = str(payload.get('note', row.note))[:10000]
    row.title = str(payload.get('title', row.title))[:200]
    row.updated = stamp()
    db.commit()
    return note_output(row, detail)


@app.delete('/api/notes/{nid}')
def delete_note(nid: str, user=Depends(current_user), db: Session=Depends(get_db)):
    row = db.get(SavedItem, nid)
    if not row or row.user_id != user.id: raise HTTPException(404, '笔记不存在')
    detail = db.get(reading.NoteDetail, nid)
    if detail: db.delete(detail)
    db.flush()
    db.delete(row)
    db.commit()
    return {'deleted': True}


@app.get('/api/notes/export')
def export_notes(user=Depends(current_user), db: Session=Depends(get_db)):
    entries = notes(user=user, db=db)
    sections = ['# 慧研学习笔记']
    for item in entries:
        sources = item['sources'] or ([item] if item['document_id'] and item['page'] else [])
        links = []
        for source in sources:
            location = f"第 {source['page']} 页" if source.get('page') else '原文'
            link = f"[{source['title']} · v{source['version']} · {location}](/huiyan{reading.reading_href(source)})"
            links.append(link)
            if source.get('quote'):
                links.append('\n'.join('> ' + line for line in source['quote'].splitlines()))
        sections.append('\n\n'.join(part for part in [f"## {item['title']}", ' '.join('#' + t for t in item['tags']),
                                                    item['note'], item['content'], *links] if part))
    return Response('\n\n'.join(sections), media_type='text/markdown',
                    headers={'Content-Disposition':'attachment; filename="huiyan-notes.md"'})


@app.get('/api/conversations')
def conversations(kind:str='general',document_id:str|None=None,user=Depends(current_user),db:Session=Depends(get_db)):
    query=select(Conversation).where(Conversation.user_id==user.id,Conversation.kind==kind)
    if document_id: owner_doc(db,user.id,document_id);query=query.where(Conversation.document_id==document_id)
    return [dump(c) for c in db.scalars(query.order_by(Conversation.updated.desc()))]

@app.post('/api/conversations')
def create_conversation(payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    kind=payload.get('kind','general');did=payload.get('document_id');scope=payload.get('scope',[])
    if kind not in {'general','reading','practice','home'}: raise HTTPException(422,'会话类型无效')
    if kind=='reading':
        if not did: raise HTTPException(422,'阅读会话需要资料')
        owner_doc(db,user.id,did);scope=[did]
    if kind in {'practice','home'}:
        did=None
        scope=[]
    for selected in scope: owner_doc(db,user.id,selected)
    mode='exchange' if kind in {'practice','home'} else payload.get('mode','materials' if kind=='reading' else 'exchange')
    if mode not in {'materials','exchange'}:raise HTTPException(422,'模式无效')
    row=Conversation(user_id=user.id,kind=kind,document_id=did,scope=scope,mode=mode,updated=stamp());db.add(row);db.commit();return dump(row)

@app.get('/api/conversations/{cid}')
def conversation(cid:str,user=Depends(current_user),db:Session=Depends(get_db)):
    c=owner_conv(db,user.id,cid)
    return {**dump(c),'learning_task':learning_task.load(db,user.id,'c:'+cid),'messages':[dump(m) for m in db.scalars(select(Message).where(Message.conversation_id==cid).order_by(Message.created,Message.id))]}

@app.put('/api/conversations/{cid}')
def update_conversation(cid:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    c=owner_conv(db,user.id,cid)
    if 'scope' in payload:
        if c.kind=='reading' and payload['scope']!=[c.document_id]: raise HTTPException(422,'跨资料请使用综合对话')
        for did in payload['scope']:owner_doc(db,user.id,did)
        c.scope=payload['scope']
    if payload.get('mode') in {'exchange','materials'}:c.mode=payload['mode']
    if payload.get('style') in {'auto','concise','plain','detailed'}:c.style=payload['style']
    db.commit();return dump(c)

@app.delete('/api/conversations/{cid}')
def delete_conversation(cid:str,user=Depends(current_user),db:Session=Depends(get_db)):
    c=owner_conv(db,user.id,cid)
    if cid in busy:raise HTTPException(409,'请先停止当前回答')
    learning_events.delete_origin(db,user.id,'c:'+cid)
    for m in db.scalars(select(Message).where(Message.conversation_id==cid)):db.delete(m)
    state=db.get(assistant_hub.AssistantRecordState,(user.id,'c:'+cid))
    if state:db.delete(state)
    db.delete(c);db.commit();return {'deleted':True}

def should_audit_chat(context,trace):
    graph=trace.get('agent_graph',{})
    if graph.get('candidate_check_policy') not in {'selective','disabled'} or graph.get('high_risk'):
        return True
    coverage=context['question_plan'].get('coverage',[])
    return not coverage or any(check.get('sufficient') is not True for check in coverage)


@app.post('/api/conversations/{cid}/messages')
async def send(cid:str,payload:dict,request:Request,user=Depends(current_user),db:Session=Depends(get_db)):
    c=owner_conv(db,user.id,cid);question=str(payload.get('message','')).strip()
    if not question or len(question)>12000:raise HTTPException(422,'请输入 1–12000 字的问题')
    if cid in busy:raise HTTPException(409,'此会话仍在生成')
    style=payload.get('style',c.style)
    if style not in {'auto','concise','plain','detailed'}:raise HTTPException(422,'讲解方式无效')
    context={'kind':c.kind,'mode':c.mode,'scope':list(c.scope),'style':style,'config_version':VERSION,'today':datetime.now(TZ).date().isoformat()}
    test_metadata=assistant_hub.metadata(db,user.id,'c:'+cid)
    if test_metadata.get('evaluation_only') is True:
        context['evaluation_only']=True
        if test_metadata.get('performance_variant') in {'baseline','optimized'}:context['performance_variant']=test_metadata['performance_variant']
        if test_metadata.get('capture_prompts') is True:context['capture_prompts']=True
    from . import learner_memory
    context['learning_memory']=learner_memory.resolve(db,user.id,question)
    if course803.active() and c.kind == 'general' and c.mode == 'materials':
        available = {card['id'] for card in documents(user, db)
                     if card['processing'].get('course_role') in {'lecture', 'book'}}
        context['scope'] = [did for did in context['scope'] if did in available] or sorted(available)
    file_context,file_images=prompt_files.resolve(db,user.id,payload.get('prompt_files',[]))
    if file_context:context['prompt_files']=file_context
    page=None
    direct_evidence=None
    image_input=None
    if c.kind=='practice':
        exercise_id=payload.get('exercise_id',learning_task.load(db,user.id,'c:'+cid).get('practice_exercise_id'))
        if exercise_id is not None:
            if not isinstance(exercise_id,str):raise HTTPException(422,'试卷标识无效')
            ex=exercise_for(db,user.id,exercise_id)
            has_grade=bool(db.scalar(select(Submission.id).where(Submission.exercise_id==ex.id,Submission.user_id==user.id,Submission.status=='graded').limit(1)))
            context['practice_task']={'exercise_id':ex.id,'assessment_status':'has_saved_grade' if has_grade else 'not_graded','questions':[{k:q[k] for k in ('id','prompt','type','points') if k in q} for q in ex.snapshot.get('questions',[])[:30]],'scope_role':'当前试卷题干；未提交时不提供参考答案'}
            candidate={ex.snapshot.get('scope',{}).get('document_id'),*(e.get('document_id') for e in ex.snapshot.get('evidence',[]))}
        else:candidate=set()
        named=assistant_subjects.mentioned(question)
        eligible=[];selected_modules=set()
        for doc in db.scalars(select(Document).where(Document.user_id==user.id)):
            meta=course803.detail(db,doc)
            if not meta.get('archived') and meta.get('course_role') in {'lecture','book'} and ((doc.id in candidate and not named) or meta.get('course_module') in named):
                eligible.append(doc.id)
                selected_modules.add(meta.get('course_module'))
        if eligible:context.update(scope=eligible,mode='materials')
        if len(named)==1:
            subject=next(iter(named));context.update(subject=subject,subject_label=assistant_subjects.SUBJECTS[subject],allowed_subjects=[subject])
        elif len(selected_modules)==1:
            subject=next(iter(selected_modules))
            if subject in assistant_subjects.SUBJECTS:context.update(subject=subject,subject_label=assistant_subjects.SUBJECTS[subject],allowed_subjects=[subject])
    if c.kind=='home':
        selected_news=payload.get('news_items')
        if selected_news:
            direct_evidence=news_assistant.resolve(db,user.id,selected_news)
            context.update(mode='materials',news_items=selected_news,reading_scope='news')
        else:
            context['mode']='exchange'
    if c.kind=='reading':
        d=owner_doc(db,user.id,c.document_id);doc_meta=course803.detail(db,d)
        if doc_meta.get('archived') or doc_meta.get('course_role')=='journal':
            raise HTTPException(409,'这份资料可查看历史原文，专业课问答请选 803 课件或教材')
        page=bounded(payload.get('page'),1,doc_meta.get('page_count',1))
        context.update(document_id=d.id,version=d.version,physical_page=page,selected_text=str(payload.get('selected_text',''))[:2000])
        scope_kind = payload.get('reading_scope')
        if scope_kind:
            context['reading_scope'] = scope_kind
            if scope_kind == 'documents':
                ids = payload.get('reading_documents')
                if not isinstance(ids, list) or not 1 <= len(ids) <= 7 or not all(isinstance(i, str) for i in ids):
                    raise HTTPException(422, '请选择 1–7 份补充资料')
                context['scope'] = list(dict.fromkeys([d.id, *ids]))
                for did in context['scope']:
                    selected_doc = owner_doc(db, user.id, did)
                    if did != d.id and course803.active() and course803.detail(db, selected_doc).get('course_role') not in {'lecture','book'}:
                        raise HTTPException(422, '补充资料仅支持 803 课件和教材')
            elif scope_kind not in ('document', 'legacy'):
                if scope_kind == 'region':
                    direct_evidence, image_input = await asyncio.to_thread(reading.local_evidence, None, d, page, payload, settings.model)
                else:
                    direct_evidence, image_input = reading.local_evidence(db, d, page, payload, settings.model)
        note_review = payload.get('reading_note_review')
        if note_review is not None:
            if not isinstance(note_review, dict) or note_review.get('action') not in ('check', 'expand'):
                raise HTTPException(422, '笔记辅导方式无效')
            note_text = note_review.get('text')
            if not isinstance(note_text, str) or not note_text.strip() or len(note_text) > 6000:
                raise HTTPException(422, '请提供 1–6000 字的笔记')
            if c.mode != 'materials':
                raise HTTPException(422, '笔记辅导需要资料依据')
            context['note_review'] = {'action': note_review['action'], 'text': note_text.strip()}

        note_ids = payload.get('reading_notes', [])
        if not isinstance(note_ids, list) or len(note_ids) > 4 or not all(isinstance(i, str) for i in note_ids):
            raise HTTPException(422, '每轮最多选择 4 条笔记')
        if note_ids:
            note_rows = list(db.scalars(select(SavedItem).where(SavedItem.user_id == user.id, SavedItem.id.in_(note_ids))))
            if len(note_rows) != len(set(note_ids)): raise HTTPException(404, '笔记不存在')
            context['selected_notes'] = [{'id': n.id, 'title': n.title, 'text': (n.note or n.content)[:1300]} for n in note_rows]
        if payload.get('reading_block') and reading.kind(d) == 'article':
            context['block_id'] = str(payload['reading_block'])[:30]
        if payload.get('reading_rect') and scope_kind == 'region':
            context['region'] = reading.checked_rect(payload['reading_rect'])

    if c.mode=='materials' and not c.scope and not context.get('learning_attachments') and not file_context:raise HTTPException(422,'请先选择资料范围')
    if cid in busy:raise HTTPException(409,'此会话仍在生成')
    history=list(db.scalars(select(Message).where(Message.conversation_id==cid).order_by(Message.created,Message.id)))
    focus=payload.get('followup_message_id')
    if focus:
        previous=next((h for h in history if h.id==focus and h.role=='assistant' and h.status=='complete'),None)
        if not previous:raise HTTPException(422,'追问对象不在当前会话')
        context['followup_message_id']=focus;context['followup_excerpt']=previous.content[:2500]
    context['learning_task']=learning_task.prepare(db,user.id,'c:'+cid,question,context)
    if context.get('practice_task') and context['learning_task'].get('practice_exercise_id') not in (None,context['practice_task']['exercise_id']):
        context['learning_task']={};history=[]
    from types import SimpleNamespace
    history_snapshot=[SimpleNamespace(role=h.role,content=h.content,status=h.status,subject=h.context.get('subject'),cross_subject=h.context.get('cross_subject',False)) for h in history]
    evidence=[];uid=user.id
    user_message=Message(conversation_id=cid,role='user',content=question,context=context,created=time.time_ns())
    answer=Message(conversation_id=cid,role='assistant',content='',status='streaming',context={**context,'citations':evidence},created=time.time_ns()+1)
    record=RequestRecord(user_id=user.id,source=c.kind,question=question,status='streaming',evidence=evidence,trace={'version':VERSION,'context':context,'history_messages':min(6,len(history)),'retrieval':{'engine':'pending' if c.mode=='materials' else 'none'},'tools':[]},created=stamp())
    if not history:c.title=question[:40]
    c.updated=stamp();c.style=style;db.add_all([user_message,answer,record]);db.flush();record.message_id=answer.id;aid=answer.id;rid=record.id;db.commit();busy.add(cid)
    async def generate():
        nonlocal direct_evidence
        text='';status='complete';started=time.monotonic()
        def event(kind,value):return f'event: {kind}\ndata: {json.dumps(value,ensure_ascii=False)}\n\n'
        yield event('start',{'message_id':aid,'request_id':rid,'context':context,'citations':evidence})
        try:
            from . import performance
            performance_token=performance.variant.set(context.get('performance_variant'))
            context['performance']={'overlap_memory':performance.enabled('overlap_memory'),'rerank_cache':performance.enabled('rerank_cache')}
            selected=[]
            from . import task_routing
            from .ai import call_measurements
            measurements=[]
            measurement_token=call_measurements.set(measurements)
            if context.get('capture_prompts'):
                from .ai import request_snapshots
                prompt_snapshots=[];capture_token=request_snapshots.set(prompt_snapshots)
            from . import hindsight_memory
            from .streaming import progress
            await progress('memory','正在读取讲解偏好')
            remote_job=None;event_job=None
            if performance.enabled('overlap_memory'):
                remote_job=asyncio.create_task(hindsight_memory.recall_cached(uid,question))
                remote={'status':'background','connected':False,'facts':[]}
            else:remote=await hindsight_memory.recall(uid,question)
            context['learning_memory']={**context['learning_memory'],'hindsight':remote,'hindsight_connected':remote['connected']}
            if remote['connected']:context['learning_memory']['backend']='huiyan_local_explicit+hindsight'
            from . import learning_agent
            combined=(settings.combined_query_planning and settings.adaptive_chat and context['kind']=='general'
                      and context['mode']=='materials' and not task_routing.explicit_tasks(question)
                      and not context.get('note_review'))
            context['task_plan']=await task_routing.plan(question,history_snapshot,context,json_model,
                **({'allow_model':False} if combined else {}))
            context['task_plan']=learning_task.anchor(question,context['task_plan'],context['learning_task'])
            if context['task_plan'].get('topic_changed'):context['learning_task']={}
            context['teaching_plan']=teaching.plan(question,context)
            routed_tasks=set(context['task_plan']['tasks'])
            allows_knowledge_planning=('knowledge' in routed_tasks
                and routed_tasks <= {'knowledge','practice_guide','clarify'})
            model_planning=settings.adaptive_chat and context['kind']=='general' and allows_knowledge_planning
            if settings.adaptive_chat and not model_planning:
                from .chat_policy import classify
                context['chat_policy']=classify(question,context['teaching_plan'])
            if context['teaching_plan'].get('retrieval_focus') and not context['task_plan'].get('topic_changed'):
                context['task_plan']={**context['task_plan'],'retrieval_query':context['teaching_plan']['retrieval_focus'],
                                      'rewrite':'explicit_'+context['teaching_plan']['type']+'_focus'}
            if context['task_plan']['tasks']==['learning_review']:
                context['mode']='exchange'
                context['learning_review']=await learning_events.review(uid,question,json_model)
            # Clarification must not disable retrieval of explicitly named concepts.
            retrieval_question=context['task_plan']['retrieval_query']
            prepared_plan=None
            prepared_policy=None
            if combined and model_planning:
                await progress('analyze','正在拆解并改写问题')
                with SessionLocal() as store:
                    room=store.get(Conversation,cid)
                    recent=assistant_subjects.planning_history(store,uid,room,question,history_snapshot,
                        context['task_plan'].get('topic_changed',False))
                    catalog=assistant_subjects.labels(store,uid)
                prepared_plan,prepared_policy=await learning_agent.plan_question(
                    question,retrieval_question,recent,json_model,routing=catalog)
                context['combined_planning']=True
                context['chat_policy']=prepared_policy
                advice=prepared_plan.get('routing',{})
                if advice.get('subject'):
                    context['task_plan']['subject']=advice['subject']
                if advice.get('task')=='clarify' and not prepared_policy.get('planning_degraded') and not advice.get('subject') and not assistant_subjects.mentioned(question):
                    context['task_plan']['tasks']=list(dict.fromkeys([*context['task_plan']['tasks'],'clarify']))
            if context['kind']=='general':
                with SessionLocal() as store:
                    modules=await assistant_subjects.route(store,uid,store.get(Conversation,cid),retrieval_question,history_snapshot,context,json_model)
                    attachments=assistant_hub.metadata(store,uid,'c:'+cid).get('attachments',[])
                    allowed=set(context.get('allowed_subjects',[]))
                    if allowed:
                        kept=[item for item in attachments if assistant_subjects.attachment_subject(store,uid,item,modules) in allowed]
                        context['excluded_reference_count']=len(attachments)-len(kept)
                        attachments=kept
                    if attachments:
                        direct_evidence,personal=await assistant_hub.attachment_context(store,uid,attachments,question)
                        if allowed: direct_evidence=[item for item in direct_evidence if modules.get(item.get('document_id')) in allowed]
                        context.update(learning_attachments=attachments,learning_context=personal,
                                       mode='materials' if direct_evidence else context['mode'],reading_scope='learning_attachments')
                        source_keys=[item['id'] if item['kind']=='history' else 'q:'+item['id'] for item in attachments if item['kind'] in ('history','question')]
                        context['linked_learning_tasks']=[assistant_hub.task_context(store,uid,key) for key in source_keys[:3]]
                        if not direct_evidence: direct_evidence=None
                    if allowed:
                        scoped_history=[h for h in history_snapshot if (not getattr(h,'subject',None) or h.subject in allowed) and (context.get('cross_subject') or not h.cross_subject)]
                    else: scoped_history=history_snapshot
            else: scoped_history=history_snapshot
            if context.get('learning_review'):
                context['mode']='exchange';direct_evidence=None
            with SessionLocal() as event_store:
                context['learning_events']=learning_events.relevant(event_store,uid,retrieval_question,context.get('subject',''))
            if context['learning_events']:
                if performance.enabled('overlap_memory'):event_job=asyncio.create_task(learning_events.recall(uid,retrieval_question,context['learning_events']))
                else:context['event_memory']=await learning_events.recall(uid,retrieval_question,context['learning_events'])
            if context['mode']=='materials':
                with SessionLocal() as store:
                    if direct_evidence is not None:
                        selected = direct_evidence
                        trace = {'engine': 'reader_position', 'scope': context['reading_scope']}
                        if context['kind']=='reading' and payload.get('reading_related') is True:
                            anchor_doc=store.get(Document,context['document_id'])
                            started_related=time.monotonic()
                            related,related_trace=await reading.related_evidence(store,uid,anchor_doc,page,
                                selected,question,history_snapshot,json_model,
                                notes=(context.get('note_review') or {}).get('text',''))
                            selected=[*selected,*related]
                            context['reading_related']={'status':related_trace['status'],'count':len(related)}
                            trace.update(engine='reader_anchored_course803',related=related_trace,
                                anchor_count=len(direct_evidence),related_ms=round((time.monotonic()-started_related)*1000))
                    else:
                        restricted_page = None if context.get('reading_scope') in ('document', 'documents') else page
                        async def fetch_query(query):
                            query_scope=context['scope']
                            named=set()
                            if context.get('chat_policy') and context.get('cross_subject') and context['kind']=='general':
                                named=assistant_subjects.mentioned(query)&set(context.get('allowed_subjects',[]))
                                if named:query_scope=[did for did in query_scope if modules.get(did) in named]
                            with SessionLocal() as query_store:
                                tier=prepared_policy.get('level') if prepared_policy else None
                                rows,query_trace=await retrieve_with_trace(query_store,uid,query,query_scope,restricted_page,
                                    **({'tier':tier} if tier=='extreme' else {}))
                                if named:query_trace={**query_trace,'query_scope_subjects':sorted(named)}
                                return rows,query_trace
                        if model_planning and prepared_plan is None:
                            await progress('analyze','正在拆解并改写问题')
                            history_for_plan=[] if context['task_plan'].get('topic_changed') else scoped_history
                            prepared_plan,context['chat_policy']=await learning_agent.plan_question(
                                question,retrieval_question,history_for_plan,json_model)
                            prepared_policy=context['chat_policy']
                        if prepared_plan and prepared_plan['strategy']=='direct':
                            retrieval_question=prepared_plan['queries'][0]
                        policy=context.get('chat_policy')
                        from .chat_policy import DEEP_LEVELS,requires_full_check
                        deep_question=bool(policy and policy['level'] in DEEP_LEVELS)
                        selected,trace=await learning_agent.retrieve(retrieval_question,fetch_query,json_model,
                            original_question=question,teaching=context['teaching_plan'],task_types=context['task_plan']['tasks'],
                            policy=policy,bind_support=deep_question,prepared_plan=prepared_plan,
                            reduce_checks=model_planning and settings.selective_chat_checks,
                            high_risk=requires_full_check(question,context))
                        agent_plan=trace.get('agent_graph',{}).get('plan',{})
                        if agent_plan.get('learning_task') in teaching.RULES:
                            kind=agent_plan['learning_task']
                            context['teaching_plan']={**context['teaching_plan'],'type':kind,'instruction':teaching.RULES[kind]}
                        trace={**trace,'retrieval_query':retrieval_question,'task_plan':context['task_plan']}
                        from . import evidence_selection
                        selected,selection_trace=await evidence_selection.select(question,context,trace,selected)
                        trace={**trace,'context_selection':selection_trace}
                        if selection_trace['status']=='applied':
                            trace['rankings']={**trace.get('rankings',{}),'context':[e['evidence_id'] for e in selected]}
                        if trace.get('query_pipeline'):
                            from .question_types import infer
                            chosen={e['evidence_id'] for e in selected}
                            context['question_plan']={
                                'subquestions':[{'id':q['id'],'question':q['query'],'question_types':infer(q['query']),
                                                 'selected_evidence_ids':[x for x in q['evidence_ids'] if x in chosen],
                                                 **({'evidence_focus':q['evidence_focus']} if 'evidence_focus' in q else {})}
                                                for q in trace['query_pipeline'].get('subquestions',[])],
                                'coverage':trace['query_pipeline'].get('coverage',[]),'retry_rounds':trace['query_pipeline']['retry_rounds'],
                                'learning_task':agent_plan.get('learning_task'),
                                'quote_binding':trace['query_pipeline'].get('quote_binding',False),
                                'answer_outline':agent_plan.get('answer_outline',[]),
                                **({'audit_mode':'coverage_only'} if context.get('chat_policy') else {})}
                    if context.get('question_plan'):
                        checks=context['question_plan'].get('coverage',[])
                        context['evidence_sufficiency']={'checked':bool(trace.get('query_pipeline',{}).get('final_context_checked')),'sufficient':sum(x.get('sufficient') is True for x in checks),'total':len(checks),'not_sufficient_ids':[x['id'] for x in checks if x.get('sufficient') is False],'meaning':'资料充分性，不是回答已回应率或事实正确率'}
                    trace={**trace,'original_query':question,'retrieval_query':retrieval_question,'task_plan':context['task_plan']}
                    a=store.get(Message,aid);r=store.get(RequestRecord,rid)
                    a.context={**context,'citations':selected};r.evidence=selected;r.trace={**r.trace,'retrieval':trace};store.commit()
                yield event('evidence',{'citations':selected,'engine':trace['engine']})
            if context['mode']=='materials' and not selected and not file_context:
                if context.get('subject'): raise ModelUnavailable('当前'+context['subject_label']+'资料未找到相关依据。如需结合其他科目，请在问题中明确说明。')
                raise ModelUnavailable('当前范围尚无相关可检索文本。可以先阅读原件，等待 OCR 或调整问题。')
            if remote_job is not None:
                wait_ms=max(0,min(1000,int(settings.performance.get('memory_wait_ms',350))))
                jobs=[remote_job,*([event_job] if event_job is not None else [])]
                recalled=await asyncio.gather(*(performance.collect(job,wait_ms) for job in jobs))
                remote=recalled[0]
                context['learning_memory']={**context['learning_memory'],'hindsight':remote,'hindsight_connected':remote.get('connected',False)}
                if remote.get('connected'):context['learning_memory']['backend']='huiyan_local_explicit+hindsight'
                if event_job is not None:context['event_memory']=recalled[1]
            await progress('generate','正在生成回答')
            typed_questions=context.get('question_plan',{}).get('subquestions',[])
            if typed_questions:
                context['question_types']=list(dict.fromkeys(kind for item in typed_questions for kind in item.get('question_types',[])))
            from . import generation_policy
            context['expanded_answer']=bool(re.search(r'详细|详解|逐步讲|展开讲|完整推导|事无巨细',question))
            context['generation_policy']=generation_policy.select(context)
            messages=prompt_messages(question,scoped_history,selected,context,style)
            images=[*file_images,*([image_input] if image_input else [])]
            if images:
                messages[-1]['content'] = [{'type':'text','text':messages[-1]['content']},*({'type':'image_url','image_url':{'url':image}} for image in images)]
            stream = stream_model(messages, model=settings.model['vision_model']) if images else stream_model(messages)
            with model_operation('chat.'+context['kind']), generation_policy.use(context):
                async for piece in stream:
                    if await request.is_disconnected():status='interrupted';break
                    if not text:context['first_token_ms']=int((time.monotonic()-started)*1000)
                    text+=piece;yield event('delta',{'text':piece})
            if status=='complete':
                validate_citations(text,len(selected))
                if context.get('question_plan') and (not context.get('chat_policy') or context['chat_policy']['audit_answer']) and should_audit_chat(context,trace):
                    if settings.efficient_chat and context.get('combined_planning'):
                        if query_pipeline.risky_cited_claims(text,selected,focused=True):
                            await progress('answer_check','正在核对高风险表述')
                        checked=await query_pipeline.audit_focused(text,context['question_plan'],selected,json_model)
                    else:
                        await progress('answer_check','正在检查是否漏答')
                        checked=await query_pipeline.audit_answer(question,text,{**context['question_plan'],'verify_facts':True},selected,json_model)
                    addition=checked.pop('addition','');context['answer_coverage']=checked
                    if addition:
                        piece='\n\n'+addition;text+=piece;yield event('delta',{'text':piece})
        except asyncio.CancelledError:status='interrupted'
        except Exception as exc:
            context['model_error_code']=getattr(exc,'code','generation_failed')
            if isinstance(getattr(exc,'diagnostics',None),dict):context['failure_diagnostics']=exc.diagnostics
            status='error';text=text or '本次未能完成回答。';yield event('error',{'message':str(exc) if isinstance(exc,ModelUnavailable) else '生成失败，请稍后重试，草稿已保留。'})
        finally:
            if 'measurements' in locals():
                context['model_calls']=measurements
                call_measurements.reset(measurement_token)
            if 'capture_token' in locals():
                context['prompt_snapshots']=prompt_snapshots
                request_snapshots.reset(capture_token)
            if 'performance_token' in locals():performance.variant.reset(performance_token)
            for pending_job in [locals().get('remote_job'),locals().get('event_job')]:
                if pending_job is not None and not pending_job.done():pending_job.add_done_callback(lambda t:None if t.cancelled() else t.exception())
            with SessionLocal() as store:
                a=store.get(Message,aid);r=store.get(RequestRecord,rid)
                a.content=text;a.status=status;a.context={**context,'citations':a.context.get('citations',[])};r.trace={**r.trace,'context':context};r.status=status;r.elapsed_ms=int((time.monotonic()-started)*1000)
                learning_task.complete(store,uid,'c:'+cid,question,text,{**context,'citations':a.context.get('citations',[])},status,aid)
                event_record=None
                if status=='complete' and (a.context.get('citations') or context.get('subject') or context.get('note_review')) and not context.get('learning_review'):
                    event_record=learning_events.record(store,uid,aid,'note_'+context['note_review']['action'] if context.get('note_review') else 'learning_dialogue',
                        question,{**context,'citations':a.context.get('citations',[])},answer=text,origin_record='c:'+cid)
                if status=='error' and isinstance(r.trace.get('retrieval'),dict) and r.trace['retrieval'].get('engine')=='pending':r.trace={**r.trace,'retrieval':{'engine':'failed','reason':'retrieval_did_not_complete'}}
                store.commit()
                if event_record and not event_record.get('evaluation_only'):learning_events.schedule(uid,event_record['id'])
            busy.discard(cid)
        yield event('done',{'status':status})
    from .streaming import heartbeat
    return StreamingResponse(heartbeat(generate()), media_type='text/event-stream',
                             headers={'X-Accel-Buffering': 'no', 'Content-Encoding': 'identity',
                                      'Cache-Control': 'no-cache, no-transform'})

@app.post('/api/messages/{mid}/feedback')
def feedback(mid:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    m=db.get(Message,mid)
    if not m:raise HTTPException(404,'回答不存在')
    owner_conv(db,user.id,m.conversation_id)
    if payload.get('kind') not in {'helpful','irrelevant','unclear','incorrect','citation','verbose','other'}:raise HTTPException(422,'反馈类型无效')
    row=Feedback(user_id=user.id,message_id=mid,kind=payload['kind'],comment=str(payload.get('comment',''))[:1500]);db.add(row);db.flush()
    ev=learning_events.record(db,user.id,row.id,'user_feedback',str(payload.get('comment') or payload['kind']),m.context,
        result={'feedback_kind':payload['kind'],'meaning':'用户对回答的反馈，不是知识掌握判定'},origin_record='c:'+m.conversation_id)
    db.commit();learning_events.schedule(user.id,ev['id']);return {'saved':True}

def exercise_for(db,uid,eid):
    row=db.get(Exercise,eid)
    if not row or row.user_id!=uid:raise HTTPException(404,'练习不存在')
    return row

def visible_exercise(row):
    return {**dump(row,('snapshot',)),'scope':row.snapshot['scope'],'questions':[{k:v for k,v in q.items() if k in {'id','type','prompt','options','evidence_ids','points','origin','paper_source','ungraded','reference_pending','awaiting_options'}} for q in row.snapshot['questions']]}

def validate_questions(value,count,kinds,evidence):
    questions=value.get('questions',[]) if isinstance(value,dict) else []
    if not isinstance(questions,list) or len(questions)!=count:raise ModelUnavailable('题目数量与要求不符，未生成有效试卷')
    ids={e['evidence_id'] for e in evidence}
    for i,q in enumerate(questions):
        if not isinstance(q,dict):raise ModelUnavailable('题目结构无效')
        if q.get('type') not in kinds or not str(q.get('prompt','')).strip():raise ModelUnavailable('题目类型或题干无效')
        if not isinstance(q.get('evidence_ids'),list) or not q['evidence_ids'] or any(not isinstance(x,str) for x in q['evidence_ids']) or not set(q['evidence_ids'])<=ids:raise ModelUnavailable('题目缺少有效来源')
        if q['type'] in {'single','multiple'}:
            options=q.get('options',[]);answer=q.get('answer',[])
            if not isinstance(options,list) or not 2<=len(options)<=6 or any(not isinstance(x,str) or not x.strip() for x in options) or len({x.strip() for x in options})!=len(options):raise ModelUnavailable('选项重复或缺失')
            if not isinstance(answer,list) or not answer or any(type(a) is not int or not 0<=a<len(options) for a in answer) or len(answer)!=len(set(answer)):raise ModelUnavailable('标准答案无效')
            if q['type']=='single' and len(answer)!=1:raise ModelUnavailable('单选题正确选项数量错误')
        elif not isinstance(q.get('answer'),str) or not q['answer'].strip() or not isinstance(q.get('scoring_points'),list) or not q['scoring_points'] or any(not isinstance(x,str) or not x.strip() for x in q['scoring_points']):raise ModelUnavailable('简答题缺少参考答案或评分点')
        q['id']=str(uuid4());q['points']=10
    return questions

def validate_answers(e,answers):
    valid={q['id']:q for q in e.snapshot['questions']}
    if not isinstance(answers,dict) or set(answers)-set(valid):raise HTTPException(422,'答案包含无效题目')
    for qid,value in answers.items():
        q=valid[qid]
        if q['type'] in assessment.SUBJECTIVE:
            if not ((isinstance(value,str) and len(value)<=12000) or (isinstance(value,dict) and assessment.validate_photo(value))):
                raise HTTPException(422,'主观题答案或照片转写格式无效')
        elif not isinstance(value,list) or any(type(v) is not int or not 0<=v<len(q['options']) for v in value) or len(value)!=len(set(value)) or (q['type']=='single' and len(value)>1):
            raise HTTPException(422,'客观题答案格式无效')

original_reference_workers = set()
original_reference_locks = {}


def pending_references(questions):
    return [question for question in questions if question.get('reference_pending')]


def original_materials(db,uid):
    sections=[]
    for doc in db.scalars(select(Document).where(Document.user_id==uid,Document.status=='ready')):
        meta=course803.detail(db,doc)
        if not meta.get('archived') and meta.get('course_role') in {'lecture','book'}:
            sections.append((doc,meta))
    return sections


def pending_original_paper(payload,user,db,key):
    year=payload.get('paper_year')
    slots=practice_scope.paper_slots('original',year)
    if not slots:
        raise HTTPException(422,'该年份暂没有可作答的已录入题目')
    snapshot={
        'scope':{'mode':'original','paper_year':year,'grading_level':'标准','outline':practice_scope.outline()},
        'questions':[practice_scope.original_question(slot) for slot in slots],
        'evidence':[],'config_version':VERSION,
    }
    reuse_original_references(db,user.id,snapshot)
    row=Exercise(user_id=user.id,request_key=key,snapshot=snapshot,draft={},hints={},created=stamp())
    record=RequestRecord(user_id=user.id,source='exercise_generation',
                         question=f'{year} 年真题练习 · {len(slots)} 题',
                         status='complete',evidence=[],created=stamp(),
                         trace={'mode':'original','stage':'试卷开放','reused':len(slots)-len(pending_references(snapshot['questions']))})
    db.add_all([row,record])
    db.commit()
    return visible_exercise(row)


def reuse_original_references(db,uid,snapshot,exclude=None):
    pending=pending_references(snapshot['questions'])
    if not pending:
        return
    versions={doc.id:doc.version for doc,_ in original_materials(db,uid)}
    candidates={}
    rows=db.scalars(select(Exercise).where(Exercise.user_id==uid,
        Exercise.snapshot['scope']['mode'].as_string()=='original',
        Exercise.snapshot['scope']['paper_year'].as_integer()==snapshot['scope']['paper_year'])
        .order_by(Exercise.created.desc()).limit(20))
    for row in rows:
        if row.id==exclude:
            continue
        cited={item['evidence_id']:item for item in row.snapshot['evidence']
               if versions.get(item['document_id'])==item['version']}
        for question in row.snapshot['questions']:
            ids=question['evidence_ids']
            if question.get('reference_pending') or question.get('ungraded') or not ids or not set(ids)<=cited.keys():
                continue
            if question['type'] in assessment.SUBJECTIVE and question.get('scoring_scope_version') != scoring_scope.VERSION:
                continue
            cache_key=(question['prompt'],question['type'],question['points'],question.get('paper_source'))
            candidates.setdefault(cache_key,[]).append((question,[cited[eid] for eid in ids]))
    for question in pending:
        slot=question['original_slot']
        cache_key=(slot['prompt'],slot['kind'],slot['points'],slot['source'])
        for answer,evidence in candidates.get(cache_key,[]):
            if slot['options'] is not None and slot['options']!=answer.get('options'):
                continue
            if slot['options'] is None and slot['kind']=='single' and answer.get('origin')!='AI补全':
                continue
            merge_original_reference(snapshot,question['id'],practice_scope.reviewed_original_reference(answer),evidence)
            break


def merge_original_reference(snapshot,qid,answer,evidence):
    snapshot['questions']=[
        {**answer,'id':qid,'reference_pending':False,'awaiting_options':False}
        if q['id']==qid else q for q in snapshot['questions']
    ]
    combined={item['evidence_id']:item for item in snapshot['evidence']}
    combined.update((item['evidence_id'],item) for item in evidence)
    snapshot['evidence']=list(combined.values())


@model_task('original_reference')
async def resolve_original_reference(uid,question,index):
    slot=question['original_slot']
    correction=''
    for attempt in range(3):
        try:
            with SessionLocal() as db:
                items=original_materials(db,uid)
                sections=[(doc,1,meta['page_count']) for doc,meta in items
                          if not slot['module'] or meta['course_module']==slot['module']]
                if not sections:
                    sections=[(doc,1,meta['page_count']) for doc,meta in items]
                window=practice_scope.ranked_evidence(db,sections,slot.get('topic') or slot['prompt'],index+attempt)
                if slot['prompt']=='网络分析定义和方法' and slot['source']=='2025.docx':
                    network=practice_scope.network_analysis_evidence(db,sections)
                    if network:
                        answer=practice_scope.reviewed_original_reference({
                            **question,'origin':slot['origin'],'evidence_ids':[item['evidence_id'] for item in network]})
                        return answer,network
            async with asyncio.timeout(45):
                raw=await practice_scope.prepare_original(json_model,slot,window,correction)
                answer=validate_questions(raw,1,[slot['kind']],window)[0]
                answer.update(points=slot['points'],origin=slot['origin'],paper_source=slot['source'])
                if answer['type'] in assessment.SUBJECTIVE:
                    points=list(dict.fromkeys(point.strip() for point in answer['scoring_points']))
                    minimum=2 if answer['type']=='essay' else 1
                    if not minimum<=len(points)<=8:
                        raise ModelUnavailable('评分点数量不符合题型要求')
                    answer['scoring_points']=points
                    answer['rubric']=assessment.rubric(answer,fixed_essay_weights=False)
                answer=practice_scope.reviewed_original_reference(answer)
                ok,issues=await course803.verify_chapter_questions(json_model,[answer],window,[],original=True)
                if not ok:
                    raise ModelUnavailable(' '.join(issues) or '参考答案未通过资料核验')
            return answer,[item for item in window if item['evidence_id'] in answer['evidence_ids']]
        except HTTPException as exc:
            if exc.status_code!=409:
                raise
            break
        except (ModelUnavailable,TimeoutError) as exc:
            correction=str(exc)[:320]
    return practice_scope.ungraded_original(slot),[]


async def prepare_original_references(eid,uid):
    try:
        async with original_reference_locks.setdefault(uid,asyncio.Lock()):
            with SessionLocal() as db:
                row=exercise_for(db,uid,eid)
                snapshot={**row.snapshot}
                reuse_original_references(db,uid,snapshot,exclude=eid)
                row.snapshot={**snapshot}
                db.commit()
                pending=sorted(enumerate(snapshot['questions']),key=lambda item:not item[1].get('awaiting_options'))
                pending=[(index,q) for index,q in pending if q.get('reference_pending')]
            # Complete at most three model requests concurrently for an account.
            async def prepare(index,question):
                try:
                    answer,evidence=await resolve_original_reference(uid,question,index)
                except (RuntimeError,ValueError,TypeError,OSError):
                    logging.getLogger(__name__).exception('Failed to prepare original question %s',question['id'])
                    answer,evidence=practice_scope.ungraded_original(question['original_slot']),[]
                with SessionLocal() as db:
                    row=exercise_for(db,uid,eid)
                    snapshot={**row.snapshot}
                    merge_original_reference(snapshot,question['id'],answer,evidence)
                    row.snapshot={**snapshot}
                    db.commit()

            for start in range(0,len(pending),3):
                await asyncio.gather(*(prepare(index,q) for index,q in pending[start:start+3]),)
    finally:
        original_reference_workers.discard(eid)


def queue_original_references(background,view,uid):
    eid=view['id']
    if eid not in original_reference_workers and pending_references(view['questions']):
        original_reference_workers.add(eid)
        background.add_task(prepare_original_references,eid,uid)


@app.post('/api/exercises')
async def create_exercise(payload:dict,background:BackgroundTasks,user=Depends(current_user),db:Session=Depends(get_db)):
    view=await build_exercise(payload,user,db)
    queue_original_references(background,view,user.id)
    return view


exercise_jobs = {}


@app.post('/api/exercise-jobs', status_code=202)
async def start_exercise_job(payload: dict, background: BackgroundTasks, user=Depends(current_user)):
    key = payload.get('request_key')
    if not isinstance(key, str) or not 1 <= len(key) <= 64:
        raise HTTPException(422, '缺少请求标识')
    uid = user.id
    for entry, job in list(exercise_jobs.items()):
        if job.get('expires', float('inf')) < time.monotonic():
            del exercise_jobs[entry]
    entry = (uid, key)
    if exercise_jobs.get(entry, {}).get('status') == 'failed':
        del exercise_jobs[entry]
    if entry not in exercise_jobs:
        if any(owner == uid and job['status'] == 'running' for (owner, _), job in exercise_jobs.items()):
            raise HTTPException(409, '已有试卷正在生成')
        job = exercise_jobs[entry] = {'status':'running','completed':0}
        background.add_task(run_exercise_job, payload, uid, job)
    return {'request_key':key}


async def run_exercise_job(payload, uid, job):
    try:
        with SessionLocal() as db:
            user = db.get(User, uid)
            if not user:
                raise HTTPException(404, '账号不存在')
            async with asyncio.timeout(600):
                job['exercise'] = await build_exercise(payload, user, db, job)
        job['status'] = 'complete'
    except HTTPException as exc:
        job.update(status='failed', error=exc.detail)
    except TimeoutError:
        job.update(status='failed', error='本次测验生成超过等待时间，请减少题量后重试。')
    except Exception:
        job.update(status='failed', error='测验生成暂不可用，请重试。')
    finally:
        job['expires'] = time.monotonic()+900
    view=job.get('exercise')
    if view and view['id'] not in original_reference_workers and pending_references(view['questions']):
        original_reference_workers.add(view['id'])
        await prepare_original_references(view['id'],uid)


@app.get('/api/exercise-jobs/{key}')
async def exercise_job(key: str, user=Depends(current_user)):
    job = exercise_jobs.get((user.id,key))
    if job is None:
        raise HTTPException(404,'生成任务已过期或服务已重启，请重新生成。')
    return {k:v for k,v in job.items() if k!='expires'}


@app.get('/api/practice/catalog')
def practice_catalog(user=Depends(current_user),db:Session=Depends(get_db)):
    books={}
    for doc,task in document_catalog(db,user.id,ready_only=True):
        meta=task.detail if task else {}
        if meta.get('course_role')=='book' and not meta.get('archived'):
            books[doc.id]=practice_scope.book_chapters(doc,meta['page_count'])
    years=[]
    for row in course803.bank()['years']:
        count=len(practice_scope.paper_slots('original',row['year']))
        if count:
            years.append({**row,'count':count})
    return {'books':books,'years':years,'simulation_year':practice_scope.RECENT_YEAR,'outline':practice_scope.outline()}


@model_task('exercise_generation')
async def build_exercise(payload,user,db,progress=None):
    key=str(payload.get('request_key',''))[:64]
    if not key:raise HTTPException(422,'缺少请求标识')
    old=db.scalar(select(Exercise).where(Exercise.user_id==user.id,Exercise.request_key==key))
    if old:return visible_exercise(old)
    mode=payload.get('practice_mode','custom')
    ranges=None
    if mode not in ('custom','original','simulation'):
        raise HTTPException(422,'练习模式无效')
    if mode=='original':
        return pending_original_paper(payload,user,db,key)
    slots=[]
    style_profile={}
    if mode=='simulation':
        from . import exam_style
        requested_year=payload.get('style_year')
        if requested_year is not None and (type(requested_year) is not int or not 2000<=requested_year<=2100):
            raise HTTPException(422,'真题风格年份无效')
        year=practice_scope.RECENT_YEAR
        style_profile,style_trace=await exam_style.simulation_profile(db,user.id,requested_year or year)
        if requested_year is not None and not style_profile:
            raise HTTPException(409,'该年份还没有审核通过的真题风格')
        slots=practice_scope.paper_slots(mode,year)
        structure=style_profile.get('structure',[])
        if structure:
            templates={kind:[slot for slot in slots if slot['kind']==kind] for kind in {g['kind'] for g in structure}}
            slots=[{**(templates[entry['kind']][i%len(templates[entry['kind']])] if templates[entry['kind']] else {'module':'','topic':None}),
                    'kind':entry['kind'],'points':entry['points']}
                   for entry in structure for i in range(entry['count'])]
        style_trace['structure']='audited' if structure else 'existing_template'
        if not slots:
            raise HTTPException(422,'该年份暂没有可作答的已录入题目')
        section_meta=[]
        for item in db.scalars(select(Document).where(Document.user_id==user.id,Document.status=='ready')):
            detail=course803.detail(db,item)
            if detail.get('course_role') in {'lecture','book'} and not detail.get('archived'):
                section_meta.append((item,detail))
        if not section_meta:
            raise HTTPException(409,'还没有可用于真题评阅的803资料')
        sections=[(item,1,detail['page_count']) for item,detail in section_meta]
        doc=sections[0][0]
        start,end=1,sections[0][2]
        difficulty,question_focus='基础','章节重点'
        chapter,count,evidence=True,len(slots),[]
        scope={'mode':mode,'paper_year':year,'grading_level':'标准','outline':practice_scope.outline(),
               'document_id':doc.id,'start_page':start,'end_page':end,'version':doc.version,'exam_style':style_trace}
    else:
        did=payload.get('document_id')
        doc=owner_doc(db,user.id,did)
        meta=course803.detail(db,doc)
        chapter=meta.get('course_role') in {'lecture','book'}
        if meta.get('archived') or (course803.active() and not chapter):
            raise HTTPException(409,'请从 803 课件或教材选择考核章节')
        endmax=meta.get('page_count',1)
        start=bounded(payload.get('start_page',1),1,endmax)
        end=bounded(payload.get('end_page',start),start,endmax)
        count=bounded(payload.get('count',3),1,10)
        difficulty=payload.get('difficulty','基础')
        if not isinstance(difficulty,str) or difficulty not in assessment.DIFFICULTY:
            raise HTTPException(422,'练习难度无效')
        question_focus=payload.get('question_focus')
        grading_level=payload.get('grading_level')
        if question_focus is not None or grading_level is not None:
            question_focus='章节重点' if question_focus is None else question_focus
            grading_level='标准' if grading_level is None else grading_level
            if not isinstance(question_focus,str) or question_focus not in assessment.QUESTION_FOCUS:
                raise HTTPException(422,'出题方向无效')
            if not isinstance(grading_level,str) or grading_level not in assessment.GRADING_LEVEL:
                raise HTTPException(422,'练习难度无效')
        kinds=payload.get('types',['single','multiple','short'])
        if not isinstance(kinds,list) or not kinds or any(t not in (*assessment.OBJECTIVE,*assessment.SUBJECTIVE) for t in kinds):
            raise HTTPException(422,'题型无效')
        kinds=list(dict.fromkeys(kinds))
        sections=[(doc,start,end)]
        section_meta=[(doc,meta)]
        extra=payload.get('additional_document_ids',[])
        if not isinstance(extra,list) or len(extra)>9 or any(not isinstance(item,str) for item in extra):
            raise HTTPException(422,'每次最多选择十份资料')
        if not chapter and any(kind in ('definition','essay') for kind in kinds):
            raise HTTPException(422,'新增题型请选择 803 资料')
        if extra and not chapter:
            raise HTTPException(422,'多章节练习仅适用于 803 资料')
        for selected in dict.fromkeys(extra):
            if selected==did:
                continue
            other=owner_doc(db,user.id,selected)
            other_meta=course803.detail(db,other)
            if other_meta.get('archived') or other_meta.get('course_role') not in {'lecture','book'}:
                raise HTTPException(422,'请选择可用的 803 课件或教材')
            sections.append((other,1,other_meta['page_count']))
            section_meta.append((other,other_meta))
        ranges=payload.get('material_ranges')
        if ranges is not None:
            if not isinstance(ranges,list) or not 1<=len(ranges)<=practice_scope.LIMIT:
                raise HTTPException(422,'请选择1至10项资料')
            sections,section_meta=[],[]
            for item in ranges:
                if not isinstance(item,dict) or not isinstance(item.get('document_id'),str):
                    raise HTTPException(422,'资料范围无效')
                material=owner_doc(db,user.id,item['document_id'])
                detail=course803.detail(db,material)
                if detail.get('archived') or detail.get('course_role') not in {'lecture','book'}:
                    raise HTTPException(422,'请选择可用的803课件或教材')
                lo=bounded(item.get('start_page'),1,detail['page_count'])
                hi=bounded(item.get('end_page'),lo,detail['page_count'])
                sections.append((material,lo,hi))
                section_meta.append((material,detail))
            doc,start,end=sections[0]
            meta=section_meta[0][1]
            if question_focus=='单科考核' and len({item['course_module'] for _,item in section_meta})!=1:
                raise HTTPException(422,'单科考核请选择同一科目下的资料')
        evidence=course803.chapter_evidence(db,sections) if ranges is None else []
        scope={'document_id':did,'version':doc.version,'start_page':start,'end_page':end}
        if question_focus is not None:
            scope.update(question_focus=question_focus,grading_level=grading_level)
        else:
            scope['difficulty']=difficulty
        if chapter:
            scope['mode']='course803'
            scope['module']=meta['course_module']
            scope['sections']=[{'document_id':d.id,'title':d.title,'start_page':lo,'end_page':hi} for d,lo,hi in sections]
    created=stamp()
    trace={'version':VERSION,'stage':'生成','mode':scope.get('mode','legacy'),'request_key':key}
    label=f'{year} 年仿真卷' if slots else f'{doc.title} 页 {start}–{end}'
    record=RequestRecord(user_id=user.id,source='exercise_generation',question=f'{label} · {count} 题',
                         status='streaming',evidence=evidence,trace=trace,created=created)
    db.add(record);db.commit()
    try:
        if chapter:
            preferences=course803.remember_preferences(db,user.id,[meta['course_module'] for _,meta in section_meta])
            db.commit()
            questions=[]
            sample_ids=set()
            for index in range(count):
                slot=slots[index] if slots else None
                kind=slot['kind'] if slot else kinds[index%len(kinds)]
                audited_style=exam_style.style_for(style_profile,kind) if style_profile else {}
                focus=question_focus
                if focus=='重点与细节' and count>1:
                    focus=('章节重点','知识细节')[index%2]
                correction=''
                rejected_draft=None
                attempts=4 if mode=='simulation' else 3
                trace.update(question_number=index+1,question_type=kind)
                for attempt in range(1,attempts+1):
                    trace.update(stage='生成',attempt=attempt)
                    if progress is not None:
                        progress.update(completed=index, total=count, question=index+1, attempt=attempt)
                    question=None
                    try:
                        selected_meta=[(d,m) for d,m in section_meta if not slot or not slot['module'] or m['course_module']==slot['module']]
                        if slots or ranges is not None:
                            doc_ids={d.id for d,_ in selected_meta}
                            selected_sections=[(d,lo,hi) for d,lo,hi in sections if d.id in doc_ids]
                            topic=(slot.get('topic') or slot.get('prompt')) if slot else None
                            if mode=='simulation' and attempt>=3:
                                topic=None
                            window=practice_scope.ranked_evidence(db,selected_sections,topic,index+attempt-1)
                        else:
                            window=course803.evidence_window(evidence,index+attempt-1,kind) if attempt!=2 else evidence
                        if rejected_draft:
                            seen_ids={item['evidence_id'] for item in window}
                            window=[*window,*(item for item in rejected_sources if item['evidence_id'] not in seen_ids)]
                        raw,samples,original_prompts=await course803.generate_chapter_questions(
                            json_model,window,selected_meta,[kind],difficulty,1,preferences,
                            slot=index+1,avoid=[q['prompt'] for q in questions],correction=correction,question_focus=focus,
                            simulation={**scope['outline'],'topic':topic,'module':slot['module']} if mode=='simulation' else None,
                            **({'style_profile':audited_style} if audited_style else {}),
                            **({'rejected_draft':rejected_draft} if rejected_draft else {}))
                        sample_ids.update(samples)
                        trace['sample_ids']=sorted(sample_ids)
                        trace['stage']='结构校验'
                        question=validate_questions(raw,1,[kind],window)[0]
                        if slot:
                            question['points']=slot['points']
                            question['course_module']=slot['module'] or 'general'
                        if kind=='multiple' and len(set(question['answer']))<2:
                            raise ModelUnavailable('多选题需要至少两个正确选项。')
                        if kind in assessment.SUBJECTIVE:
                            points=list(dict.fromkeys(p.strip() for p in question['scoring_points']))
                            if not (2<=len(points)<=6 if kind=='essay' else 1<=len(points)<=8):
                                raise ModelUnavailable('评分点数量不符合题型要求。')
                            question['scoring_points']=points
                            question['rubric']=assessment.rubric(question, fixed_essay_weights=False)
                        trace['stage']='证据审题'
                        ok,issues=await course803.verify_chapter_questions(
                            json_model,[question],window,original_prompts,sample_ids=samples,
                            **({'accepted_prompts':[q['prompt'] for q in questions]} if questions else {}),
                            **({'style_profile':audited_style} if audited_style else {}))
                        if not ok:
                            trace['review_issues']=issues
                            raise ModelUnavailable('题目未通过证据审查。'+(' '.join(issues)[:250] if issues else ''))
                    except ModelUnavailable as exc:
                        retryable=isinstance(exc,(ModelOutputLimit,ModelFormatError)) or trace['stage']!='生成'
                        trace.setdefault('failures',[]).append({'question':index+1,'attempt':attempt,
                                                                'stage':trace['stage'],'type':kind,'reason':str(exc)[:300]})
                        if attempt==attempts or not retryable:
                            raise
                        correction=str(exc)[:320]
                        if question and trace['stage']=='证据审题' and not correction.startswith(('题干与原题','论述题须')):
                            rejected_draft={k:question[k] for k in ('type','prompt','options','answer','explanation','scoring_points','evidence_ids') if k in question}
                            rejected_sources=[item for item in window if item['evidence_id'] in question['evidence_ids']]
                        continue
                    questions.append(question)
                    if slots or ranges is not None:
                        available={item['evidence_id'] for item in evidence}
                        evidence.extend(item for item in window if item['evidence_id'] not in available)
                    break
            if progress is not None:
                progress['completed']=count
        else:
            raw=await json_model('你是严谨的考研练习编写者，只按证据出题。'+assessment.QUESTION_FOCUS.get(question_focus,assessment.DIFFICULTY[difficulty][0])+'返回 {"questions":[{"type":"single|multiple|short","prompt":"题干","options":["选项"],"answer":[0],"explanation":"解析","scoring_points":["评分点"],"evidence_ids":["证据ID"]}]}。简答的 answer 为字符串，客观题 answer 为从0开始的选项索引数组。',{'count':count,'types':kinds,**({'question_focus':question_focus} if question_focus else {'difficulty':difficulty}),'evidence':evidence})
        if not chapter:
            trace['stage']='结构校验'
            questions=validate_questions(raw,count,kinds,evidence)
            written=[q for q in questions if q['type'] in assessment.SUBJECTIVE]
            if written:
                trace['stage']='评分范围审题'
                ok,issues=await course803.verify_chapter_questions(json_model,written,evidence,[],original=True)
                if not ok:
                    raise ModelUnavailable(' '.join(issues) or '评分点未通过范围核验')
    except (Exception, asyncio.CancelledError) as exc:
        message='测验生成已中断。' if isinstance(exc,asyncio.CancelledError) else str(exc) if isinstance(exc,ModelUnavailable) else '出题失败，未展示无效试卷'
        if chapter and trace.get('question_number'):
            message=f"第 {trace['question_number']} 题 · {trace['stage']}失败：{message}"
        record.status='error';record.trace={**trace,'error':message[:380]};db.commit()
        if isinstance(exc,asyncio.CancelledError):
            raise
        raise HTTPException(503,message)
    row=Exercise(user_id=user.id,request_key=key,snapshot={'questions':questions,'evidence':evidence,'scope':scope,'config_version':VERSION},draft={},hints={},created=created)
    record.evidence=evidence;record.status='complete';record.trace={**trace,'stage':'发布'};db.add(row);db.commit()
    return visible_exercise(row)


@app.get('/api/exercises')
def exercises(user=Depends(current_user),db:Session=Depends(get_db)):
    return [{'id':e.id,'created':e.created,'scope':e.snapshot['scope'],'question_count':len(e.snapshot['questions'])} for e in db.scalars(select(Exercise).where(Exercise.user_id==user.id).order_by(Exercise.created.desc()))]

@app.get('/api/exercises/{eid}')
async def exercise(eid:str,background:BackgroundTasks,user=Depends(current_user),db:Session=Depends(get_db)):
    e=exercise_for(db,user.id,eid)
    view=visible_exercise(e)
    queue_original_references(background,view,user.id)
    return {**view,'submissions':[dump(s) for s in db.scalars(select(Submission).where(Submission.exercise_id==eid,Submission.user_id==user.id).order_by(Submission.created.desc()))]}

@app.put('/api/exercises/{eid}/draft')
def draft(eid:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    e=exercise_for(db,user.id,eid);validate_answers(e,payload)
    e.draft=payload;db.commit();return {'saved':True}

@app.post('/api/exercises/{eid}/questions/{qid}/photo')
@model_task('answer_photo')
async def answer_photo(eid: str, qid: str, file: UploadFile=File(...), user=Depends(current_user), db:Session=Depends(get_db)):
    exercise=exercise_for(db,user.id,eid)
    if not any(q['id']==qid and q['type'] in assessment.SUBJECTIVE for q in exercise.snapshot['questions']):
        raise HTTPException(404,'主观题不存在')
    raw=await file.read(12*1024*1024+1)
    if len(raw)>12*1024*1024:
        raise HTTPException(413,'照片不能超过 12 MB')
    db.rollback()
    return await assessment.transcribe(raw,json_model,home.mixed_photo_text)


@model_task('submission_grading')
async def grade_submission(db,e,s, *, full_regrade=False):
    snapshot=e.snapshot
    scope=snapshot.get('scope',{})
    difficulty=scope.get('difficulty')
    grading_level=scope.get('grading_level')
    all_evidence=snapshot['evidence']
    prior={} if full_regrade else {item['question_id']:item for item in s.result.get('items',[])}
    answers=s.answers
    slots={slot['prompt']:slot for slot in practice_scope.paper_slots('original',scope.get('paper_year'))} if scope.get('mode')=='original' else {}
    gate=asyncio.Semaphore(4)

    async def model(system,payload):
        async with gate:
            return await json_model(system,payload)

    async def score_text(q,answer,citations,force=False,scoped=False):
        if assessment.blank(answer):
            return {'score':0,'correct':False,'feedback':'本题未作答。'}
        if q.get('rubric'):
            for _ in range(3):
                graded=await assessment.score_points(model,q,answer,citations,difficulty,grading_level=grading_level)
                if graded.get('score') is not None and not graded.get('needs_review'):
                    return graded
            return {'score':None,'needs_review':True,'feedback':'本题逐项评阅未完成，可重试。'}
        attempts=[]
        if not force and 'rubric' in q:
            initial=await assessment.score_points(model,q,answer,citations,difficulty,grading_level=grading_level)
            if initial.get('score') is not None and not initial.get('needs_review'):
                return initial
            if initial.get('score') is not None:
                attempts.append(initial)
            retry_count=2
        else:
            retry_count=3
        direct=await asyncio.gather(*(assessment.direct_grade(model,q,answer,citations,difficulty,grading_level)
                                      for _ in range(retry_count)))
        attempts.extend(item for item in direct if item is not None)
        if not attempts:
            return {'score':None,'needs_review':True,'feedback':'DeepSeek 未返回有效分数，可重试评阅。'}
        best=max(attempts,key=lambda item:(item['score'],not item.get('needs_review')))
        return {**best,'needs_review':False,'correct':best['score']>=q['points']*.6,
                'grading_attempt_scores':[item['score'] for item in attempts]}

    async def grade_question(q):
        old=prior.get(q['id'])
        if old and old.get('score') is not None and not old.get('needs_review'):
            return old
        answer=answers.get(q['id'],'' if q['type'] in assessment.SUBJECTIVE else [])
        citations=[item for item in all_evidence if item['evidence_id'] in q['evidence_ids']]
        scoped=(q.get('scoring_scope_version') == scoring_scope.VERSION or q['type']=='definition'
                or any(scoring_scope.demand(q['prompt'])))
        if q['type'] in assessment.SUBJECTIVE and scoped and not assessment.blank(answer) and q.get('scoring_scope_version') != scoring_scope.VERSION:
            approved=False
            if citations and q.get('scoring_points'):
                try:
                    approved,_=await course803.verify_chapter_questions(model,[q],citations,[],original=True)
                except (ModelUnavailable,TimeoutError):
                    pass
            if not approved:
                return {'question_id':q['id'],'student_answer':assessment.version_text(answer),
                        'score':None,'correct':False,'needs_review':True,'citations':citations,
                        'feedback':'本题评分点未通过题干范围核验，已保留作答，暂未计分。'}
        if q.get('ungraded') and not citations and not assessment.blank(answer):
            slot=slots.get(q['prompt'],{})
            materials=original_materials(db,e.user_id)
            sections=[(doc,1,meta['page_count']) for doc,meta in materials
                      if not slot.get('module') or meta['course_module']==slot['module']]
            if sections:
                try:
                    citations=practice_scope.ranked_evidence(db,sections,slot.get('topic') or q['prompt'],0)
                except HTTPException:
                    pass
        force=bool(q.get('ungraded') or old and old.get('needs_review'))
        if scoped and q.get('scoring_points') and not q.get('rubric'):
            q={**q,'rubric':assessment.rubric(q, fixed_essay_weights=False)}
        if q['type'] in assessment.OBJECTIVE and not q.get('ungraded'):
            correct=isinstance(answer,list) and set(answer)==set(q['answer'])
            result={'score':q['points'] if correct else 0,'correct':correct,'feedback':'按标准选项匹配计分。'}
        elif isinstance(answer,dict):
            raw=await score_text(q,answer['raw'],citations,force,scoped)
            corrected=raw if answer['raw']==answer['corrected'] else await score_text(q,answer['corrected'],citations,force,scoped)
            variants={'raw':raw,'corrected':corrected}
            result={**variants[answer['active']],'versions':variants}
        else:
            result=await score_text(q,answer,citations,force,scoped)
        return {'question_id':q['id'],'student_answer':assessment.version_text(answer),
                'photo_answer':answer if isinstance(answer,dict) else None,**result,
                'reference_answer':q['answer'],'explanation':q.get('explanation',''),
                'scoring_points':q.get('scoring_points',[]),'citations':citations}

    results=await asyncio.gather(*(grade_question(q) for q in snapshot['questions']))
    incomplete=any(item['score'] is None for item in results)
    if full_regrade and incomplete:
        unresolved=[index for index,item in enumerate(results,1) if item['score'] is None]
        raise ModelUnavailable(f'整卷重评未完成，待复评题号：{unresolved}')
    s.result={'items':results,'total':None if incomplete else round(sum(item['score'] for item in results),1),
              'max_score':sum(q['points'] for q in snapshot['questions']),
              'grading_note':'需要复评的题采用 DeepSeek 返回的最高有效分。' if not incomplete else
              '部分题未取得有效分数，已保留作答，可重试评阅。','hints':e.hints}
    s.status='needs_review' if incomplete else 'graded'
    event_ids=[]
    for item in results:
        if item.get('score') is None:continue
        q=next(q for q in snapshot['questions'] if q['id']==item['question_id'])
        event=learning_events.record(db,e.user_id,s.id+':'+q['id'],'grading_result',q['prompt'],
            {'subject':q.get('course_module') or scope.get('module',''),'citations':item.get('citations',[]),
             'origin_href':'/practice?exercise='+e.id+'&ts='+s.id+'&tq='+q['id']},
            result={'score':item['score'],'max_score':q['points'],'student_answer':str(item.get('student_answer',''))[:1800],
                    'points':[{k:p.get(k) for k in ('point','status','earned','weight')} for p in item.get('points',[])]},origin_record='q:'+s.id+':'+q['id'])
        event_ids.append(event['id'])
    db.commit()
    for eid in event_ids:learning_events.schedule(e.user_id,eid)
    return dump(s)


grading_workers=set()


async def run_grading(sid,uid):
    try:
        with SessionLocal() as db:
            submission=db.get(Submission,sid)
            if submission and submission.user_id==uid:
                await grade_submission(db,exercise_for(db,uid,submission.exercise_id),submission)
    except Exception:
        logging.getLogger(__name__).exception('Failed to grade submission %s',sid)
        with SessionLocal() as db:
            submission=db.get(Submission,sid)
            if submission and submission.status=='grading':
                submission.status='needs_review'
                submission.result={**submission.result,'grading_note':'本次评阅未完成，可重试评阅。'}
                db.commit()
    finally:
        grading_workers.discard(sid)


def queue_grading(submission,background):
    if submission.id not in grading_workers:
        grading_workers.add(submission.id)
        background.add_task(run_grading,submission.id,submission.user_id)
    return dump(submission)


@app.get('/api/submissions/{sid}')
async def submission_status(sid:str,background:BackgroundTasks,user=Depends(current_user),db:Session=Depends(get_db)):
    submission=db.get(Submission,sid)
    if not submission or submission.user_id!=user.id:
        raise HTTPException(404,'提交不存在')
    return queue_grading(submission,background) if submission.status=='grading' else dump(submission)


@app.post('/api/exercises/{eid}/submissions')
async def submit(eid:str,payload:dict,background:BackgroundTasks,user=Depends(current_user),db:Session=Depends(get_db)):
    e=exercise_for(db,user.id,eid);key=str(payload.get('request_key',''))[:64]
    if not key:raise HTTPException(422,'缺少提交标识')
    old=db.scalar(select(Submission).where(Submission.exercise_id==eid,Submission.request_key==key))
    if old:
        return queue_grading(old,background) if payload.get('defer') and old.status=='grading' else dump(old)
    if pending_references(e.snapshot['questions']):
        raise HTTPException(409,'参考答案仍在准备，草稿已保留。准备完成后可以提交。')
    answers=payload.get('answers',{});valid={q['id'] for q in e.snapshot['questions']}
    validate_answers(e,answers)
    if any(assessment.blank(answers.get(q)) for q in valid) and not payload.get('confirm_blank'):raise HTTPException(409,'存在未答题，请确认后提交')
    s=Submission(user_id=user.id,exercise_id=eid,request_key=key,answers=answers,result={},created=stamp());db.add(s);db.commit()
    if payload.get('defer'):
        return queue_grading(s,background)
    return await grade_submission(db,e,s)

@app.post('/api/submissions/{sid}/retry')
async def retry_grade(sid:str,background:BackgroundTasks,payload:dict|None=None,user=Depends(current_user),db:Session=Depends(get_db)):
    s=db.get(Submission,sid)
    if not s or s.user_id!=user.id:raise HTTPException(404,'提交不存在')
    if s.status=='graded' or sid in grading_workers:
        return dump(s)
    if (payload or {}).get('defer'):
        s.status='grading'
        db.commit()
        return queue_grading(s,background)
    e=exercise_for(db,user.id,s.exercise_id)
    return await grade_submission(db,e,s)

@app.get('/api/submissions/{sid}/questions/{qid}/discussion')
def question_discussion(sid: str, qid: str, user=Depends(current_user), db: Session=Depends(get_db)):
    exercise, question, _, turns = question_tutoring.thread(db, user.id, sid, qid)
    return {'exercise_id': exercise.id, 'prompt': question['prompt'],'learning_task':learning_task.load(db,user.id,'q:'+sid+':'+qid),
            'turns': [dump(row, ('user_id',)) for row in reversed(list(db.scalars(turns.limit(50))))]}


@app.post('/api/submissions/{sid}/questions/{qid}/discussion')
@model_task('question_tutoring')
async def ask_about_question(sid: str, qid: str, payload: dict,
                             user=Depends(current_user), db: Session=Depends(get_db)):
    return await run_question_tutoring(sid,qid,payload,user,db)


@app.post('/api/submissions/{sid}/questions/{qid}/discussion/stream')
async def stream_question_tutoring(sid: str, qid: str, payload: dict,
                                  user=Depends(current_user), db: Session=Depends(get_db)):
    from .streaming import heartbeat
    uid=user.id
    question_tutoring.thread(db,uid,sid,qid)
    async def events():
        from types import SimpleNamespace
        queue=asyncio.Queue(maxsize=8)
        async def emit(kind,data):
            await queue.put((kind,data))
        async def generate():
            try:
                with SessionLocal() as stream_db, model_operation('question_tutoring'):
                    turn=await run_question_tutoring(sid,qid,payload,SimpleNamespace(id=uid),stream_db,emit)
                await emit('done',turn)
            except Exception as exc:
                await emit('error',{'message':str(exc.detail) if isinstance(exc,HTTPException) else '本轮辅导中断，请重试。'})
        worker=asyncio.create_task(generate())
        try:
            while True:
                kind,data=await queue.get()
                yield 'event: '+kind+'\ndata: '+json.dumps(data,ensure_ascii=False)+'\n\n'
                if kind in {'done','error'}:
                    return
        finally:
            if not worker.done():
                worker.cancel()
            await asyncio.gather(worker,return_exceptions=True)
    return StreamingResponse(heartbeat(events()),media_type='text/event-stream',
        headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})


async def run_question_tutoring(sid,qid,payload,user,db,emit=None):
    thread_key = (user.id, 'q', sid, qid)
    if thread_key in busy: raise HTTPException(409, '此对话仍在生成')
    busy.add(thread_key)
    began=time.monotonic()
    first_ms=None
    try:
        if emit:await emit('progress',{'label':'正在读取本题'})
        exercise, question, graded, turns = question_tutoring.thread(db, user.id, sid, qid)
        message = payload.get('message')
        if not isinstance(message, str) or not message.strip() or len(message) > 2000:
            raise HTTPException(422, '请输入 1–2000 字的辅导问题')
        message = message.strip()
        history = [{'question': row.question, 'answer': row.answer[:1800]}
                   for row in reversed(list(db.scalars(turns.limit(4))))]
        files,images=prompt_files.resolve(db,user.id,payload.get('prompt_files',[]))
        query = f"{message[:530]} {question['prompt'][:350]}"
        if emit:await emit('progress',{'label':'正在准备题目依据'})
        evidence_started=time.monotonic()
        evidence, selection = await question_tutoring.evidence_for(db, user.id, exercise, graded, payload, query)
        evidence_ms=round((time.monotonic()-evidence_started)*1000)
        feedback = {key: value for key, value in graded.items() if key in {
            'student_answer', 'score', 'feedback', 'reference_answer', 'explanation', 'scoring_points', 'points'}}
        task_key='q:'+sid+':'+qid
        task_state=learning_task.prepare(db,user.id,task_key,message,{'kind':'practice'})
        teaching_plan=teaching.plan(message,{'learning_task':task_state})
        prompt = {'question': {key: question[key] for key in ('prompt', 'options', 'type', 'points') if key in question},
                  'question_rubric':[{k:p.get(k) for k in ('id','point','weight','requirement','evidence_id')} for p in question.get('rubric',[])],
                  'question_scoring_points':question.get('scoring_points',[]),
                  'saved_point_detail_available':bool(graded.get('points')),
                  'feedback': feedback, 'message': message, 'history': history, 'student_selected_text': selection,'student_files':files,
                  'learning_task':task_state,'teaching_plan':teaching_plan,'linked_learning_task':assistant_hub.task_context(db,user.id,task_key),
                  'sources': [{'number': number, 'title': item['title'], 'page': item.get('physical_page'),
                               'text': item['text'][:1800]} for number, item in enumerate(evidence, 1)]}
        try:
            system=question_tutoring.SYSTEM+teaching_plan['instruction']
            async def tutoring_call(instruction, data):
                return await json_model(instruction, data, images=images) if images else await json_model(instruction, data)
            if emit:
                await emit('progress',{'label':'正在生成讲解'})
                system=system.split('只返回 JSON：',1)[0]+teaching_plan['instruction']+'直接输出 Markdown 讲解，引用只用【证据1】或[1]。'
                body=json.dumps(prompt,ensure_ascii=False)
                if images:
                    if not settings.model.get('vision_model'):raise ModelUnavailable('未配置读图模型，请先提取附件文字。')
                    body=[{'type':'text','text':body},*({'type':'image_url','image_url':{'url':image}} for image in images)]
                messages=[{'role':'system','content':system},{'role':'user','content':body}]
                content=''
                from . import generation_policy
                with generation_policy.use({'chat_policy':{'level':'simple'},'style':'concise'}):
                    async for part in stream_model(messages,**({'model':settings.model['vision_model']} if images else {})):
                        if first_ms is None:first_ms=round((time.monotonic()-began)*1000)
                        content+=part
                        await emit('delta',{'text':part})
                value={'answer':content,'sources':validate_citations(content,len(evidence)),
                       '_validation':{'attempts':1,'mode':'stream'}}
            else:
                value = await question_tutoring.validated_response(system, prompt, tutoring_call)
        except (ModelUnavailable, ModelOutputLimit, ModelFormatError) as error:
            raise HTTPException(503, str(error)) from error
        if not isinstance(value, dict) or not isinstance(value.get('answer'), str) or not value['answer'].strip():
            raise HTTPException(503, '辅导返回结构无效，请重试')
        chosen = value.get('sources')
        if not isinstance(chosen,list) or any(type(number) is not int or not 1<=number<=len(evidence) for number in chosen):
            raise HTTPException(502,'辅导引用来源无效，未保存本轮讲解。')
        try:validate_citations(value['answer'],len(evidence),chosen)
        except ModelFormatError as error:raise HTTPException(502,str(error)) from error
        sources = []
        if isinstance(chosen, list):
            for number in dict.fromkeys(n for n in chosen if type(n) is int and 1 <= n <= len(evidence)):
                item = evidence[number - 1]
                sources.append({'number': number, 'document_id': item['document_id'], 'title': item['title'],
                                'page': item.get('physical_page'), 'block': item.get('block_id')})
        turn = QuestionTutoringTurn(user_id=user.id, submission_id=sid, question_id=qid,
                                   question=message, answer=value['answer'].strip(), sources=sources, created=time.time_ns())
        db.add(turn)
        db.flush()
        learning_task.complete(db,user.id,task_key,message,value['answer'].strip(),{
            'kind':'practice','teaching_plan':teaching_plan,'task_plan':{'retrieval_query':question['prompt']+'\n追问：'+message},
            'citations':evidence,**({'document_id':payload['reading']['document_id'],'physical_page':payload['reading']['page']} if payload.get('reading') else {})},'complete',turn.id)
        event_record=learning_events.record(db,user.id,turn.id,'question_discussion',message,
            {'subject':question.get('course_module') or exercise.snapshot.get('scope',{}).get('module',''),
             'teaching_plan':teaching_plan,'citations':evidence},answer=value['answer'].strip(),
            result={'saved_score':graded.get('score'),'max_score':question.get('points'),'validation':value.get('_validation'),
                    'performance':{'evidence_ms':evidence_ms,'first_ms':first_ms,'total_ms':round((time.monotonic()-began)*1000)}},origin_record=task_key)
        db.commit()
        learning_events.schedule(user.id,event_record['id'])
        return dump(turn, ('user_id',))
    finally:
        busy.discard(thread_key)


@app.post('/api/submissions/{sid}/discuss')
@model_task('legacy_tutoring')
async def discuss(sid:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    thread_key = (user.id, 'legacy', sid)
    if thread_key in busy: raise HTTPException(409, '此对话仍在生成')
    busy.add(thread_key)
    try:
        s=db.get(Submission,sid)
        if not s or s.user_id!=user.id:raise HTTPException(404,'提交不存在')
        question=str(payload.get('message','')).strip()[:2000]
        if not question:raise HTTPException(422,'请输入辅导问题')
        history=list(db.scalars(select(TutoringTurn).where(TutoringTurn.submission_id==sid).order_by(TutoringTurn.created)))
        try: result=await json_model('你是答后辅导助手。解释评分依据和误区，不修改提交与分数。返回 {"answer":"讲解"}。',{'question':question,'submitted_answers':s.answers,'feedback':s.result,'recent_tutoring':[{'question':h.question,'answer':h.answer[:1800]} for h in history[-3:]]})
        except ModelUnavailable as exc:raise HTTPException(503,str(exc))
        if not isinstance(result,dict) or not isinstance(result.get('answer'),str) or not result['answer'].strip():raise HTTPException(503,'辅导返回结构无效，请重试')
        db.add(TutoringTurn(submission_id=sid,user_id=user.id,question=question,answer=result['answer'],created=time.time_ns()));db.commit()
        return result
    finally:
        busy.discard(thread_key)


@app.get('/api/submissions/{sid}/discussion')
def discussion_history(sid:str,user=Depends(current_user),db:Session=Depends(get_db)):
    s=db.get(Submission,sid)
    if not s or s.user_id!=user.id:raise HTTPException(404,'提交不存在')
    return [dump(h) for h in db.scalars(select(TutoringTurn).where(TutoringTurn.submission_id==sid).order_by(TutoringTurn.created))]

@app.put('/api/review/{sid}/{qid}')
def set_review_favorite(sid:str,qid:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    submission=db.get(Submission,sid)
    if not submission or submission.user_id!=user.id:
        raise HTTPException(404,'提交不存在')
    if not any(item['question_id']==qid for item in submission.result.get('items',[])):
        raise HTTPException(404,'评分记录不存在')
    selected=payload.get('favorite')
    if not isinstance(selected,bool):
        raise HTTPException(422,'收藏状态无效')
    if selected:
        from sqlalchemy.dialects.sqlite import insert
        db.execute(insert(ReviewFavorite).values(submission_id=sid,question_id=qid).on_conflict_do_nothing())
    else:
        row=db.get(ReviewFavorite,(sid,qid))
        if row:
            db.delete(row)
    db.commit()
    return {'favorite':selected}


@app.get('/api/review')
def review(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=db.execute(select(Submission,Exercise).join(Exercise,Exercise.id==Submission.exercise_id)
                    .where(Submission.user_id==user.id).order_by(Submission.created.desc()))
    favorites={(row.submission_id,row.question_id) for row in db.scalars(select(ReviewFavorite)
               .join(Submission,Submission.id==ReviewFavorite.submission_id).where(Submission.user_id==user.id))}
    output=[]
    slot_modules={}
    document_modules={}
    for submission,exercise in rows:
        scope=exercise.snapshot['scope']
        if scope.get('mode')=='original':
            year=scope.get('paper_year')
            if year not in slot_modules:
                slot_modules[year]={slot['prompt']:slot['module'] for slot in practice_scope.paper_slots('original',year)}
        questions={q['id']:q for q in exercise.snapshot['questions']}
        items=[]
        for item in submission.result.get('items',[]):
            qid=item['question_id']
            favorite=(submission.id,qid) in favorites
            if favorite or item.get('correct') is False or item.get('needs_review'):
                question=questions.get(qid,{})
                prompt=question.get('prompt','题目复习')
                module=question.get('course_module') or scope.get('module')
                if scope.get('mode')=='original':
                    module=slot_modules.get(scope.get('paper_year'),{}).get(prompt)
                    if prompt.startswith(('人工智能在推动测绘科学、地理科学、遥感科学','各地理学科与AI')):
                        module='general'
                if not module and scope.get('mode')!='original':
                    modules=set()
                    for citation in item.get('citations',[]):
                        did=citation.get('document_id')
                        if did not in document_modules:
                            document=db.get(Document,did) if did else None
                            document_modules[did]=course803.detail(db,document).get('course_module') if document and document.user_id==user.id else None
                        if document_modules[did]:
                            modules.add(document_modules[did])
                    if len(modules)==1:
                        module=next(iter(modules))
                items.append({**item,'favorite':favorite,'prompt':prompt,'type':question.get('type','short'),
                              'module':module if module in course803.MODULES else 'general'})
        if items:
            output.append({'submission_id':submission.id,'exercise_id':exercise.id,'status':submission.status,
                           'created':submission.created,'items':items})
    return output

@app.get('/api/practice/pins')
def practice_pins(user=Depends(current_user),db:Session=Depends(get_db)):
    rows=list(db.scalars(select(PracticePin).where(PracticePin.user_id==user.id).order_by(PracticePin.created.desc())))
    return {kind:[item.item_id for item in rows if item.kind==kind] for kind in ('history','review')}


@app.put('/api/practice/pins/{kind}/{item_id}')
def set_practice_pin(kind:str,item_id:str,payload:dict,user=Depends(current_user),db:Session=Depends(get_db)):
    if kind=='history':
        exercise_for(db,user.id,item_id)
    elif kind=='review':
        sid,separator,qid=item_id.partition(':')
        submission=db.get(Submission,sid)
        if not separator or not submission or submission.user_id!=user.id or not any(
                item.get('question_id')==qid for item in submission.result.get('items',[])):
            raise HTTPException(404,'题目不存在')
    else:
        raise HTTPException(404,'置顶类型不存在')
    pinned=payload.get('pinned')
    if not isinstance(pinned,bool):
        raise HTTPException(422,'置顶状态无效')
    if pinned:
        from sqlalchemy.dialects.sqlite import insert
        db.execute(insert(PracticePin).values(user_id=user.id,kind=kind,item_id=item_id,created=time.time_ns())
                   .on_conflict_do_nothing())
    else:
        row=db.get(PracticePin,(user.id,kind,item_id))
        if row:
            db.delete(row)
    db.commit()
    return {'pinned':pinned}


@app.get('/api/daily-info')
def daily_info(user=Depends(current_user)):
    return {'items':[],'status':'not_configured','notice':'尚未启用资讯来源；不显示历史示例为最新资讯。','last_success':None}

@app.post('/api/daily-info/refresh')
def refresh_info(user=Depends(current_user)):
    raise HTTPException(409,'尚未配置资讯来源。字幕获取、摘要任务与来源管理仍待接入。')

def administrator(request,db):
    if request.client.host not in {'127.0.0.1','::1','testclient'}:raise HTTPException(403,'管理后台仅限本机')
    return session_user(request,db,'admin')

@app.post('/api/admin/login')
def admin_login(payload:dict,request:Request,response:Response,db:Session=Depends(get_db)):
    if request.client.host not in {'127.0.0.1','::1','testclient'}:raise HTTPException(403,'仅限本机')
    actual=(settings.storage_root/'admin-password.txt').read_text().strip()
    if not secrets.compare_digest(digest(str(payload.get('password',''))),digest(actual)):raise HTTPException(401,'管理员密码不正确')
    token=secrets.token_urlsafe(32);db.add(SessionToken(token_hash=digest(token),user_id='administrator',role='admin',expires=stamp()+28800));db.commit();response.set_cookie('huiyan_admin',token,httponly=True,samesite='strict',max_age=28800);return {'authenticated':True}

@app.post('/api/admin/logout')
def admin_logout(request:Request,response:Response,db:Session=Depends(get_db)):
    administrator(request,db);token=request.cookies.get('huiyan_admin');row=db.get(SessionToken,digest(token));db.delete(row);db.commit();response.delete_cookie('huiyan_admin');return {'logged_out':True}

@app.get('/api/admin/{view}')
def admin_view(view:str,request:Request,db:Session=Depends(get_db)):
    administrator(request,db)
    if view=='overview':
        rows=list(db.scalars(select(RequestRecord)));done=[r for r in rows if r.elapsed_ms is not None]
        return {'requests':len(rows),'failed':sum(r.status=='error' for r in rows),'completion':sum(r.status=='complete' for r in rows)/len(rows) if rows else None,'elapsed_ms':sum(r.elapsed_ms for r in done)/len(done) if done else None,'version':VERSION,'model':model_status(),'identity':'学号白名单登录；不同学号的会话和学习记录独立','retrieval':model_status()['retrieval']}
    if view=='requests':return [dump(r) for r in db.scalars(select(RequestRecord).order_by(RequestRecord.created.desc()).limit(100))]
    if view=='feedback':return [dump(r) for r in db.scalars(select(Feedback))]
    if view=='tasks':return [dump(r) for r in db.scalars(select(Task).order_by(Task.created.desc()))]
    if view=='config' and course803.active():
        from .course803_search import MODEL, vectors
        bank = course803.bank()
        return {'version':VERSION, 'model':model_status(), 'database':'慧研独立 SQLite',
                'retrieval':{'engine':'BM25 + Qwen3 RRF','rrf_k':60,'embedding_model':MODEL,
                             'indexed_passages':len(vectors()),'model_evidence_max':6},
                'chapter_assessment':{'bank_entries':len(bank['items']),
                                      'prompt_examples':sum(item['example'] for item in bank['items']),
                                      'review':'结构校验、题干近重复检查和独立证据审题'},
                'secrets':'密钥仅在服务端，不返回浏览器'}
    if view=='config':return {'version':VERSION,'model':model_status(),'database':'慧研独立 SQLite','retrieval':{'configured':bool(settings.retrieval.get('url')),'recall_each':settings.retrieval.get('recall_each'),'rerank_count':settings.retrieval.get('rerank_count'),'rrf_k':60,'model_evidence_max':6,'mapped_source_documents':len(settings.retrieval.get('allowed_document_ids',[]))},'context':{'history_messages':6,'each_message_chars':1800,'evidence_max':6,'each_evidence_chars':1800,'selection_chars':2000,'followup_chars':2500},'secrets':'密钥仅在服务端，不返回浏览器'}
    if view=='sources':return news_diagnostics.diagnostics(db)
    if view=='models':return evaluation.model_calls()
    if view in {'quality','evaluations','releases'}:return {'status':'not_connected','notice':'此模块尚未迁入慧研统一后端，未沿用知数数据或成绩。','items':[]}
    raise HTTPException(404,'管理模块不存在')

from . import evaluation
evaluation.register(app,administrator,get_db)
from . import evaluation_samples
evaluation_samples.register(app,administrator,get_db)
from . import quality_workbench
quality_workbench.register(app,administrator,get_db)
from . import learner_memory
learner_memory.register(app,current_user,get_db)
from . import hindsight_memory
app.add_event_handler('startup',hindsight_memory.recover_pending)
