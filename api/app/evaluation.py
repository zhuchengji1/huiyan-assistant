"""Private, durable evaluation ledger. Never uses the learning database for results."""
import json
import hashlib
import math
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4
from fastapi import HTTPException
from .config import settings

ROOT=Path(__file__).resolve().parents[2]

class LedgerConnection(sqlite3.Connection):
    def __exit__(self,*args):
        try:return super().__exit__(*args)
        finally:self.close()

def directory():
    root=settings.storage_root/'evaluation';root.mkdir(exist_ok=True);return root

def connect(path=None):
    db=sqlite3.connect(str(path or directory()/'ledger.sqlite3'),timeout=30,factory=LedgerConnection)
    db.row_factory=sqlite3.Row
    db.executescript('''PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,status TEXT,created REAL,updated REAL,config TEXT,summary TEXT);
    CREATE TABLE IF NOT EXISTS results(run_id TEXT,case_id TEXT,data TEXT,PRIMARY KEY(run_id,case_id));
    CREATE TABLE IF NOT EXISTS reviews(run_id TEXT,case_id TEXT,data TEXT,updated REAL,PRIMARY KEY(run_id,case_id));
    ''');return db

def cases():
    p=directory()/'dataset.json'
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {'version':'unseeded','cases':[]}

def model_calls():
    events=[]
    for name in ('api.log','api-error.log'):
        path=settings.storage_root/name
        if not path.exists():continue
        with path.open('rb') as file:
            file.seek(max(0,path.stat().st_size-4_000_000));tail=file.read().decode('utf-8',errors='replace')
        for match in re.finditer(r'ai_call feature=(\S+) mode=(\S+) model=(\S+) status=(\S+) elapsed_ms=(\d+)',tail):
            feature,mode,model,status,elapsed=match.groups();events.append({'feature':feature,'mode':mode,'model':model,'status':status,'elapsed_ms':int(elapsed)})
    events=events[-2000:];groups={}
    for row in events:
        group=groups.setdefault(row['feature'],{'feature':row['feature'],'calls':0,'failed':0,'elapsed_ms':[],'statuses':{}})
        group['calls']+=1;group['failed']+=int(row['status']!='complete');group['elapsed_ms'].append(row['elapsed_ms']);group['statuses'][row['status']]=group['statuses'].get(row['status'],0)+1
    for group in groups.values():
        timings=sorted(group.pop('elapsed_ms'));group['p50_ms']=timings[int((len(timings)-1)*.5)];group['p95_ms']=timings[int((len(timings)-1)*.95)]
    return {'groups':list(groups.values()),'events':events[-100:],'notice':'采集现有日志尾部至多2000条调用，覆盖问答、出题、评分、笔记、摘要等功能；无记录不表示功能正常。仅返回结构字段，不返回日志原文、Key或材料。'}

def save_result(db,run_id,case_id,data):
    db.execute('INSERT OR REPLACE INTO results VALUES (?,?,?)',(run_id,case_id,json.dumps(data,ensure_ascii=False,allow_nan=False)))
    db.execute('UPDATE runs SET updated=? WHERE id=?',(time.time(),run_id));db.commit()

def result_with_review(row,reviews):
    result=json.loads(row['data']);result['review']=reviews.get(row['case_id'],result.get('origin_review',{}));return result

def finite(value):return type(value) in (float,int) and math.isfinite(value)

def grading_verdict(case,result):
    value=result.get('detail',{});points=value.get('points',[]);score=value.get('score');lo,hi=case['expected_score']
    checks=[];feature=case['feature'];maximum=case.get('max_score',10);weights_ok=True
    if feature=='grade_empty':checks=[finite(score) and score==0]
    else:
        for i,item in enumerate(points):
            if feature in ('grade_full','grade_definition','grade_essay'):expected={'met'}
            elif feature=='grade_partial':expected={'met'} if i==0 else {'missing'}
            else:expected={'wrong','missing'}
            checks.append(item.get('status') in expected)
        weights_ok=bool(points) and abs(sum(p.get('weight',0) for p in points)-maximum)<.11
    valid_score=finite(score) and lo-.11<=score<=hi+.11
    passed=valid_score and all(checks) and weights_ok and not value.get('needs_review',False)
    return {'task_pass':passed,'method':'deterministic_gold_rubric','reason':f'独立标准区间 {lo}–{hi}，实际 {score}；逐点标签核对 {sum(checks)}/{len(checks)}，满分 {maximum}。模型自述不作为算分依据。'}, {'judge_task_pass':float(passed),'grading_point_labels':sum(checks)/len(checks) if checks else None,'grading_weights_valid':float(weights_ok) if feature!='grade_empty' else None}

class ReferenceChanged(RuntimeError):
    code='stale_reference'

def validate_reference(db,uid,case):
    from .models import Document,DocumentChunk
    from .article_models import ArticleEntry
    for evidence in case.get('evidence',[]):
        if evidence.get('document_id'):
            doc=db.get(Document,evidence['document_id']);chunk=db.get(DocumentChunk,evidence['evidence_id'])
            if not doc or doc.user_id!=uid or not chunk or chunk.document_id!=doc.id or doc.version!=evidence['version']:
                raise ReferenceChanged('标准依据已失效或不属于测试账号，请重新绑定原文并标注')
            text=chunk.text
        elif case.get('news_id'):
            article=db.get(ArticleEntry,case['news_id'])
            if not article or article.user_id!=uid:raise ReferenceChanged('标准消息不存在或身份不匹配')
            text=article.result.get('quote','')
        else:continue
        if evidence.get('sha256') and hashlib.sha256(text.encode()).hexdigest()!=evidence['sha256']:
            raise ReferenceChanged('标准原文内容已变化，请发布新的标注版本后重试')

def process_alive(pid):
    if os.name=='nt':
        import ctypes
        api=ctypes.windll.kernel32;api.OpenProcess.restype=ctypes.c_void_p
        handle=api.OpenProcess(0x1000,False,pid)
        if not handle:return False
        try:
            code=ctypes.c_ulong()
            api.GetExitCodeProcess.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_ulong)]
            return bool(api.GetExitCodeProcess(handle,ctypes.byref(code))) and code.value==259
        finally:
            api.CloseHandle.argtypes=[ctypes.c_void_p];api.CloseHandle(handle)
    try:os.kill(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True

def ranking_metrics(ids,gold,k=6):
    if type(k) is not int or not 1<=k<=64:raise ValueError('k must be 1..64')
    if not gold:return {f'{name}_at_{k}':None for name in ('hit','recall','mrr','ndcg')}
    ids=list(dict.fromkeys(ids))[:k];found=set(ids)&set(gold)
    dcg=sum(1/math.log2(i+2) for i,x in enumerate(ids) if x in gold)
    ideal=sum(1/math.log2(i+2) for i in range(min(k,len(gold))))
    return {f'hit_at_{k}':float(bool(found)),f'recall_at_{k}':len(found)/len(set(gold)),
            f'mrr_at_{k}':next((1/(i+1) for i,x in enumerate(ids) if x in gold),0.),f'ndcg_at_{k}':dcg/ideal}

def displayed_text(value):
    # Ignore presentation only. Never remove negation, punctuation or ellipses,
    # or accept a paraphrase as a verbatim evidence span.
    value=re.sub(r'【证据\d+】','',value)
    value=re.sub(r'[*_`#]','',value)
    return re.sub(r'\s+','',value)

def answer_units(answer):
    # Exact slices, including markup; stable within this frozen prediction.
    parts=re.findall(r'.+?(?:[。！？!?](?=\s|[^】])|\n|$)',answer,re.S)
    return [{'id':i,'text':part} for i,part in enumerate(p for p in parts if p.strip())]

def bind_judge_units(answer,raw):
    units={u['id']:u['text'] for u in answer_units(answer)}
    for point in [*raw.get('points',[]),*raw.get('claims',[])]:
        if not isinstance(point,dict):continue
        ids=point.get('units',[])
        valid=isinstance(ids,list) and bool(ids) and all(type(i) is int and i in units for i in ids) and len(ids)==len(set(ids))
        point['units_bound']=valid
        point['answer_spans']=[units[i] for i in ids] if valid else []
        # Display actual source slices, never a model's rephrased quotation.
        point['quote']='\n'.join(point['answer_spans'])
    raw['quotation_method']='frozen_answer_units'
    return raw

def judge_metrics(case,answer,raw):
    normalized=displayed_text(answer)
    bound=lambda p:p.get('units_bound') is True if raw.get('quotation_method')=='frozen_answer_units' else isinstance(p.get('quote'),str) and bool(displayed_text(p['quote'])) and displayed_text(p['quote']) in normalized
    points=raw['points'];expected=len(case['expected_points'])
    valid=[p for p in points if isinstance(p,dict) and type(p.get('id')) is int and 0<=p['id']<expected and type(p.get('met')) is bool]
    complete=len(valid)==expected and {p['id'] for p in valid}==set(range(expected))
    unbound=any(p['met'] and not bound(p) for p in valid)
    claims=raw['claims'];valid_claims=[p for p in claims if isinstance(p,dict) and type(p.get('supported')) is bool and bound(p)]
    quoted=[p for p in valid if p['met']]+[p for p in claims if isinstance(p,dict)]
    measurement_valid=complete and not unbound and len(valid_claims)==len(claims)
    return {'judge_task_pass':float(raw['task_pass']) if measurement_valid or not raw['task_pass'] else None,
            'judge_point_coverage':sum(p['met'] for p in valid)/expected if expected and complete and not unbound else None,
            'judge_claim_support':sum(p['supported'] for p in valid_claims)/len(valid_claims) if valid_claims and len(valid_claims)==len(claims) else None,
            'judge_quote_validity':sum(bound(p) for p in quoted)/len(quoted) if quoted else None}

def retrieval_metrics(trace,gold,*,probe=False):
    prefix='probe_' if probe else ''
    metrics={prefix+variant+'_'+k:v for variant,ids in trace.get('rankings',{}).items()
             for k,v in ranking_metrics(ids,gold).items()}
    # No dense score for reading-page evidence, refusal, news or general chat.
    pipeline=trace.get('query_pipeline',{})
    children=pipeline.get('subquestions',[])
    searches=[q['trace'] for q in pipeline.get('retrieval_attempts',[])] if pipeline.get('version',0)>=3 else [q.get('retrieval',{}) for q in children] if children else [trace]
    eligible=[s for s in searches if 'eligible_chunks' in s]
    if eligible:
        metrics[prefix+'dense_available']=sum(bool(s.get('vector_candidates')) for s in eligible)/len(eligible)
    reranked=[s['rerank'] for s in searches if s.get('rerank',{}).get('status') not in (None,'disabled','not_needed')]
    if reranked:metrics[prefix+'reranker_available']=sum(s.get('status')=='ready' and s.get('service_called') is True for s in reranked)/len(reranked)
    return metrics

def behavioral_metrics(case,result):
    metrics={}
    if result.get('model_error_code')=='rerank_unavailable':metrics['reranker_available']=0.0
    expected=case.get('require_retrieval',bool(case.get('history') and case.get('gold_relevant_ids') and case.get('feature')=='chat'))
    if expected:metrics['knowledge_history_evidence_present']=float(bool(result.get('evidence')))
    graph=result.get('retrieval_trace',{}).get('agent_graph',{})
    if case.get('expected_strategy'):
        allowed=case['expected_strategy']
        if isinstance(allowed,str):allowed=[allowed]
        metrics['agent_strategy_match']=float(graph.get('strategy') in allowed)
    if case.get('expected_learning_task'):
        metrics['learning_task_match']=float(graph.get('plan',{}).get('learning_task')==case['expected_learning_task'])
    if graph:
        metrics['agent_plan_valid']=float(graph.get('plan',{}).get('source') not in {'original_query_fallback','original_requirements_fallback'})
        metrics['planner_repair_activated']=float(graph.get('plan',{}).get('repair_count',0)>0)
        if graph.get('strategy')!='direct':
            pipeline=result.get('retrieval_trace',{}).get('query_pipeline',{})
            metrics['agent_coverage_checked']=float(pipeline.get('final_context_checked')) if pipeline.get('version',0)>=3 else float(not str(graph.get('reason','')).startswith('coverage:'))
            if pipeline.get('final_context_checked') and pipeline.get('coverage'):
                metrics['final_goal_support']=sum(c.get('sufficient') is True for c in pipeline['coverage'])/len(pipeline['coverage'])
    if case.get('gold_relevant_ids') and result.get('evidence'):
        metrics['full_context_gold_recall']=len({e['evidence_id'] for e in result['evidence']}&set(case['gold_relevant_ids']))/len(set(case['gold_relevant_ids']))
    if case.get('feature')=='chat':
        metrics['answer_body_present']=float(bool(result.get('answer','').strip()) and result.get('answer')!='本次未能完成回答。')
        metrics['answer_no_output_limit']=float(result.get('model_error_code')!='output_limit')
    return metrics

def summarize(rows):
    def avg(key):
        values=[r.get('metrics',{}).get(key) for r in rows];values=[v for v in values if finite(v)]
        return {'value':sum(values)/len(values) if values else None,'n':len(values)}
    keys=sorted({k for r in rows for k in r.get('metrics',{}) if k!='transport_complete'})
    metrics={k:avg(k) for k in keys}
    ai_rows=[r for r in rows if r.get('feature')!='functional']
    complete_ai=[r for r in ai_rows if r.get('status')=='complete']
    judged=[r for r in complete_ai if finite(r.get('metrics',{}).get('judge_task_pass'))]
    if ai_rows:metrics['business_completion']={'value':len(complete_ai)/len(ai_rows),'n':len(ai_rows)}
    if complete_ai:metrics['judge_coverage']={'value':len(judged)/len(complete_ai),'n':len(complete_ai)}
    times=sorted(r['elapsed_ms'] for r in rows if finite(r.get('elapsed_ms')))
    reviews={}
    for reviewer in ('codex_source_review','human_admin'):
        selected=[value for r in rows if (value:=(r.get('review') or r.get('origin_review') or {})).get('reviewer')==reviewer]
        reviews[reviewer]={'n':len(selected),'passed':sum(v['verdict']=='pass' for v in selected),'failed':sum(v['verdict']=='fail' for v in selected),'disputed':sum(v['verdict']=='disputed' for v in selected)}
    return {'total':len(rows),'reviews':reviews,'completed':sum(r.get('status')=='complete' for r in rows),
        'errors':sum(r.get('status')=='error' for r in rows),'metrics':metrics,'metric_schema':2,
        'ai_cases':len(ai_rows),'judge_completed':len(judged),'judge_failed':sum(bool(r.get('judge_error')) for r in rows),
        'p50_ms':times[int((len(times)-1)*.5)] if times else None,'p95_ms':times[int((len(times)-1)*.95)] if times else None,
        'categories':{c:{'total':len(a:=[r for r in rows if r.get('category')==c]),'errors':sum(r.get('status')=='error' for r in a)} for c in sorted({r.get('category','') for r in rows})}}

def start(payload):
    suite=payload.get('suite','full')
    if suite not in ('full','rag','functional','rejudge'):raise HTTPException(422,'测试范围无效')
    ids=payload.get('case_ids',[])
    known={x['id'] for x in cases()['cases']}
    if not isinstance(ids,list) or len(ids)>500 or any(not isinstance(x,str) or x not in known for x in ids):raise HTTPException(422,'测试题不存在')
    if suite!='functional' and not known:raise HTTPException(409,'请先建立测试集')
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        running=db.execute("SELECT id,updated FROM runs WHERE status IN ('queued','running','cancelling')").fetchall()
        if running:raise HTTPException(409,'已有测试运行中，请先完成或停止')
        parent=None
        if suite=='rejudge':
            parent=db.execute('SELECT * FROM runs WHERE id=?',(str(payload.get('parent_run_id','')),)).fetchone()
            if not parent:raise HTTPException(404,'原始测试批次不存在')
            if not (directory()/'workspaces'/parent['id']/'dataset.json').is_file():raise HTTPException(409,'该批次缺少冻结标准，不能安全重评')
        fingerprint=hashlib.sha256(b''.join(p.name.encode()+p.read_bytes() for p in sorted((ROOT/'api'/'app').glob('*.py')))).hexdigest()
        runner_hash=hashlib.sha256((ROOT/'scripts/run-evaluation.py').read_bytes()).hexdigest()
        rid=str(uuid4());now=time.time();config={'suite':suite,'case_ids':ids,'dataset_version':json.loads(parent['config'])['dataset_version'] if parent else cases()['version'],'concurrency':3,'judge_version':'task-aligned-v8-source-numbers','runner_sha256':runner_hash,'code_fingerprint':fingerprint,'model':settings.model.get('model'),'retrieval_policy':{'context_selection':settings.context_selection_enabled,'reranker_enabled':settings.rerank.get('enabled') is True,'reranker_model':settings.rerank.get('model')}}
        if parent:config['parent_run_id']=parent['id']
        db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?)',(rid,'queued',now,now,json.dumps(config),'{}'));db.commit()
        try:
            with (directory()/(rid+'.log')).open('ab') as log:
                process=subprocess.Popen([sys.executable,str(ROOT/'scripts/run-evaluation.py'),'--source-root',str(settings.storage_root),'--run-id',rid],cwd=str(ROOT),stdout=log,stderr=log,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
                if type(process.pid) is int:
                    config['worker_pid']=process.pid;db.execute('UPDATE runs SET config=? WHERE id=?',(json.dumps(config),rid));db.commit()
        except OSError:
            db.execute("UPDATE runs SET status='error',summary=? WHERE id=?",(json.dumps({'error':'测试进程无法启动'}),rid));db.commit();raise HTTPException(503,'测试进程无法启动')
    return {'id':rid,'status':'queued'}

def dashboard():
    dataset=cases()
    with connect() as db:
        runs=[{**dict(r),'config':json.loads(r['config']),'summary':json.loads(r['summary'])} for r in db.execute('SELECT * FROM runs ORDER BY created DESC LIMIT 30')]
        for run in runs:
            pid=run['config'].get('worker_pid')
            if run['status'] in ('queued','running','cancelling') and type(pid) is int and time.time()-run['updated']>5 and not process_alive(pid):
                run['status']='interrupted';db.execute("UPDATE runs SET status='interrupted' WHERE id=?",(run['id'],));db.commit()
            reviews={r['case_id']:json.loads(r['data']) for r in db.execute('SELECT * FROM reviews WHERE run_id=?',(run['id'],))}
            rows=[result_with_review(r,reviews) for r in db.execute('SELECT * FROM results WHERE run_id=?',(run['id'],))]
            run['progress']=summarize(rows)
        count=db.execute("SELECT count(*) FROM reviews WHERE json_extract(data,'$.reviewer')='human_admin'").fetchone()[0]
        codex_count=db.execute("SELECT count(*) FROM reviews WHERE json_extract(data,'$.reviewer')='codex_source_review'").fetchone()[0]
        latest={}
        for row in db.execute('SELECT results.data FROM results JOIN runs ON runs.id=results.run_id ORDER BY runs.created DESC'):
            result=json.loads(row[0])
            if not result.get('prediction_reused_from'):latest.setdefault(result['case_id'],result)
        coverage={}
        for case in dataset['cases']:
            feature=case.get('feature','unknown')
            item=coverage.setdefault(feature,{'feature':feature,'total':0,'executed':0,'errors':0})
            item['total']+=1;result=latest.get(case['id'])
            if result and result.get('question')==case['question'] and result.get('reference_answer')==case['reference_answer'] and [(x.get('evidence_id'),x.get('sha256')) for x in result.get('gold_evidence',[])]==[(x.get('evidence_id'),x.get('sha256')) for x in case.get('evidence',[])]:
                item['executed']+=1;item['errors']+=int(result['status']=='error')
    return {'dataset':{'version':dataset['version'],'cases':len(dataset['cases']),'categories':len({x['category'] for x in dataset['cases']}),'label_source':dataset.get('label_source')},
            'runs':runs,'coverage':list(coverage.values()),'human_reviews':count,'codex_reviews':codex_count,'metric_notice':'检索指标仅对已标注相关页计算；模型评审、Codex复核与人工评审分开统计。没有数据的指标不补零。'}

def aggregate_latest():
    """Coverage report, explicitly NOT a controlled single-build benchmark."""
    dataset=cases();expected={c['id']:c for c in dataset['cases']}
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM runs WHERE status IN ('queued','running','cancelling')").fetchone():raise HTTPException(409,'请等待当前测试完成')
        latest={};judgments={}
        for row in db.execute('SELECT results.*,runs.config FROM results JOIN runs ON runs.id=results.run_id ORDER BY runs.created DESC'):
            value=json.loads(row['data']);cid=value['case_id']
            if json.loads(row['config']).get('aggregate'):continue
            if value.get('prediction_reused_from'):
                if 'judge_task_pass' in value.get('metrics',{}):judgments.setdefault((value.get('execution_run_id') or value['prediction_reused_from'],cid),(row['run_id'],value))
                continue
            if json.loads(row['config']).get('aggregate'):continue
            case=expected.get(cid)
            signature=lambda es:[(e.get('evidence_id'),e.get('document_id'),e.get('version'),e.get('sha256')) for e in es]
            if cid!='FUNCTIONAL' and (not case or value.get('question')!=case['question'] or value.get('reference_answer')!=case['reference_answer'] or signature(value.get('gold_evidence',[]))!=signature(case.get('evidence',[]))):continue
            latest.setdefault(cid,(row['run_id'],value))
        rid=str(uuid4());now=time.time();config={'suite':'latest-coverage','aggregate':True,'dataset_version':dataset['version'],'judge_version':'mixed-per-row-lineage','notice':'最新实际执行结果汇总，来自不同代码及评审批次；每行保留执行与评审来源，不用于声称单一构建的受控提升'}
        db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?)',(rid,'complete',now,now,json.dumps(config),'{}'))
        rows=[]
        for cid,(origin,value) in latest.items():
            value['execution_run_id']=origin;value['prediction_reused_from']=origin
            origin_config=json.loads(db.execute('SELECT config FROM runs WHERE id=?',(origin,)).fetchone()[0])
            value['judge_version']=origin_config.get('judge_version')
            if cid in expected:value['metrics'].update(behavioral_metrics(expected[cid],value))
            updated=judgments.get((origin,cid))
            same_prediction=updated and updated[1].get('answer')==value.get('answer') and [(e.get('evidence_id'),e.get('text')) for e in updated[1].get('evidence',[])]==[(e.get('evidence_id'),e.get('text')) for e in value.get('evidence',[])]
            if same_prediction:
                value['judge_run_id']=updated[0];value['judge']=updated[1]['judge'];value.pop('judge_error',None)
                value['judge_version']=json.loads(db.execute('SELECT config FROM runs WHERE id=?',(updated[0],)).fetchone()[0]).get('judge_version')
                value['metrics']={**{k:v for k,v in value.get('metrics',{}).items() if not k.startswith('judge_')},**{k:v for k,v in updated[1]['metrics'].items() if k.startswith('judge_')}}
            review=db.execute('SELECT data FROM reviews WHERE run_id=? AND case_id=?',(origin,cid)).fetchone()
            if review:value['origin_review']=json.loads(review[0])
            db.execute('INSERT INTO results VALUES (?,?,?)',(rid,cid,json.dumps(value,ensure_ascii=False,allow_nan=False)));rows.append(value)
        db.execute('UPDATE runs SET summary=? WHERE id=?',(json.dumps(summarize(rows)),rid));db.commit()
        frozen=directory()/'workspaces'/rid;frozen.mkdir(parents=True,exist_ok=True)
        (frozen/'dataset.json').write_text(json.dumps(dataset,ensure_ascii=False,indent=2),encoding='utf-8')
    return {'id':rid,'status':'complete','cases':len(rows)}

def register(app,administrator,get_db):
    from fastapi import Depends,Request
    @app.get('/api/admin/eval/performance-report')
    def performance_report(request:Request,db=Depends(get_db)):
        administrator(request,db)
        path=directory()/'performance-report.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status':'not_run','groups':[],'rows':[]}
    @app.get('/api/admin/eval/conversations/{cid}/memory-policy')
    def memory_policy(cid:str,request:Request,db=Depends(get_db)):
        administrator(request,db)
        from .platform_models import Conversation,AssistantRecordState
        room=db.get(Conversation,cid)
        if not room:raise HTTPException(404,'会话不存在')
        row=db.get(AssistantRecordState,(room.user_id,'c:'+cid))
        return {'conversation_id':cid,'evaluation_only':bool(row and row.data.get('evaluation_only'))}
    @app.put('/api/admin/eval/conversations/{cid}/memory-policy')
    def set_memory_policy(cid:str,payload:dict,request:Request,db=Depends(get_db)):
        administrator(request,db)
        from .platform_models import Conversation,AssistantRecordState
        from . import learning_events as le
        from sqlalchemy import select
        room=db.get(Conversation,cid)
        if not room:raise HTTPException(404,'会话不存在')
        flag=payload.get('evaluation_only')
        if type(flag) is not bool:raise HTTPException(422,'请指定是否为测试会话')
        key='c:'+cid;row=db.get(AssistantRecordState,(room.user_id,key))
        if not row:row=AssistantRecordState(user_id=room.user_id,record_key=key,data={},updated=int(time.time()));db.add(row)
        capture=payload.get('capture_prompts')
        if capture is not None and (type(capture) is not bool or not flag):raise HTTPException(422,'提示词快照仅限管理员标记的测试会话')
        variant=payload.get('performance_variant')
        if variant is not None and (not flag or variant not in {'baseline','optimized'}):raise HTTPException(422,'性能对照仅限测试会话的baseline/optimized')
        row.data={**row.data,'evaluation_only':flag}
        if variant is not None:row.data={**row.data,'performance_variant':variant}
        if capture is not None:row.data={**row.data,'capture_prompts':capture}
        if not flag:row.data={k:v for k,v in row.data.items() if k not in {'performance_variant','capture_prompts','grouped_top_k'}}
        row.updated=int(time.time())
        events=list(db.scalars(select(AssistantRecordState).where(AssistantRecordState.user_id==room.user_id,AssistantRecordState.record_key.like(le.PREFIX+'%'))))
        changed=[]
        for event in events:
            if event.data.get('origin_record')==key and not event.data.get('deleted') and bool(event.data.get('evaluation_only'))!=flag:
                event.data={**event.data,'evaluation_only':flag,'revision':event.data.get('revision',1)+1,
                            'remote_status':'excluded_test' if flag else 'pending' if le.hm.enabled() else 'disabled'}
                changed.append(event.data['id'])
        db.commit()
        if not flag:
            for eid in changed:le.schedule(room.user_id,eid)
        return {'conversation_id':cid,'evaluation_only':flag,'events_updated':len(changed),'history_deleted':False}
    @app.get('/api/admin/eval/flow-diagnostics')
    def flow_diagnostics(request:Request,run:str|None=None,db=Depends(get_db)):
        administrator(request,db)
        from .flow_diagnostics import report
        return report(run)
    from fastapi import Depends,Request
    @app.get('/api/admin/eval/dashboard')
    def overview(request:Request,db=Depends(get_db)):
        administrator(request,db);return dashboard()
    @app.get('/api/admin/eval/cases')
    def dataset(request:Request,db=Depends(get_db)):
        administrator(request,db);return cases()
    @app.get('/api/admin/eval/corpus')
    def corpus(request:Request,db=Depends(get_db)):
        administrator(request,db)
        from . import course803,course803_search
        from .models import Document,DocumentChunk
        from sqlalchemy import select
        groups={};snapshots=course803_search.vectors()
        for doc in db.scalars(select(Document)):
            meta=course803.detail(db,doc)
            if meta.get('course_role') not in ('lecture','book'):continue
            group=groups.setdefault((doc.user_id,meta.get('course_module','other')),{'subject':meta.get('course_module'),'owner':doc.user_id,'documents':0,'pages_expected':0,'pages_with_text':0,'chunks':0,'vectors':0,'over_embedding_window':0,'over_context_window':0})
            chunks=list(db.scalars(select(DocumentChunk).where(DocumentChunk.document_id==doc.id)))
            group['documents']+=1;group['pages_expected']+=meta.get('page_count',0);group['pages_with_text']+=len({x.page for x in chunks if x.text.strip()})
            group['chunks']+=len(chunks);group['vectors']+=sum(course803_search.key(x.text) in snapshots for x in chunks)
            group['over_embedding_window']+=sum(len(x.text.strip())>900 for x in chunks)
            group['over_context_window']+=sum(len(x.text)>1800 for x in chunks)
        return {'groups':list(groups.values()),'notice':'有正文页比例不等于OCR准确率。向量覆盖按当前900字符嵌入指纹核对，不能替代切块质量评审。','reranker':'未加载独立重排模型；简单知识问答的DeepSeek上下文筛选'+('已启用' if settings.context_selection_enabled else '已关闭')}
    @app.get('/api/admin/eval/relevance')
    def relevance(request:Request,db=Depends(get_db)):
        administrator(request,db);path=directory()/'relevance-report.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status':'not_measured'}
    @app.post('/api/admin/eval/runs')
    def launch(payload:dict,request:Request,db=Depends(get_db)):
        administrator(request,db);return start(payload)
    @app.post('/api/admin/eval/aggregate')
    def aggregate(request:Request,db=Depends(get_db)):
        administrator(request,db);return aggregate_latest()
    @app.get('/api/admin/eval/runs/{rid}')
    def results(rid:str,request:Request,db=Depends(get_db)):
        administrator(request,db)
        with connect() as ledger:
            run=ledger.execute('SELECT * FROM runs WHERE id=?',(rid,)).fetchone()
            if not run:raise HTTPException(404,'测试批次不存在')
            reviews={r['case_id']:json.loads(r['data']) for r in ledger.execute('SELECT * FROM reviews WHERE run_id=?',(rid,))}
            rows=[result_with_review(r,reviews) for r in ledger.execute('SELECT * FROM results WHERE run_id=?',(rid,))]
        return {'run':{**dict(run),'config':json.loads(run['config']),'summary':json.loads(run['summary'])},'results':rows,'summary':summarize(rows)}
    @app.post('/api/admin/eval/runs/{rid}/stop')
    def stop(rid:str,request:Request,db=Depends(get_db)):
        administrator(request,db)
        with connect() as ledger:
            row=ledger.execute('SELECT status FROM runs WHERE id=?',(rid,)).fetchone()
            if not row:raise HTTPException(404,'测试批次不存在')
            ledger.execute("UPDATE runs SET status='cancelling' WHERE id=? AND status IN ('queued','running')",(rid,));ledger.commit()
        return {'status':'cancelling'}
    @app.put('/api/admin/eval/runs/{rid}/reviews/{cid}')
    def review(rid:str,cid:str,payload:dict,request:Request,db=Depends(get_db)):
        administrator(request,db)
        if payload.get('verdict') not in ('pass','fail','disputed') or not isinstance(payload.get('reason'),str) or len(payload['reason'])>4000:
            raise HTTPException(422,'请提供结论和判定理由')
        with connect() as ledger:
            row=ledger.execute('SELECT data FROM results WHERE run_id=? AND case_id=?',(rid,cid)).fetchone()
            if not row:raise HTTPException(404,'测试结果不存在')
            result=json.loads(row['data']);allowed={e['evidence_id'] for e in [*result.get('gold_evidence',[]),*result.get('evidence',[])]}
            labels=payload.get('relevance_labels',{})
            if not isinstance(labels,dict) or any(k not in allowed or type(v) is not int or v not in (0,1,2) for k,v in labels.items()):raise HTTPException(422,'检索相关性标注无效')
            reference=payload.get('reference_answer')
            if reference is not None and (not isinstance(reference,str) or len(reference)>12000):raise HTTPException(422,'标准答案格式无效')
            data={**{k:payload.get(k) for k in ('verdict','reason','reference_answer')},'relevance_labels':labels,'reviewer':'human_admin'}
            ledger.execute('INSERT OR REPLACE INTO reviews VALUES (?,?,?,?)',(rid,cid,json.dumps(data),time.time()));ledger.commit()
        return data
    @app.post('/api/admin/eval/cases/{cid}/apply-review')
    def apply_review(cid:str,payload:dict,request:Request,db=Depends(get_db)):
        administrator(request,db)
        with connect() as ledger:
            ledger.execute('BEGIN IMMEDIATE')
            if ledger.execute("SELECT 1 FROM runs WHERE status IN ('queued','running','cancelling')").fetchone():raise HTTPException(409,'测试运行中不能发布新的标注版本')
            row=ledger.execute('SELECT data FROM reviews WHERE run_id=? AND case_id=?',(str(payload.get('run_id','')),cid)).fetchone()
            if not row:raise HTTPException(404,'尚未保存复核')
            review=json.loads(row['data'])
            if review.get('reviewer')!='human_admin':raise HTTPException(409,'请先保存人工裁决，再发布新标准')
            if review['verdict']=='disputed':raise HTTPException(409,'争议样本不能发布为确定标准')
            dataset=cases();case=next((x for x in dataset['cases'] if x['id']==cid),None)
            if not case:raise HTTPException(404,'测试题不存在')
            prediction=ledger.execute('SELECT data FROM results WHERE run_id=? AND case_id=?',(str(payload.get('run_id','')),cid)).fetchone()
            if prediction and json.loads(prediction['data']).get('question')!=case.get('question'):
                raise HTTPException(409,'当前题目已变更，请对新版本执行并复核，不能把旧问题的裁决直接发布到新问题')
            archive=directory()/'datasets';archive.mkdir(exist_ok=True)
            old=json.dumps(dataset,ensure_ascii=False,indent=2)
            (archive/(hashlib.sha256(old.encode()).hexdigest()[:20]+'.json')).write_text(old,encoding='utf-8')
            reference=review.get('reference_answer')
            if reference and reference.strip():case['reference_answer']=reference.strip();case['expected_points']=[x.strip() for x in reference.splitlines() if x.strip()]
            if review.get('relevance_labels'):
                case['gold_relevant_ids']=[key for key,value in review['relevance_labels'].items() if value==2]
                case['relevance_labels']=review['relevance_labels']
                combined={e['evidence_id']:e for e in case.get('evidence',[])+review.get('additional_evidence',[])}
                case['evidence']=[combined[key] for key in case['gold_relevant_ids'] if key in combined]
            case.update(label_source='human_admin',label_status='reviewed',review_note=review['reason'])
            dataset['version']='review-'+str(int(time.time()))+'-'+uuid4().hex[:6]
            tmp=directory()/'dataset.pending.json';tmp.write_text(json.dumps(dataset,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(directory()/'dataset.json')
        return {'version':dataset['version'],'case_id':cid}
