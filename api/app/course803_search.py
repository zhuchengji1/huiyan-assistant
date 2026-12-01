"""Huiyan-only BM25 + Qwen3 RRF over the caller's 803 course documents."""
import hashlib
import math
import os
import sqlite3
import time
import re
from collections import Counter, defaultdict
from functools import lru_cache
from types import SimpleNamespace

import httpx
import numpy as np
from sqlalchemy import select

from .course803 import detail, directory, word_tokens
from .config import settings
from . import reranking
from .models import DocumentChunk

MODEL = 'qwen3-embedding:0.6b'
EMBED_URL = os.environ.get('HUIYAN_EMBED_URL','http://127.0.0.1:11434/api/embed')

# Course terminology, applied equally to every query; never read eval labels.
TERMS={'leveling':'水准测量','levelling':'水准测量','spatial resolution':'空间分辨率',
       'radiometric resolution':'辐射分辨率','buffer analysis':'缓冲区分析',
       'overlay analysis':'叠置分析','central projection':'中心投影'}

def lexical_query(question):
    additions=[chinese for english,chinese in TERMS.items() if re.search(r'(?<![a-z])'+re.escape(english)+r'(?![a-z])',question,re.I)]
    return question+(' '+ ' '.join(additions) if additions else '')


def passage(text):
    return text.strip()[:900]


def key(text):
    return hashlib.sha256(passage(text).encode()).hexdigest()


@lru_cache(maxsize=1)
def vector_snapshot(path, updated):
    with sqlite3.connect(path) as db:
        return {row[0]: np.frombuffer(row[1], dtype='<f4') for row in db.execute('SELECT key, vector FROM vectors')}


def vectors():
    path = directory()/'vectors.sqlite3'
    if not path.exists():
        return {}
    try:
        return vector_snapshot(str(path), path.stat().st_mtime_ns)
    except (sqlite3.Error, OSError):
        return {}


@lru_cache(maxsize=2048)
def heading_terms(heading):
    return frozenset(word_tokens(heading[:240]))


@lru_cache(maxsize=96)
def book_sections(title, preview_path, storage_path, version, count):
    from .practice_scope import book_chapters

    doc=SimpleNamespace(title=title,preview_path=preview_path,storage_path=storage_path)
    return tuple(chapter for chapter in book_chapters(doc,count) if chapter['title']!='全书')


def bm25(rows, question, *, headings=None, chapters=None):
    query = set(word_tokens(lexical_query(question)))
    if not query or not rows:
        return []
    documents = [Counter(word_tokens(row.text[:8000])) for row in rows]
    lengths = [sum(counts.values()) for counts in documents]
    average = max(1, sum(lengths)/len(lengths))
    frequency = Counter(term for counts in documents for term in query.intersection(counts))
    weights = {term: math.log1p((len(rows)-count+.5)/(count+.5)) for term,count in frequency.items()}
    ranking = []
    for row,counts,length in zip(rows,documents,lengths):
        factor = 1.2*(.25+.75*length/average)
        score = sum(weights[term]*counts[term]*2.2/(counts[term]+factor) for term in query.intersection(counts))
        if score > 0:
            if headings is not None:
                title=headings[row.document_id]
                section=(row.section or '').strip()
                if not section or section==title:
                    section=(chapters or {}).get((row.document_id,row.page),'')
                title_match=len(query & heading_terms(title))/len(query)
                section_match=len(query & heading_terms(section))/len(query) if section!=title else 0
                score *= 1 + .25*title_match + .35*section_match
            ranking.append((score,row.id))
    return [row_id for _,row_id in sorted(ranking,reverse=True)[:64]]


async def search(db, docs, question, page, *, top_k=None, owner=None, tier=None):
    if top_k is None:top_k=16 if reranking.enabled() else 6
    if type(top_k) is not int or not 1<=top_k<=64:raise ValueError('top_k must be 1..64')
    start = time.monotonic()
    stmt = select(DocumentChunk).where(DocumentChunk.document_id.in_(docs))
    if page is not None:
        stmt = stmt.where(DocumentChunk.page == page)
    rows = list(db.scalars(stmt))
    headings=None
    chapters={}
    if settings.lexical_heading_boost:
        headings={key:(doc.title or '').strip() for key,doc in docs.items()}
        for doc in docs.values():
            if doc.media_type!='application/pdf':
                continue
            count=detail(db,doc).get('page_count',0)
            if not isinstance(count,int) or count<1:
                continue
            for chapter in book_sections(doc.title,doc.preview_path,doc.storage_path,doc.version,count):
                for number in range(chapter['start'],chapter['end']+1):
                    chapters[doc.id,number]=chapter['title']
    lexical = bm25(rows, question, headings=headings, chapters=chapters)
    dense = []
    cached = vectors()
    available = [(row.id,cached[key(row.text)]) for row in rows if key(row.text) in cached]
    dense_status='no_indexed_vectors';dense_error=None
    if available:
        try:
            async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
                response = await client.post(EMBED_URL,json={'model':MODEL,'input':'Instruct: 检索支持测绘与地理信息专业课问题的资料。\nQuery: '+question[:900],
                                                           'options':{'num_ctx':768}})
                response.raise_for_status()
                query = np.asarray(response.json()['embeddings'][0], dtype=np.float32)
            scores = np.stack([v for _,v in available]) @ query
            dense = [available[i][0] for i in np.argsort(-scores)[:64] if scores[i] > .15]
            dense_status='ready' if dense else 'no_candidates_above_threshold'
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as exc:
            dense_status='failed';dense_error=type(exc).__name__
    fusion = defaultdict(float)
    for rankings in (lexical,dense):
        for rank,item in enumerate(rankings,1):
            fusion[item] += 1/(60+rank)
    selected = sorted(fusion,key=fusion.get,reverse=True)
    by_id = {row.id:row for row in rows}
    # A single-route first place must reach reranking even if two weak route
    # matches accumulate a higher RRF score. Keep route quotas BEFORE truncation.
    candidate_ids=list(dict.fromkeys([*lexical[:4],*dense[:4],*selected]))[:max(top_k,32)] if reranking.enabled() else selected
    evidence = []
    fingerprints = set()
    for cid in candidate_ids:
        row = by_id[cid]
        fingerprint = key(row.text)
        if fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        doc = docs[row.document_id]
        evidence.append({'evidence_id':row.id,'document_id':doc.id,'title':doc.title,'version':doc.version,
                         'physical_page':row.page,'text':row.text[:1800],'source':'huiyan803',
                         'lexical_rank':lexical.index(cid)+1 if cid in lexical else None,
                         'vector_rank':dense.index(cid)+1 if cid in dense else None,'rrf_score':fusion[cid]})
        if not reranking.enabled() and len(evidence)==top_k:
            break
    ranked,rerank_trace=await reranking.rank(question,evidence,owner=owner,**({'tier':tier} if tier else {}))
    evidence=ranked[:top_k]
    return evidence, {'engine':('huiyan803_bm25_qwen_rrf' if dense else 'huiyan803_bm25')+('_rerank' if rerank_trace['status']=='ready' else ''),
                      'rerank':rerank_trace,'candidate_policy':'route_top4_each_then_rrf_32' if reranking.enabled() else 'rrf_only',
                      'lexical_policy':'body_title_section_boost' if headings is not None else 'body_bm25',
                      'chapter_labeled_chunks':sum((row.document_id,row.page) in chapters for row in rows),
                      'eligible_chunks':len(rows),'vector_coverage':len(available),'lexical_candidates':len(lexical),
                      'dense_status':dense_status,'dense_error':dense_error,'query_original':question,
                      'lexical_query':lexical_query(question),'embedding_chars':900,'context_chars':1800,
                      'vector_candidates':len(dense),'rankings':{'bm25':lexical[:20],'dense':dense[:20],'rrf':selected[:64],
                                                               **({'rerank':[e['evidence_id'] for e in ranked]} if rerank_trace['status']=='ready' else {})},
                      'candidate_rankings':{'bm25':lexical,'dense':dense,'rrf':selected[:64]},
                      'total_ms':round((time.monotonic()-start)*1000,2)}
