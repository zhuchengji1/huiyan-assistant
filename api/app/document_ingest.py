"""Classify uploaded course material and extend the existing local vector index."""
from contextlib import closing
import re
import sqlite3
import time
import unicodedata

import httpx
import numpy as np

from .course803 import directory
from .course803_search import EMBED_URL, MODEL, key, passage

SIGNALS={
    'survey':('数字地形测量','地形测量','测量学','测绘工程','水准测量','控制测量','导线测量','全站仪','地形图测绘','碎部测量','大比例尺地形图','测量坐标系'),
    'gis':('地理信息系统','空间数据库','拓扑关系','空间分析','空间数据模型','矢量数据','叠置分析','地理信息科学'),
    'remote':('遥感原理','遥感概论','遥感图像','遥感影像','遥感物理','电磁波谱','遥感平台','遥感传感器','辐射定标','光谱特征'),
    'photo':('摄影测量','共线方程','相对定向','后方交会','立体像对','空中三角测量','像片定向','像点坐标'),
}


def classify(title, media, headings, text):
    title=unicodedata.normalize('NFKC',title)
    body=unicodedata.normalize('NFKC','\n'.join(headings)+'\n'+text)
    if re.search(r'个人笔记|学习笔记|课程笔记|实验手册|真题|试卷',title):
        return {'status':'excluded','method':'local_rules'}
    scores={}
    for subject,terms in SIGNALS.items():
        title_matches=[term for term in terms if term in title]
        body_matches=[term for term in terms if term in body]
        scores[subject]=(8*bool(title_matches)+min(2,len(title_matches))+min(6,len(body_matches)),
                         list(dict.fromkeys(title_matches+body_matches)))
    order=sorted(scores,key=lambda subject:scores[subject][0],reverse=True)
    subject,second=order[:2]
    score,matched=scores[subject]
    if score<3 or score-scores[second][0]<2:
        return {'status':'unclassified','method':'local_rules'}
    chapters=sum(bool(re.match(r'^\s*第\s*[一二三四五六七八九十\d]+\s*章',heading)) for heading in headings)
    book=media!='.pptx' and (chapters>=2 or bool(re.search(r'ISBN\s*[:：]?\s*\d|出版社|教材|第\s*\d+\s*版',title+'\n'+body[:4500],re.I)))
    return {'status':'matched','method':'local_rules','module':subject,'role':'book' if book else 'lecture','signals':matched[:8]}


def index_pages(texts, progress):
    entries={key(text):passage(text) for text in texts if text.strip()}
    if not entries:
        raise ValueError('提取后没有可向量化的正文')
    path=directory()/'vectors.sqlite3'
    path.parent.mkdir(parents=True,exist_ok=True)
    start=time.perf_counter()
    with closing(sqlite3.connect(path,timeout=30)) as db, httpx.Client(timeout=120,trust_env=False) as client:
        db.execute('CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
        pending=[(k,text) for k,text in entries.items() if db.execute('SELECT 1 FROM vectors WHERE key=?',(k,)).fetchone() is None]
        stats={'model':MODEL,'total':len(entries),'cached':len(entries)-len(pending),'embedded':0,'requests':0,'input_tokens':0}
        progress(stats)
        for offset in range(0,len(pending),12):
            batch=pending[offset:offset+12]
            response=client.post(EMBED_URL,json={'model':MODEL,'input':[text for _,text in batch],
                                  'options':{'num_ctx':768},'truncate':True})
            response.raise_for_status()
            output=response.json()
            vectors=np.asarray(output['embeddings'],dtype='<f4')
            if vectors.shape!=(len(batch),1024) or not np.isfinite(vectors).all():
                raise ValueError('向量数量或维度不匹配')
            db.executemany('INSERT OR IGNORE INTO vectors (key,vector) VALUES (?,?)',
                           [(entry[0],vector.tobytes()) for entry,vector in zip(batch,vectors)])
            db.commit()
            stats['embedded']+=len(batch)
            stats['requests']+=1
            count=output.get('prompt_eval_count')
            stats['input_tokens']=stats['input_tokens']+count if type(count) is int and stats['input_tokens'] is not None else None
            progress(stats)
    return {**stats,'seconds':round(time.perf_counter()-start,2),'vector_bytes':len(entries)*1024*4}
