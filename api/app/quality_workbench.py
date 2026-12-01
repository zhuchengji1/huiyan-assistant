"""One admin workbench for standards, retrieval, claims and behavioral labels."""
import hashlib
import json
import time
from collections import Counter
from fastapi import Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select
from . import evaluation as ev
from .models import Document, DocumentChunk

SECTIONS = {'standards', 'retrieval', 'answers', 'assessment', 'memory', 'disputes'}

def connection():
    db = ev.connect()
    db.executescript('''CREATE TABLE IF NOT EXISTS annotation_drafts(
      run_id TEXT,case_id TEXT,section TEXT,data TEXT,updated REAL,
      PRIMARY KEY(run_id,case_id,section));''')
    return db

def result(db, run, case):
    row = db.execute('SELECT data FROM results WHERE run_id=? AND case_id=?', (run, case)).fetchone()
    if not row: raise HTTPException(404, '测试样本不存在')
    return json.loads(row['data'])

def validate_annotation(payload):
    if not isinstance(payload, dict) or len(json.dumps(payload, ensure_ascii=False)) > 100000:
        raise HTTPException(422, '标注内容过大或格式不正确')
    if payload.get('verdict', 'disputed') not in {'pass', 'fail', 'disputed'}:
        raise HTTPException(422, '请选择有效结论')
    claims = payload.get('claims', [])
    if not isinstance(claims, list) or len(claims) > 100: raise HTTPException(422, '事实标注格式无效')
    for claim in claims:
        if not isinstance(claim, dict) or claim.get('label') not in {'supported','conflict','unsupported','inference','unknown'} or not isinstance(claim.get('quote'),str):
            raise HTTPException(422, '事实标注需要原句及有效标签')
        if not isinstance(claim.get('evidence_ids',[]),list) or any(not isinstance(x,str) for x in claim.get('evidence_ids',[])):
            raise HTTPException(422,'事实依据编号格式无效')
    return payload

def register(app, administrator, get_db):
    @app.get('/api/admin/quality/evidence-image')
    def evidence_image(run: str,case: str,evidence_id: str,request: Request,db=Depends(get_db)):
        administrator(request,db)
        with ev.connect() as ledger:source=result(ledger,run,case)
        ids=[e['document_id'] for e in source.get('gold_evidence',[]) if e.get('document_id')]
        anchor=db.get(Document,ids[0]) if ids else None
        chunk=db.get(DocumentChunk,evidence_id)
        doc=db.get(Document,chunk.document_id) if chunk else None
        if not anchor or not doc or doc.user_id!=anchor.user_id:raise HTTPException(404,'证据不存在')
        if not doc.preview_path:raise HTTPException(409,'原页预览未准备好，请核对下方原文')
        from . import preview_cache
        return Response(preview_cache.image(doc,chunk.page,False,'webp'),media_type='image/webp',headers={'Cache-Control':'private, no-store'})
    @app.get('/api/admin/quality/catalog')
    def catalog(request: Request, db=Depends(get_db)):
        administrator(request, db)
        dataset = ev.cases()
        from . import hindsight_memory
        from .platform_models import AssistantRecordState
        memory_states=Counter(r.data.get('remote_status','not_synced') for r in db.scalars(select(AssistantRecordState).where(AssistantRecordState.record_key=='settings:learning-memory')))
        reports=[]
        for path in sorted(ev.directory().glob('k-experiment-*.json'),reverse=True)[:8]:
            report=json.loads(path.read_text(encoding='utf-8'))
            reports.append({key:report.get(key) for key in ('id','status','dataset_version','summary','notice','purpose','scope_policy','repetitions')})
        return {'dataset': {'version':dataset['version'],'cases':len(dataset['cases']),
                            'families':dict(Counter(c.get('test_family','legacy') for c in dataset['cases'])),
                            'methods':dict(Counter(c.get('test_method','legacy') for c in dataset['cases']))}, 'sections': sorted(SECTIONS),
                'experiments': reports,'memory':{'configured':hindsight_memory.enabled(),'namespace':'huiyan-learner','states':dict(memory_states),'notice':'本地状态统计；configured不等于每次远程调用均成功，具体召回状态见请求上下文'}}

    @app.get('/api/admin/quality/annotations/{run}/{case}/{section}')
    def read(run: str, case: str, section: str, request: Request, db=Depends(get_db)):
        administrator(request, db)
        if section not in SECTIONS: raise HTTPException(404, '标注类别不存在')
        with connection() as ledger:
            result(ledger,run,case)
            row=ledger.execute('SELECT data,updated FROM annotation_drafts WHERE run_id=? AND case_id=? AND section=?',(run,case,section)).fetchone()
            return {'data':json.loads(row['data']) if row else None,'updated':row['updated'] if row else None}

    @app.put('/api/admin/quality/annotations/{run}/{case}/{section}')
    def write(run: str, case: str, section: str, payload: dict, request: Request, db=Depends(get_db)):
        administrator(request, db)
        if section not in SECTIONS: raise HTTPException(404,'标注类别不存在')
        validate_annotation(payload)
        with connection() as ledger:
            source=result(ledger,run,case)
            for claim in payload.get('claims',[]):
                if not claim['quote'] or claim['quote'] not in (source.get('answer') or ''):
                    raise HTTPException(422,'事实原句必须能回定位到本次实际回答')
            now=time.time()
            value={**payload,'reviewer':'human_admin','draft':True}
            ledger.execute('INSERT OR REPLACE INTO annotation_drafts VALUES (?,?,?,?,?)',(run,case,section,json.dumps(value,ensure_ascii=False),now))
            ledger.commit()
        return {'saved':True,'updated':now}

    @app.get('/api/admin/quality/evidence')
    def evidence(run: str, case: str, request: Request, q: str='', db=Depends(get_db)):
        administrator(request, db)
        with ev.connect() as ledger: source=result(ledger,run,case)
        # Resolve the frozen learner, never a browser-supplied user identifier.
        ids=[e['document_id'] for e in source.get('gold_evidence',[]) if e.get('document_id')]
        anchor=db.get(Document,ids[0]) if ids else None
        if not anchor: return {'items':[], 'notice':'该样本无课程资料归属，请使用消息原文'}
        stmt=select(DocumentChunk,Document).join(Document,Document.id==DocumentChunk.document_id).where(Document.user_id==anchor.user_id)
        if q.strip():
            term=q.strip()[:100].replace('\\','\\\\').replace('%','\\%').replace('_','\\_')
            stmt=stmt.where(DocumentChunk.text.ilike('%'+term+'%',escape='\\'))
        else:
            candidates=list(dict.fromkeys([e['evidence_id'] for e in source.get('gold_evidence',[])+source.get('evidence',[])]+[cid for ids in source.get('retrieval_trace',{}).get('rankings',{}).values() for cid in ids]))
            stmt=stmt.where(DocumentChunk.id.in_(candidates))
        rows=db.execute(stmt.order_by(Document.title,DocumentChunk.page).limit(80)).all()
        return {'items':[{'evidence_id':c.id,'document_id':d.id,'physical_page':c.page,'title':d.title,'text':c.text,'version':d.version,'sha256':hashlib.sha256(c.text.encode()).hexdigest()} for c,d in rows],
                'notice':'最多80条；可搜索补入漏检原文。搜索结果不是自动确认的相关证据。'}

    @app.post('/api/admin/quality/annotations/{run}/{case}/{section}/submit')
    def submit(run: str, case: str, section: str, request: Request, db=Depends(get_db)):
        administrator(request, db)
        if section not in SECTIONS:raise HTTPException(404,'标注类别不存在')
        with connection() as ledger:
            source=result(ledger,run,case)
            row=ledger.execute('SELECT data FROM annotation_drafts WHERE run_id=? AND case_id=? AND section=?',(run,case,section)).fetchone()
            if not row:raise HTTPException(409,'请先保存标注草稿')
            data=json.loads(row['data'])
            if not str(data.get('reason','')).strip():raise HTTPException(422,'请填写判定理由')
            known={e['evidence_id'] for e in source.get('gold_evidence',[])+source.get('evidence',[])}
            for claim in data.get('claims',[]):
                if claim['label'] in {'supported','conflict'} and not claim.get('evidence_ids'):
                    raise HTTPException(422,'有据或冲突的判断需要填写对应证据编号')
                if any(x not in known and x not in data.get('relevance_labels',{}) for x in claim.get('evidence_ids',[])):
                    raise HTTPException(422,'请先将补充依据加入相关性标注')
            old=ledger.execute('SELECT data FROM reviews WHERE run_id=? AND case_id=?',(run,case)).fetchone()
            review=json.loads(old['data']) if old else {}
            sections={**review.get('sections',{}),section:{**data,'draft':False}}
            review.update(sections=sections,reviewer='human_admin',verdict=data['verdict'],reason=data['reason'])
            if data.get('reference_answer'):review['reference_answer']=data['reference_answer']
            labels=data.get('relevance_labels',{})
            if labels:
                if not isinstance(labels,dict) or any(type(v) is not int or v not in (0,1,2) for v in labels.values()):raise HTTPException(422,'相关性标签无效')
                ids=[e['document_id'] for e in source.get('gold_evidence',[]) if e.get('document_id')]
                anchor=db.get(Document,ids[0]) if ids else None
                if not anchor:raise HTTPException(422,'没有可绑定的课程资料身份')
                owned=set(db.scalars(select(DocumentChunk.id).join(Document,Document.id==DocumentChunk.document_id).where(Document.user_id==anchor.user_id,DocumentChunk.id.in_(labels))))
                if owned!=set(labels):raise HTTPException(422,'证据不存在或不属于该测试账号')
                review['relevance_labels']={**review.get('relevance_labels',{}),**labels}
                review['additional_evidence']=[{'evidence_id':c.id,'document_id':d.id,'physical_page':c.page,'title':d.title,'text':c.text,'version':d.version,'sha256':hashlib.sha256(c.text.encode()).hexdigest()} for c,d in db.execute(select(DocumentChunk,Document).join(Document,Document.id==DocumentChunk.document_id).where(DocumentChunk.id.in_([k for k,v in labels.items() if v==2])))]
            ledger.execute('INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)',(run,case,json.dumps(review,ensure_ascii=False),time.time()));ledger.commit()
        return {'submitted':True,'notice':'已保存人工复核；发布新标准需显式操作，历史预测不变'}
