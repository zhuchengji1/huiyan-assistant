"""Owner-scoped text reranking through the existing local Xinference service."""
import asyncio
import hashlib
from collections import OrderedDict
import math
import os
import re
import time
import weakref
import httpx
from .config import settings
from .ai import ModelUnavailable

_gates=weakref.WeakKeyDictionary()

def enabled():return settings.rerank.get('enabled') is True

def hosted_config():
    url=os.getenv('HUIYAN_ALIYUN_RERANK_URL','')
    key=os.getenv('DASHSCOPE_API_KEY','').strip()
    if not key or not re.fullmatch(r'https://[a-z0-9-]+\.cn-beijing\.maas\.aliyuncs\.com/compatible-api/v1/reranks',url):
        return None
    return {'url':url,'key':key,'model':'qwen3.7-text-rerank','timeout':12}


async def _rank_uncached(question,rows,*,hosted=None):
    if not enabled():return rows,{'status':'disabled','service_called':False}
    if not rows:return [],{'status':'not_needed','service_called':False,'input_count':0}
    started=time.monotonic();cfg=hosted or settings.rerank
    loop=asyncio.get_running_loop()
    gate=_gates.setdefault(loop,asyncio.Semaphore(2))
    try:
        queued=time.monotonic()
        async with gate:
            service_started=time.monotonic()
            queue_ms=round((service_started-queued)*1000,2)
            async with httpx.AsyncClient(timeout=httpx.Timeout(cfg.get('timeout',60),connect=5),trust_env=False) as client:
                response=await client.post(cfg['url'],headers={'Authorization':'Bearer '+cfg['key']} if hosted else None,json={'model':cfg['model'],'query':question[:2000],
                    'documents':[row['text'][:1800] for row in rows],'top_n':len(rows),'return_documents':False})
                response.raise_for_status();data=response.json()
        results=data.get('results') if isinstance(data,dict) else None
        if not isinstance(results,list) or len(results)!=len(rows):raise ValueError('incomplete_rerank_results')
        indices=[]
        for result in results:
            i=result.get('index') if isinstance(result,dict) else None
            score=result.get('relevance_score') if isinstance(result,dict) else None
            if type(i) is not int or not 0<=i<len(rows) or type(score) not in (int,float) or not math.isfinite(score):raise ValueError('invalid_rerank_result')
            indices.append(i)
        if len(set(indices))!=len(rows):raise ValueError('duplicate_rerank_index')
        ordered=sorted(results,key=lambda x:(-x['relevance_score'],x['index']))
        ranked=[{**rows[x['index']],'rerank_score':float(x['relevance_score']),'rerank_rank':i} for i,x in enumerate(ordered,1)]
        return ranked,{'status':'ready','service_called':True,'model':cfg['model'],'input_count':len(rows),
                       'elapsed_ms':round((time.monotonic()-started)*1000,2),'queue_ms':queue_ms,'service_ms':round((time.monotonic()-service_started)*1000,2),
                       'input_ids':[e['evidence_id'] for e in rows],
                       'ranked':[{'evidence_id':e['evidence_id'],'score':e['rerank_score'],'rank':e['rerank_rank']} for e in ranked]}
    except (httpx.HTTPError,ValueError,KeyError,TypeError) as exc:
        error=ModelUnavailable('本地Qwen重排服务未完成，已停止本轮检索；请确认Xinference模型已加载后重试。',
                               code='rerank_unavailable',retryable=True)
        error.diagnostics={'component':'rerank','error_type':type(exc).__name__,'model':cfg.get('model'),
            'input_count':len(rows),'elapsed_ms':round((time.monotonic()-started)*1000,2),
            'queue_ms':locals().get('queue_ms'),'service_elapsed_ms':round((time.monotonic()-service_started)*1000,2) if 'service_started' in locals() else None}
        raise error from exc


from .performance import AsyncCache,enabled as performance_enabled
_batch_cache=AsyncCache(capacity=128,ttl=600)
_pair_scores=weakref.WeakKeyDictionary()

async def rank(question,rows,*,owner=None,tier=None):
    if tier=='extreme' and enabled() and rows and (hosted:=hosted_config()):
        try:
            ranked,trace=await _rank_uncached(question,rows,hosted=hosted)
            return ranked,{**trace,'provider':'aliyun','requested_provider':'aliyun'}
        except ModelUnavailable as exc:
            ranked,trace=await rank(question,rows,owner=owner)
            return ranked,{**trace,'provider':'local','requested_provider':'aliyun',
                           'hosted_fallback':exc.diagnostics.get('error_type','unavailable'),
                           'hosted_elapsed_ms':exc.diagnostics.get('elapsed_ms')}
    return await rank_local(question,rows,owner=owner)


async def rank_local(question,rows,*,owner=None):
    if not owner or not enabled() or not rows or not performance_enabled('rerank_cache'):
        return await _rank_uncached(question,rows)
    started=time.monotonic();cfg=settings.rerank
    store=_pair_scores.setdefault(asyncio.get_running_loop(),OrderedDict())
    prefix=(owner,cfg.get('url'),cfg.get('model'),question[:2000])
    texts=[row['text'][:1800] for row in rows]
    hashes=[hashlib.sha256(text.encode()).hexdigest() for text in texts]
    scores={};missing={};now=time.monotonic();hits=0
    for digest,text in zip(hashes,texts):
        key=(*prefix,digest);cached=store.get(key)
        if cached and now-cached[0]<600:
            scores[digest]=cached[1];hits+=1;store.move_to_end(key)
        else:
            store.pop(key,None);missing.setdefault(digest,text)
    trace={'service_called':False,'queue_ms':0,'service_ms':0};batch_cache='not_needed'
    if missing:
        digests=list(missing)
        async def compute():
            batch=[{'evidence_id':digest,'text':missing[digest]} for digest in digests]
            ranked,raw=await _rank_uncached(question,batch)
            return {'scores':{r['evidence_id']:r['rerank_score'] for r in ranked},'trace':raw,'computed_at':time.monotonic()}
        result,batch_cache=await _batch_cache.get((*prefix,tuple(digests)),compute)
        trace=result['trace'];scores.update(result['scores'])
        for digest,score in result['scores'].items():store[(*prefix,digest)]=(result['computed_at'],score)
        while len(store)>8192:store.popitem(last=False)
    ordered=sorted(range(len(rows)),key=lambda i:(-scores[hashes[i]],i))
    ranked=[{**rows[i],'rerank_score':scores[hashes[i]],'rerank_rank':rank} for rank,i in enumerate(ordered,1)]
    actual=bool(missing and batch_cache=='miss')
    return ranked,{'status':'ready','model':cfg['model'],'input_count':len(rows),'unique_count':len(set(hashes)),
        'cache_hits':hits,'sent_count':len(missing) if actual else 0,'cache':batch_cache,
        'service_called':actual,'elapsed_ms':round((time.monotonic()-started)*1000,2),
        'queue_ms':trace.get('queue_ms',0) if actual else 0,'service_ms':trace.get('service_ms',0) if actual else 0,
        'input_ids':[e['evidence_id'] for e in rows],
        'ranked':[{'evidence_id':r['evidence_id'],'score':r['rerank_score'],'rank':r['rerank_rank']} for r in ranked]}
