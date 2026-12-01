"""Observable complexity and retrieval budgets; no extra classification call."""
import re

DEEP_LEVELS = {'complex', 'extreme'}
MODEL_PLAN_VERSION = 'model-goal-count-v1'


def for_goals(count, *, degraded=False):
    if count <= 2:
        level, max_queries, max_evidence, max_chars, max_retry = 'simple', 2, 6, 0, 0
    elif count <= 5:
        level, max_queries, max_evidence, max_chars, max_retry = 'standard', 5, 16, 0, 3
    elif count <= 9:
        level, max_queries, max_evidence, max_chars, max_retry = 'complex', 9, 24, 16000, 3
    else:
        level, max_queries, max_evidence, max_chars, max_retry = 'extreme', 15, 32, 22000, 4
    return {'version': MODEL_PLAN_VERSION, 'level': level, 'goal_count': count,
            'planning_degraded': degraded, 'max_queries': max_queries, 'max_retry_queries': max_retry,
            'max_evidence': max_evidence, 'max_evidence_chars': max_chars, 'audit_answer': level in DEEP_LEVELS}


def requires_full_check(question, context):
    return bool(context.get('cross_subject') or context.get('teaching_plan',{}).get('type')=='calculation'
                or re.search(r'不(?:能|是|会|等于|可以|一定)|未必|除非|前提|适用条件|能否|区别|对比|相反|先后|精度|公式|推导',question))


def classify(question, teaching=None):
    text=re.sub(r'\s+', '', question)
    n=len(text)
    length=next(score for end,score in [(40,.15),(100,.45),(200,.70),(400,.85),(float('inf'),1)] if n<=end)
    asks=len(re.findall(r'为什么|为何|怎样|如何|什么|哪些|能否|是否|怎么|请解释|请比较',text))
    numbered=len(re.findall(r'(?:^|[。；;\n])\s*[1-9一二三四五六七八九][、.．）)]',question))
    relations=bool(re.search(r'串起|串联|连起来|联系起来|衔接|混在一起',text))
    broad_scope=bool(re.search(r'整章|整(?:个|一)章',text))
    comparison=bool(re.search(r'比较|区别|异同|对比|分不清',text))
    from .assistant_subjects import mentioned,extra_subjects
    subjects=mentioned(text)
    cross=len(subjects)>1 and bool(extra_subjects(text,next(iter(sorted(subjects)))))
    calculation=bool(re.search(r'计算|怎么算|求解|推导',text))
    semantic=min(1, .15*asks+.15*numbered+.35*(relations or broad_scope)+.25*comparison+.4*cross+.2*calculation)
    score=round(.50*length+.50*semantic,4)
    level='simple' if score<.35 else 'standard' if score<.65 else 'complex'
    reasons=[]
    if relations or broad_scope or cross or max(asks,numbered)>=4:
        level='complex';reasons.append('relations_scope_cross_subject_or_many_questions')
    elif (comparison or calculation or max(asks,numbered)>=2) and level=='simple':
        level='standard';reasons.append('multiple_goals_or_comparison_or_calculation')
    if score>=.85 and (max(asks,numbered)>=6 or n>200 and cross and max(asks,numbered)>=4):
        level='extreme';reasons.append('high_score_and_many_goals_or_cross_subject')
    return {'version':'balanced-v3','level':level,'chars':n,'length_weight':.50,'semantic_weight':.50,
            'length_score':length,'semantic_score':round(semantic,3),'score':score,'upgrade_reasons':reasons,
            'signals':{'asks':asks,'numbered':numbered,'concept_relations':relations,'broad_scope':broad_scope,'cross_subject':cross,'comparison':comparison},
            'max_queries':1 if level=='simple' else 3 if level=='standard' else 8 if level=='extreme' else 6 if n>200 else 4,
            'max_retry_queries':0 if level=='simple' else 4 if level=='extreme' else 3,'audit_answer':level in DEEP_LEVELS}


def comparison_pair(question):
    """Only the explicit A-vs-B template; do not guess pairs from arbitrary prose."""
    match=re.fullmatch(r'(.{2,18}?)(?:和|与)(.{2,18}?)(?:有什么区别|有何区别|的区别)[？?。]?',question.strip())
    if not match:return None
    a,b=match.groups()
    if re.search(r'[，,。；;？?、]',a+b):return None
    return [a,b]
