"""Bounded query contracts and loss-aware fallback, independent of model I/O."""
import json
import re
import math

MAX_QUERIES=8
MAX_GOALS=16
KINDS={'comparison','classification','definition','application','calculation',
       'reexplain','memorization','error_analysis','explanation'}


def snapshot(value):
    """Only structured planning output; no provider headers or reasoning text."""
    if not isinstance(value,dict):return {'type':type(value).__name__}
    fields={k:value[k] for k in ('strategy','learning_task','queries','answer_outline') if k in value}
    text=json.dumps(fields,ensure_ascii=False)
    return {'fields':{k:{'type':type(v).__name__,**({'count':len(v)} if isinstance(v,(list,dict)) else {})} for k,v in fields.items()},
            'returned_plan':fields if len(text)<=14000 else None,'truncated':len(text)>14000}


EVIDENCE_NEEDS={'definition':'定义', 'formula':'公式与符号', 'procedure':'步骤与先后',
                'condition':'适用条件与限制', 'comparison':'比较维度与差异',
                'mechanism':'原理与作用', 'enumeration':'类别或构成'}


def evidence_goals(entries):
    unique = {}
    for item in entries:
        if isinstance(item, str):
            goal, search, need = item, item, None
        elif isinstance(item, dict):
            goal, search, need = item.get('goal'), item.get('search'), item.get('need')
            if not isinstance(need, str) or need not in EVIDENCE_NEEDS:
                raise ValueError('invalid_evidence_need')
        else:
            raise ValueError('invalid_query_text')
        if any(not isinstance(value, str) or not 2 <= len(value.strip()) <= 240 for value in (goal, search)):
            raise ValueError('invalid_query_text')
        key = canonical(goal)
        if not key:
            raise ValueError('empty_query')
        unique.setdefault(key, (goal.strip(), search.strip(), need))
    return list(unique.values())


def canonical(text):
    value=re.sub(r'[\s，,。？?！!；;：:、（）()“”"\-]','',text).casefold()
    return re.sub(r'^(?:最后|请问|我想知道)','',value)


def existing_goal(quote,queries):
    key=canonical(quote)
    return any(key==canonical(q) for q in queries)


def pack_queries(goals, max_queries=MAX_QUERIES):
    """Bound retrieval calls without deleting any knowledge goal or its wording."""
    groups=[[i] for i in range(len(goals))]
    max_queries=max(1,int(max_queries))
    capacity=max(1,math.ceil(len(goals)/max_queries))
    def topic(ids):
        text=' '.join(goals[i] for i in ids)
        return {name for name,pattern in {
            'remote':r'遥感|水体提取|影像分类|水体指数|光谱',
            'models':r'对象模型|场模型|矢量|栅格|数据模型',
            'topology':r'拓扑|邻域|连通',
            'analysis':r'重采样|叠置|网络分析|空间分析',
        }.items() if re.search(pattern,text)}
    def terms(ids):
        value=canonical(' '.join(goals[i] for i in ids))
        return set(value[i:i+2] for i in range(len(value)-1))
    while len(groups)>max_queries:
        pairs=[]
        for i,a in enumerate(groups):
            for j in range(i+1,len(groups)):
                b=groups[j]
                if len('；'.join(goals[n] for n in a+b))>900:continue
                x,y=terms(a),terms(b);ta,tb=topic(a),topic(b)
                # Prefer a balanced packing, then topic compatibility. Avoid the
                # old chained merge where one long query swallowed six goals.
                pairs.append((len(a)+len(b)<=capacity,
                              not(ta and tb and not ta&tb),
                              len(x&y)/max(1,len(x|y)),-(len(a)+len(b)),i,j))
        if not pairs:raise ValueError('queries_cannot_pack_without_loss')
        *_,i,j=max(pairs,key=lambda p:(*p[:-2],-p[-2],-p[-1]))
        groups[i]=sorted(groups[i]+groups[j]);groups.pop(j)
    # Greedy merging can get stuck with sizes 5/2/3/2. Rebalance the tail
    # without deleting goals; allow one extra goal to keep topical pairs intact.
    ceiling=capacity+1
    while any(len(group)>ceiling for group in groups):
        source=next(i for i,group in enumerate(groups) if len(group)>ceiling)
        moves=[]
        for item in groups[source]:
            for target,group in enumerate(groups):
                if target==source or len(group)>=ceiling:continue
                if len('；'.join(goals[n] for n in [*group,item]))>900:continue
                x,y=terms([item]),terms(group)
                moves.append((bool(topic([item])&topic(group)),len(x&y)/max(1,len(x|y)),-len(group),-item,-target,item,target))
        if not moves:raise ValueError('queries_cannot_pack_without_loss')
        *_,item,target=max(moves)
        groups[source].remove(item);groups[target]=sorted([*groups[target],item])
    return ['；'.join(goals[i] for i in ids) for ids in groups],groups


def validate(value):
    if not isinstance(value,dict):raise ValueError('plan_not_object')
    route=value.get('strategy')
    if route not in {'direct','rewrite','decompose'}:raise ValueError('invalid_strategy')
    queries=value.get('queries');normalizations=[]
    if isinstance(queries,str):queries=[queries];normalizations.append('query_string_wrapped')
    if not isinstance(queries,list):raise ValueError('queries_not_list')
    if not queries:raise ValueError('queries_empty')
    if len(queries)>MAX_GOALS:raise ValueError('queries_over_budget')
    if any(not isinstance(q,str) or not 4<=len(q.strip())<=900 for q in queries):raise ValueError('invalid_query_text')
    clean=[]
    for q in queries:
        if not existing_goal(q.strip(),clean):clean.append(q.strip())
    if len(clean)!=len(queries):normalizations.append('duplicate_queries_removed')
    if route!='decompose' and len(clean)>1:route='decompose';normalizations.append('multiquery_strategy_aligned')
    elif route=='decompose' and len(clean)==1:route='rewrite';normalizations.append('single_query_strategy_aligned')
    outline=value.get('answer_outline',[])
    if not isinstance(outline,list) or len(outline)>12 or any(not isinstance(x,str) or not 1<=len(x)<=300 for x in outline):raise ValueError('invalid_answer_outline')
    actual=value.get('learning_task')
    if actual not in KINDS:raise ValueError('invalid_learning_task')
    presentation=[q for q in clean if re.search(r'复习(?:知识层级)?提纲|校园.{0,8}(?:例子|举例)|资料不足.{0,6}(?:说明|边界)|缺项说明',q)]
    knowledge=[q for q in clean if q not in presentation]
    if knowledge:clean=knowledge
    packed,mapping=pack_queries(clean)
    if len(clean)>len(packed):normalizations.append('query_budget_packed_without_dropping_goals')
    return {'strategy':route,'queries':packed,'knowledge_goals':clean,'query_goal_ids':mapping,
            'learning_task':actual,
            'answer_outline':outline,'presentation_goals':presentation,'normalizations':normalizations}


def fallback_queries(original):
    # Use only the student's actual wording. Pack the tail instead of quietly
    # dropping requirements beyond a fixed first-N slice.
    pieces=[p.strip() for p in re.split(r'(?<=[？?])\s*|\n+',original) if len(p.strip())>=4]
    asked=[p for p in pieces if '?' in p or '？' in p]
    pieces=list(dict.fromkeys(asked or pieces or [original]))
    if len(pieces)>MAX_QUERIES:pieces=pieces[:MAX_QUERIES-1]+['\n'.join(pieces[MAX_QUERIES-1:])]
    return pieces
