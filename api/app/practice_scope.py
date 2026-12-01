"""Material ranges and paper blueprints for 803 practice."""
from .ai import model_task
import re
import json
from collections import defaultdict
from uuid import uuid4

import fitz
from fastapi import HTTPException

from . import course803, scoring_scope
from .course803_search import bm25
from .home import TARGET

LIMIT = 10
RECENT_YEAR = 2026
# Reviewed against the table of contents and PDF page positions.
REMOTE_CHAPTERS = [
    (12,'概论'), (22,'遥感物理基础'), (37,'遥感平台'), (51,'传感器'),
    (65,'遥感数据传输与遥感图像特征'), (80,'遥感数字图像处理'), (96,'遥感图像的目视解译'),
    (111,'遥感图像的计算机分类'), (127,'植被遥感'), (136,'土地遥感'), (147,'水体遥感'),
    (155,'其他遥感应用'), (172,'遥感技术在中学地理教学中的应用'), (176,'中学遥感技术综合实验设计'),
]

_recall_path=course803.directory()/'paper-recalls.json'
_recalls=json.loads(_recall_path.read_text(encoding='utf-8')) if _recall_path.exists() else {}
_recalls['RECALL_ADDITIONS']={int(year):items for year,items in _recalls.get('RECALL_ADDITIONS',{}).items()}

# 2026 recall paper. Surviving choices are preserved when complete.
RECENT = _recalls.get('RECENT', [])
















def book_chapters(doc, count):
    if '14327872' in doc.title:
        headings = REMOTE_CHAPTERS
    else:
        path = doc.preview_path or doc.storage_path
        try:
            with fitz.open(path) as pdf:
                headings = [(page, title.strip()) for _, title, page in pdf.get_toc()
                            if re.match(r'^\s*第\s*[零一二三四五六七八九十\d]+\s*章', title)]
        except (RuntimeError, ValueError, OSError):
            headings = []
    headings = sorted({page:title for page,title in headings if 1<=page<=count}.items())
    return [{'title':title,'start':page,'end':headings[i+1][0]-1 if i+1<len(headings) else count}
            for i,(page,title) in enumerate(headings)] or [{'title':'全书','start':1,'end':count}]


def outline():
    return {'year':TARGET['year'],'formats':TARGET['formats'],
            'weights':{key:row['weight'] for key,row in zip(course803.MODULES,TARGET['modules'])},
            'url':next(s['url'] for s in TARGET['sources'] if s['title']=='803考试大纲')}


RECALL_ADDITIONS = _recalls.get('RECALL_ADDITIONS', {})





















SIMULATION_TOPICS = {
    'gis': ('空间数据结构','地理信息系统功能','空间数据质量','空间分析','空间数据库','地图可视化'),
    'photo': ('摄影测量基本原理','数字摄影测量方法'),
    'remote': ('遥感电磁辐射与成像','遥感图像处理与分类'),
    'survey': ('测量基准与误差','数字地形测量与成果应用'),
}


RECALL_SEARCH_TERMS = _recalls.get('RECALL_SEARCH_TERMS', {})







def paper_slots(mode, year):
    points = {'single':5,'short':15,'essay':30}
    if mode=='simulation':
        # 6 choice, 6 short and 1 essay from the latest recall structure.
        slots=[]
        for index,kind in enumerate(('single','short')):
            for module,topics in SIMULATION_TOPICS.items():
                midpoint=len(topics)//2
                for topic in (topics[:midpoint] if index==0 else topics[midpoint:]):
                    slots.append({'module':module,'kind':kind,'points':points[kind],'topic':topic})
        return slots+[{'module':'','kind':'essay','points':30,
                       'topic':'城市空间信息 获取 遥感 摄影测量 地理信息系统 综合应用'}]
    if type(year) is not int:
        return []
    if year==RECENT_YEAR:
        return [{'module':module,'kind':kind,'prompt':prompt,'options':options,'points':points[kind],
                 'source':f'{year}.docx','origin':'AI补全' if kind=='single' and options is None else '真题回忆',
                 'topic':RECALL_SEARCH_TERMS.get(prompt,prompt)}
                for module,kind,prompt,options in RECENT]
    kinds={'名词解释':'definition','论述':'essay','综合':'essay'}
    slots=[{'module':module,'kind':kind,'prompt':prompt,'options':options,'points':points[kind],
            'source':f'{year}.docx','origin':'AI补全' if kind=='single' else '真题回忆'}
           for module,kind,prompt,options in RECALL_ADDITIONS.get(year,[])]
    for item in course803.bank()['items']:
        if item['year']!=year or item['topic']=='拓扑关系':
            continue
        kind=kinds.get(item['format'],'short')
        slots.append({'module':item['module'],'kind':kind,'prompt':item['prompt'],'options':None,
                      'points':points[kind] if year in RECALL_ADDITIONS else 10,
                      'source':item['source'],'origin':'已收录真题'})
    order={'single':0,'definition':1,'short':2,'essay':3}
    return sorted(slots,key=lambda slot:order[slot['kind']])


def network_analysis_evidence(db, sections):
    evidence=[]
    found=set()
    for doc, lo, hi in sections:
        pages = (36, 50, 51) if '地理空间查询与分析（二）' in doc.title else (198,) if '地理信息系统教程' in doc.title else ()
        for page in pages:
            if not lo <= page <= hi or page in found:
                continue
            row=db.scalar(course803.select_chunks(doc.id,page,page))
            if row and row.text.strip():
                found.add(page)
                evidence.append({'evidence_id':row.id,'document_id':doc.id,'version':doc.version,
                                 'physical_page':page,'title':doc.title,'text':row.text[:1800]})
    return evidence if found=={36,50,51,198} else []


def reviewed_original_reference(question):
    """Use the reviewed rubrics for known 2025 questions."""
    if (question.get('type'), question.get('paper_source')) != ('short', '2025.docx') \
            or question.get('ungraded') or not question.get('evidence_ids'):
        return question
    if question.get('prompt') == '数据误差类型':
        points = [
            '几何误差（位置误差、空间位置偏差等同义表述）',
            '属性误差（属性或分类错误等同义表述）',
            '时间误差（时相或时效误差等同义表述）',
            '逻辑误差（逻辑不一致或拓扑关系错误等同义表述）',
        ]
        answer = '几何误差、属性误差、时间误差和逻辑误差。'
        explanation = '每答对一类给该类分值，接受含义明确的同义表述。教材随后讨论哪两类影响较大，这是延伸说明。'
        weights = [question['points'] / 4] * 4
    elif question.get('prompt') == '网络分析定义和方法':
        points = [
            '定义要素一（对象）：以由节点与边组成、相互连通的空间网络为对象。',
            '定义要素二（分析目的）：研究空间网络的通行、可达性、资源流动或分配，表达其中一种分析或优化目的即可。',
            '路径分析：如最短或最低成本路径。Dijkstra 是其求解方法，提到算法本身不再单独计分。',
            '设施与布局分析：如最佳布局中心、选址分配或最近设施分析。',
            '流量或可达性分析：如网络流量、服务区分析；同层级、独立且有资料依据的等价方法也可计入。',
        ]
        answer = ('网络分析研究网络状态及资源在网络上的流动和分配，用于优化网络结构、通行和资源配置。'
                  '常见方法有最优路径分析、设施选址与分配、流量分析，也可以分析最近设施和服务区。')
        explanation = '题干要求定义和分析方法。建立拓扑、设置阻抗、指定起终点和确定优化目标属于实施过程。'
        weights = [question['points'] * part / 15 for part in (2, 3, 3.5, 3.5, 3)]
    elif question.get('prompt') == '单像前方交会定义和步骤':
        points = [
            '定义要素一：由单幅像片的像点与已知摄影几何确定地面投影射线。',
            '定义要素二：单像缺少深度约束，须用已知高程面、DEM 等约束才能唯一定位地面点。',
            '步骤一：量测同一像点的像坐标，利用内方位恢复像空间方向。',
            '步骤二：利用外方位将方向变换到地面坐标系，以摄影中心建立投影射线。',
            '步骤三：将投影射线与给定高程面或地形相交，求出地面三维坐标。',
        ]
        answer = '测得单张影像的像点坐标，按内、外方位建立地面投影射线，与已知高程面或 DEM 求交。'
        explanation = '原题回忆措辞有歧义。课件明确单张像片提供两个方程，不能独自解出三维坐标；单像做法需外部约束。'
        weights = [question['points'] / 5] * 5
    elif question.get('prompt') == '地理数据的来源和收集方法':
        points = [
            '数据来源：指出直接观测来源，例如野外实测、空间定位、航空摄影或卫星遥感。',
            '数据来源：指出已有资料来源，例如地图、统计资料、数字数据或共享空间数据库。',
            '收集方法：野外实测、定位或调查。',
            '收集方法：摄影测量或遥感影像获取与处理。',
            '收集方法：获取或转换已有数据，例如扫描数字化、键盘录入或数据交换。',
        ]
        answer = ('来源包括野外实测、定位与遥感观测，以及已有地图、统计、数字与共享资料。'
                  '收集方法包括实测调查、摄影测量或遥感、扫描数字化、录入或数据交换。')
        explanation = '依据课件的资料来源与方法分类逐项给分，两类要求各自计分。数据质量检查和入库可作为复习补充。'
        weights = [question['points'] / 5] * 5
    else:
        return question
    groups = {
        '数据误差类型': ['误差类型'] * 4,
        '网络分析定义和方法': ['定义'] * 2 + ['分析方法'] * 3,
        '单像前方交会定义和步骤': ['定义'] * 2 + ['步骤'] * 3,
        '地理数据的来源和收集方法': ['数据来源'] * 2 + ['收集方法'] * 3,
    }[question['prompt']]
    group_ids = {name: str(i) for i, name in enumerate(dict.fromkeys(groups), 1)}
    return {**question, 'answer': answer, 'explanation': explanation, 'scoring_points': points,
            'rubric': [{'id': str(i), 'point': point, 'weight': weight, 'group_id':group_ids[group], 'requirement':group}
                       for i, (point, weight, group) in enumerate(zip(points, weights, groups, strict=True), 1)],
            'scoring_scope_version': scoring_scope.VERSION}


def original_question(slot):
    awaiting_options=slot['kind']=='single' and not slot['options']
    return {'id':str(uuid4()),'type':slot['kind'],'prompt':slot['prompt'],'options':slot['options'] or [],
            'points':slot['points'],'answer':None,'evidence_ids':[],
            'origin':'选项待补全' if awaiting_options else slot['origin'],
            'paper_source':slot['source'],'reference_pending':True,'awaiting_options':awaiting_options,
            'original_slot':slot}


def ungraded_original(slot):
    options=slot['options'] or []
    kind='short' if slot['kind']=='single' and not options else slot['kind']
    origin='选项缺失 · 按简答作答' if kind!=slot['kind'] else '真题原文 · 暂缺参考答案'
    return {'id':str(uuid4()),'type':kind,'prompt':slot['prompt'],'options':options,
            'points':slot['points'],'answer':None,'evidence_ids':[],'ungraded':True,
            'origin':origin,'paper_source':slot['source']}


@model_task('original_reference')
async def prepare_original(model,slot,evidence,correction):
    kind=slot['kind']
    raw=await model(
        '给历年真题拟写参考答案。保留原题考查意图，只按给定教材证据回答；参考答案是AI拟写。'
        '给定选项时须沿用顺序和文字，选择题没有完整选项时可按原考点补写四个互斥选项，仅一个正确。'
        '简答写1至8个可独立给分的要点，论述写2至6个。先识别题干要求的作答动作。'
        '名词解释或定义按原文明确的对象、核心机制、必要条件或目标拆点，该题可以有多个定义分。'
        '仅列类型、组成或条目的题，一类或一项是一个得分点，列对名称即可。原文的例子、影响大小或额外解释可以写入解析，题干未要求时不能给它们单独设分。'
        '解析不超过120字，只写引用原文明确支持的结论。'
        '不要恢复未留存的分值、题干或图表。输出 {"questions":[{"type":"指定题型","prompt":"原题干",'
        '"options":[],"answer":"参考答案，选择题使用从0开始的索引数组","explanation":"解析",'
        '"scoring_points":["独立要点"],"evidence_ids":["证据ID"]}]}。',
        {'type':kind,'prompt':slot['prompt'],'options':slot['options'],'evidence':evidence,'previous_issue':correction})
    if isinstance(raw,dict) and isinstance(raw.get('questions'),list):
        for question in raw['questions']:
            if isinstance(question,dict):
                question['prompt']=slot['prompt']
                if slot['options'] is not None:
                    if question.get('options')!=slot['options']:
                        from .ai import ModelUnavailable
                        raise ModelUnavailable('模型改变了原题选项顺序或内容')
    return raw


def ranked_evidence(db, sections, query, index, limit=6):
    rows, groups = {}, defaultdict(list)
    for doc,start,end in sections:
        for row in db.scalars(course803.select_chunks(doc.id,start,end)):
            if row.id not in rows:
                rows[row.id] = (doc,row)
                groups[doc.id].append(row.id)
    if not rows:
        raise HTTPException(409,'这个范围没有可用于出题的正文')
    if query:
        candidates=bm25([row for _,row in rows.values()],query)
        selected=candidates[index%2:limit+index%2]
        if not selected:
            selected=candidates[:limit]
    else:
        selected = []
    # Give each selected volume a turn instead of filling every prompt with every book.
    queues = list(groups.values())
    for offset in range(limit):
        for entries in queues[index%len(queues):]+queues[:index%len(queues)]:
            candidate = entries[(index*7+offset*max(1,len(entries)//limit))%len(entries)]
            if len(selected)<limit and candidate not in selected:
                selected.append(candidate)
    return [{'evidence_id':cid,'document_id':rows[cid][0].id,'version':rows[cid][0].version,
             'physical_page':rows[cid][1].page,'title':rows[cid][0].title,'text':rows[cid][1].text[:1200]}
            for cid in selected]
