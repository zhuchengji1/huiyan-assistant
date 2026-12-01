"""Prefer explanatory passages and retain the grader's minimal support sets."""
import math
import re
from collections import Counter
from .course803 import word_tokens
from .query_pipeline import merge


def answer_text(text):
    """Keep explanation on mixed pages; do not treat end-of-chapter questions as facts."""
    lines=[];questions=False
    for line in text.splitlines():
        value=line.strip()
        if re.match(r'^(?:复习思考题|复习题|练习题|思考题|[一二三四五]、思考题)',value):
            questions=True;continue
        if questions and re.match(r'^第[0-9一二三四五六七八九十]+章',value):questions=False
        if not questions:lines.append(line)
    return '\n'.join(lines).strip()


def question_only(text):
    if not re.search(r'思考题|复习题|练习题',text):return False
    # A mixed page may contain the end-of-chapter questions AND the next
    # chapter's explanation. Keep substantial declarative prose on such pages.
    lines=[s.strip() for s in text.splitlines() if s.strip()]
    prose=[s for s in lines if len(s)>=18 and not re.search(r'[？?]',s)
           and not re.match(r'^\d+[.、．]',s)]
    return sum(map(len,prose))<120 and len(re.findall(r'[？?]',text))>=2


def pool(results,limit=128):
    rows=merge([r['evidence'] for r in results],limit)
    return sorted(rows,key=lambda e:question_only(e['text']))


def assessment_catalog(results,limit=32):
    # Round-robin reranked per-query heads before filling with cross-query fusion.
    groups=[r['evidence'] for r in results];rows=pool(results);chosen=[]
    # A short named-format/algorithm explanation can be complementary rather
    # than a complete answer, so its relevance score need not be a top-3 score.
    for e in rare_term_support(results):
        if e['evidence_id'] not in chosen:chosen.append(e['evidence_id'])
    for rank in range(3):
        for group in groups:
            if len(group)>rank:
                e=group[rank]
                if e['evidence_id'] not in chosen and answer_text(e['text']) and not question_only(e['text']):chosen.append(e['evidence_id'])
    chosen=chosen[:limit]
    for e in rows:
        if len(chosen)>=limit:break
        if e['evidence_id'] not in chosen and answer_text(e['text']) and not question_only(e['text']):chosen.append(e['evidence_id'])
    by_id={e['evidence_id']:e for e in rows}
    return [by_id[x] for x in chosen if x in by_id]


def rare_term_support(results):
    selected={}
    for result in results:
        rows=[e for e in result['evidence'] if not question_only(e['text']) and answer_text(e['text'])]
        for term in set(re.findall(r'[a-zA-Z][a-zA-Z0-9-]{2,}',result.get('query',''))):
            matches=[e for e in rows if re.search(r'(?<![a-zA-Z0-9])'+re.escape(term)+r'(?![a-zA-Z0-9])',e['text'],re.I)]
            if 0<len(matches)<=2:
                for e in matches:selected.setdefault(e['evidence_id'],e)
    return list(selected.values())[:12]


def relevant_passages(goal,rows,limit=4):
    if not rows:return []
    terms=set(word_tokens(goal));tokens=[set(word_tokens(e['text'])) for e in rows]
    freq=Counter(t for ts in tokens for t in ts)
    def score(i):
        shared=terms&tokens[i]
        return sum(math.log1p(len(rows)/(1+freq[t]))*(3 if re.search('[a-zA-Z]',t) else 1) for t in shared)/math.sqrt(max(1,len(tokens[i])))
    order=sorted(range(len(rows)),key=lambda i:(question_only(rows[i]['text']),-score(i),i))
    return [rows[i] for i in order[:limit]]


EVIDENCE_PER_GOAL = 5


def _passage_signature(text):
    body=re.sub(r'^\s*\d+\s*','',text)
    normalized=re.sub(r'[^\w\u3400-\u9fff]','',body.casefold())
    facts=set(re.findall(r'不(?:是|能|可|等于|一定)|除非|未必|\d+(?:[.,]\d+)?\s*[%％°]',body))
    return {normalized[i:i+5] for i in range(len(normalized)-4)},facts


def _distinct_from(left,right):
    a,facts=left
    b,other_facts=right
    return facts!=other_facts or len(a&b)<.82*max(len(a),len(b),1)


def _direct_support(goal,text):
    # Only promote an explicit answer sentence that names the requested object.
    topic=re.sub(r'^(?:解释|说明|什么是|试述|简述|请问)','',goal).strip(' ？?。')
    topic=re.split(r'的(?:定义|含义|作用|用途|原理|步骤|公式|条件)|是什么|是怎么|怎么|如何|分别|为什么|，|、',topic,maxsplit=1)[0].strip()
    if not 2<=len(topic)<=18:return 0
    for line in re.split(r'[。；\n]',text):
        if len(line)<12 or topic.casefold() not in line.casefold():continue
        if re.search(r'是指|称为|定义为|表示为|也叫|用于|用来|解求|求出|通过|其作用|其原理|满足',line):
            return 1
    return 0


def select_per_goal(groups, coverage, max_chars=0, *, goals=None):
    """Keep each goal's ranked slots and share the source text across goals."""
    checks={check['id']:check for check in coverage if check.get('sufficient') is True}
    by_id={}
    allocation=[]
    omitted_duplicates=[]; promoted=[]; signatures={}
    for goal,rows in enumerate(groups):
        available={}
        for row in rows:
            cleaned=answer_text(row['text'])
            if cleaned and not question_only(row['text']):
                available.setdefault(row['evidence_id'],{**row,'text':cleaned})
        required=[key for key in checks.get(goal,{}).get('evidence_ids',[]) if key in available]
        ordering=list(dict.fromkeys([*required,*available]))
        if goals and goal<len(goals):
            kept=[]
            for key in ordering:
                sig=signatures.setdefault(key,_passage_signature(available[key]['text']))
                duplicate=next((prev for prev in [*kept,*by_id] if key!=prev and
                                not _distinct_from(sig,signatures[prev])),None)
                if duplicate and key not in required:
                    omitted_duplicates.append({'goal':goal,'id':key,'kept':duplicate})
                    continue
                kept.append(key)
            ordering=kept
            # Preserve the verified support, the strongest initial ranks, and
            # reserve at most one slot for a more directly worded passage.
            head=ordering[:EVIDENCE_PER_GOAL]
            if len(head)==EVIDENCE_PER_GOAL and not any(_direct_support(goals[goal],available[key]['text']) for key in head):
                candidate=next((key for key in ordering[EVIDENCE_PER_GOAL:12]
                                if _direct_support(goals[goal],available[key]['text'])),None)
                if candidate and head[-1] not in required:
                    ordering.remove(candidate)
                    ordering.insert(EVIDENCE_PER_GOAL-1,candidate)
                    promoted.append({'goal':goal,'id':candidate})
        keys=ordering[:EVIDENCE_PER_GOAL]
        for key in keys:by_id.setdefault(key,available[key])
        allocation.append({'id':goal,'selected_candidate_ids':keys,'required_evidence_ids':required,
                           'missing_support_ids':[key for key in required if key not in keys]})
    block_limit=max_chars//len(by_id) if max_chars and by_id else 0
    selected=[]
    for row in by_id.values():
        if block_limit and len(row['text'])>block_limit:
            row={**row,'text':row['text'][:block_limit],'source_text_policy':'per_goal_text_budget'}
        selected.append(row)
    return selected,{'policy':'per_goal_top_five','per_goal_limit':EVIDENCE_PER_GOAL,
        'budget':EVIDENCE_PER_GOAL*len(groups),'selected':len(selected),
        'goal_support':allocation,
        'budget_unmet_goal_ids':[goal['id'] for goal in allocation if goal['missing_support_ids']],
        'max_evidence_chars':max_chars,'selected_evidence_chars':sum(len(row['text']) for row in selected),
        **({'near_duplicate_skips':omitted_duplicates,'direct_promotions':promoted} if goals else {})}


def select(groups,results,coverage,limit=6,complex_task=False,diverse=False,*,max_evidence=16,max_chars=0):
    rows=pool(results);by_id={e['evidence_id']:e for e in rows}
    cleaned={key:answer_text(e['text']) for key,e in by_id.items()}
    usable={key for key,e in by_id.items() if cleaned[key] and not question_only(e['text'])}
    checks={c.get('id',i):c for i,c in enumerate(coverage)}
    supports={i:list(dict.fromkeys(x for x in checks.get(i,{}).get('evidence_ids',[]) if x in usable))
              for i in range(len(groups)) if checks.get(i,{}).get('sufficient') is True}
    required=set(x for ids in supports.values() for x in ids)
    budget=min(max_evidence,max(limit,2*len(groups),len(required))) if complex_task else limit
    chosen=[]
    used_chars=0

    def fits(ids):
        return len(chosen)+len(ids)<=budget and (
            not max_chars or used_chars+sum(len(cleaned[key]) for key in ids)<=max_chars)

    def add(ids):
        nonlocal used_chars
        if fits(ids):
            chosen.extend(ids)
            used_chars+=sum(len(cleaned[key]) for key in ids)

    candidates=[]
    for i,group in enumerate(groups):
        candidates.append(list(dict.fromkeys([*supports.get(i,[]),*(e['evidence_id'] for e in group if e['evidence_id'] in usable)])))
    # Fair first allocation: one anchor for every goal before any goal gets
    # extra explanatory passages. Reuse anchors that support multiple goals.
    frequency=Counter(x for ids in supports.values() for x in ids)
    for i,ids in enumerate(candidates):
        if not ids:continue
        anchors=supports.get(i) or ids[:1]
        if any(x in chosen for x in anchors):continue
        for key in sorted(anchors,key=lambda x:(-frequency[x],anchors.index(x))):
            if fits([key]):
                add([key])
                break
    # Complete minimal support bundles, maximizing jointly satisfied goals.
    # Unlike sequential sets, a late cross-subject goal cannot lose its anchor.
    while len(chosen)<budget:
        options=[];selected=set(chosen)
        for i,ids in supports.items():
            extra=[x for x in ids if x not in selected]
            if not extra or not fits(extra):continue
            completed=sum(bool(other) and not set(other)<=selected and set(other)<=selected|set(extra)
                          for other in supports.values())
            options.append((completed/len(extra),completed,-len(extra),-i,extra))
        if not options:break
        add(max(options,key=lambda x:x[:4])[-1])
    for e in rare_term_support(results):
        if len(chosen)>=budget:break
        if e['evidence_id'] in usable and e['evidence_id'] not in chosen:add([e['evidence_id']])
    if diverse:
        for ids in candidates:
            extra=next((x for x in ids if x not in chosen and fits([x])),None)
            if extra:add([extra])
    for e in rows:
        if len(chosen)>=budget:break
        if e['evidence_id'] in usable and e['evidence_id'] not in chosen:add([e['evidence_id']])
    if not chosen:
        for e in rows[:budget]:
            if cleaned[e['evidence_id']]:add([e['evidence_id']])
    selected=[]
    for x in chosen:
        row=by_id[x];clean=cleaned[x]
        if not clean:continue
        selected.append({**row,'text':clean,**({'source_text_policy':'review_questions_removed','original_text_length':len(row['text'])} if clean!=row['text'] else {})})
    kept={e['evidence_id'] for e in selected}
    goals=[{'id':i,'support_verified':checks.get(i,{}).get('sufficient') is True,
            'required_evidence_ids':supports.get(i,[]),
            'retained_support_ids':[x for x in supports.get(i,[]) if x in kept],
            'missing_support_ids':[x for x in supports.get(i,[]) if x not in kept],
            'fully_retained':bool(supports.get(i)) and set(supports[i])<=kept,
            'selected_candidate_ids':[x for x in ids if x in kept]} for i,ids in enumerate(candidates)]
    retries=[{'id':r.get('goal_id'),'query':r.get('query',''),'retained_ids':[e['evidence_id'] for e in r['evidence'] if e['evidence_id'] in kept]}
             for r in results if r.get('retry')]
    return selected,{'budget':budget,'selected':len(selected),
        **({'max_evidence_chars':max_chars,'selected_evidence_chars':used_chars} if max_chars else {}),
        'policy':'fair_goal_anchors_then_complete_support_sets','goal_support':goals,
        'budget_unmet_goal_ids':[g['id'] for g in goals if g['missing_support_ids']],
        'retry_retention':retries,
        'question_only_candidate_ids':[e['evidence_id'] for e in rows if question_only(e['text'])]}
