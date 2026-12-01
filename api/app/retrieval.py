"""Owner-scoped adapter for the existing textbook vectors and RRF ranking."""
import time
import httpx
from sqlalchemy import select
from .config import settings
from .models import Document
from .platform_models import Task
from .ai import retrieve as lexical_retrieve, ModelUnavailable
from . import course803, course803_search

async def call_rrf(payload):
    config=settings.retrieval
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(210,connect=5),trust_env=False) as client:
            response=await client.post(config['url'].rstrip('/')+'/retrieve',json=payload,headers={'Authorization':'Bearer '+config.get('token','')})
            response.raise_for_status()
            value=response.json()
            if not isinstance(value,dict) or not isinstance(value.get('chunks'),list):raise ValueError('invalid response')
            return value
    except (httpx.HTTPError,ValueError,KeyError):
        raise ModelUnavailable('RRF 检索服务或其向量/重排依赖暂不可用，本轮未切换为普通关键词回答。请稍后重试。') from None

async def retrieve_with_trace(db,uid,question,scope,page=None,*,tier=None):
    started=time.monotonic()
    docs={d.id:d for d in db.scalars(select(Document).where(Document.user_id==uid,Document.id.in_(scope)))}
    if set(docs)!=set(scope):raise ModelUnavailable('资料范围包含不存在或无权访问的文档')
    if course803.active() and docs:
        allowed = {did: doc for did, doc in docs.items()
                   if course803.detail(db, doc).get('course_role') in {'lecture', 'book'}}
        if set(allowed) != set(docs):
            raise ModelUnavailable('专业课问答范围只能使用 803 课件和教材')
        return await course803_search.search(db, allowed, question, page, owner=uid,**({'tier':tier} if tier else {}))
    if not settings.legacy_bridge_enabled:
        evidence=lexical_retrieve(db,uid,question,scope,page)
        return evidence,{'engine':'local_lexical','reason':'huiyan_legacy_bridge_disabled',
                         'selected_ids':[e['evidence_id'] for e in evidence],
                         'total_ms':round((time.monotonic()-started)*1000,2)}
    config=settings.retrieval
    mapped={};local=[]
    for did,doc in docs.items():
        task=db.scalar(select(Task).where(Task.document_id==did,Task.user_id==uid,Task.category=='document').order_by(Task.created.desc()))
        detail=(task.detail or {}) if task else {}
        if config.get('url') and detail.get('source_dataset_id')==config.get('dataset_id') and detail.get('source_document_id') in config.get('allowed_document_ids',[]) and detail.get('version')==doc.version:
            mapped[detail['source_document_id']]=(doc,detail)
        else:local.append(did)
    if not mapped:
        evidence=lexical_retrieve(db,uid,question,scope,page)
        return evidence,{'engine':'local_lexical','reason':'selected_documents_have_no_vector_mapping','selected_ids':[e['evidence_id'] for e in evidence],'total_ms':round((time.monotonic()-started)*1000,2)}
    if len(question)>2000:raise ModelUnavailable('RRF 查询最多2000字，请保留核心问题；选区和历史仍会分别传给回答模型。')
    payload={'question':question,'document_ids':sorted(mapped),'recall_each':config.get('recall_each',50),'rerank_count':config.get('rerank_count',64),'top_n':4 if local else 6}
    if page is not None:payload['page_numbers']=[page]
    result=await call_rrf(payload)
    evidence=[];excluded=[]
    for chunk in result['chunks']:
        source_id=chunk.get('document_id')
        if source_id not in mapped or chunk.get('dataset_id')!=config['dataset_id']:
            raise ModelUnavailable('RRF 返回了范围之外的证据，已停止本轮回答。')
        doc,detail=mapped[source_id]
        pages=chunk.get('page_numbers',[])
        valid=[p for p in pages if type(p) is int and 1<=p<=detail.get('page_count',0)]
        if page is not None:valid=[p for p in valid if p==page]
        if not valid:
            excluded.append({'chunk_id':chunk.get('chunk_id'),'reason':'no_valid_physical_page'});continue
        content=str(chunk.get('content','')).strip()
        if not content:continue
        evidence.append({'evidence_id':str(chunk['chunk_id']),'document_id':doc.id,'version':doc.version,'physical_page':valid[0],
                         'physical_pages':valid,'title':doc.title,'text':content[:1800],'source':'rrf','source_document_id':source_id,
                         'lexical_rank':chunk.get('lexical_rank'),'vector_rank':chunk.get('vector_rank'),
                         'rrf_score':chunk.get('rrf_score'),'rerank_score':chunk.get('rerank_score')})
    if local:evidence.extend(lexical_retrieve(db,uid,question,local,page)[:2])
    # RRF already deduplicates chunk IDs. The adapter bounds actual model input.
    evidence=list({e['evidence_id']:e for e in evidence}.values())[:6]
    trace={'engine':'rrf_rerank' if not local else 'rrf_and_unindexed_local','counts':result.get('counts',{}),
           'diagnostics':result.get('diagnostics',{}),'upstream_document_ids':sorted(mapped),'local_document_ids':local,
           'page_scope':payload.get('page_numbers'),'adapter_exclusions':excluded,'model_evidence_ids':[e['evidence_id'] for e in evidence],
           'total_ms':round((time.monotonic()-started)*1000,2)}
    return evidence,trace
