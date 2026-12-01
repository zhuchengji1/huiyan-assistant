"""Select complementary evidence for each requirement under one passage budget."""
import re
from collections import defaultdict

from .course803 import word_tokens
from .evidence_budget import answer_text, question_only
from .goal_evidence import contains
from .query_planning import EVIDENCE_NEEDS

TOKEN_LIMITS={'simple':3000,'standard':5200,'complex':8500,'extreme':11500}
TOKEN_UNITS=re.compile(r'[A-Za-z0-9]+|[^\x00-\x7f\s]|[^\w\s]',re.UNICODE)
EXPLANATION=re.compile(r'是指|指[^标]|定义为|表示|称为|包括|取决于|决定|等于|计算|公式|适用|通过|首先|步骤|作用|用于')
LIST_TAIL=re.compile(r'的(?:定义|概念|区别|作用|原理|异同|关系|用途|含义|功能|计算)(?:与|和|及|、|的|是什么|是什么样的|分别是什么|在哪一步|[\u4e00-\u9fff]){0,14}[？?。]?$')


def facets(goal):
    """Keep the original comparative goal and give explicit enumerations separate evidence slots."""
    prefix=LIST_TAIL.sub('',goal.strip())
    if prefix==goal.strip():
        return [goal]
    terms=[x.strip() for x in prefix.split('、')]
    if not 2<=len(terms)<=12 or any(
        not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9_+（）()· -]{2,25}',term) for term in terms
    ):
        return [goal]
    return list(dict.fromkeys(terms))


def estimate_tokens(text):
    # Conservative approximation for local packing; provider usage is reported separately.
    return sum((len(m[0])+2)//3 if m[0].isascii() and m[0].isalnum() else 1
               for m in TOKEN_UNITS.finditer(text))


def units(text):
    return [part for part in re.findall(r'[^。！？；\n]+[。！？；]?|\n+',text) if part]


def candidate_excerpt(row, focus, need):
    text=row['text']
    parts=units(text)
    terms=set(word_tokens(focus))
    compact=re.sub(r'\s+','',focus).casefold()
    evidence_terms=set(word_tokens(EVIDENCE_NEEDS.get(need,'')))
    def features(i):
        # Join adjacent short OCR lines for the score without changing the original text.
        sample=''.join(parts[max(i-1,0):i+3])
        sample_compact=re.sub(r'\s+','',sample).casefold()
        tokens=set(word_tokens(sample))
        matched=bool(compact and compact in sample_compact)
        pattern=re.search(re.escape(compact)+r'[^。！？；]{0,38}(?:是指|指|表示|分为|包括|用于|是)',sample_compact) if matched else None
        rank=(4*bool(pattern)+2*matched+2*len(terms&tokens)/max(1,len(terms))+
              .4*bool(EXPLANATION.search(sample))+.3*len(evidence_terms&tokens)/max(1,len(evidence_terms)))
        return rank,matched
    if not parts:
        return 0,False,text
    best=max(range(len(parts)),key=lambda i:(features(i)[0],-i))
    score,matched=features(best)
    selected=''.join(parts[max(0,best-2):best+5]).strip()
    return score,matched,selected or text


def assemble(goals, groups, coverage, *, level, needs=()):
    checks={item['id']:item for item in coverage if item.get('sufficient') is True}
    limit=TOKEN_LIMITS.get(level,TOKEN_LIMITS['standard'])
    clean_groups=[]
    by_id={}
    for group in groups:
        current={}
        for row in group:
            k=row['evidence_id']
            if k not in by_id:
                text=answer_text(row['text'])
                if text and not question_only(row['text']):
                    by_id[k]={**row,'text':text}
            if k in by_id:
                current[k]=by_id[k]
        clean_groups.append(list(current))
    selected={}
    goal_ids=defaultdict(dict)
    focus_trace=[]
    remaining=limit

    def add(i,k,text):
        nonlocal remaining
        if k in selected:
            old=selected[k]['text']
            if not contains(old,text):
                row=by_id[k]
                original=row['text']
                old_start,new_start=original.find(old),original.find(text)
                if contains(text,old):
                    combined=text
                elif old_start>=0 and new_start>=0 and max(old_start,new_start)<=min(old_start+len(old),new_start+len(text)):
                    combined=original[min(old_start,new_start):max(old_start+len(old),new_start+len(text))]
                else:
                    combined=old+'\n[…原文中略…]\n'+text
                extra=estimate_tokens(combined)-estimate_tokens(old)
                if extra>remaining:
                    return False
                selected[k]['text']=combined
                remaining-=extra
        else:
            row=by_id[k]
            cost=estimate_tokens(text)+estimate_tokens(row['title'])+24
            if cost>remaining:
                return False
            selected[k]={**row,'text':text,**({'source_text_policy':'evidence_window'} if text!=row['text'] else {})}
            remaining-=cost
        goal_ids[i][k]=None
        return True

    for i,(goal,candidates) in enumerate(zip(goals,clean_groups)):
        need=needs[i] if i<len(needs) else None
        focus=facets(goal)
        items=[]
        for term in focus:
            ranked=[]
            for rank,k in enumerate(candidates):
                score,match,text=candidate_excerpt(by_id[k],term,need)
                # Preserve the query order as a prior. An explicit definition can win over it.
                ranked.append((score+1.2/(1+rank/3),match,k,text))
            ordered=sorted(ranked,key=lambda x:-x[0])
            hit=next((k for _,match,k,text in ordered if (match or len(focus)==1) and add(i,k,text)),None)
            items.append({'term':term,'evidence_id':hit,'candidate_count':len(candidates)})
        focus_trace.append({'id':i,'items':items})

    # Existing checks may bind several exact quotes. Preserve the quotes before
    # spending remaining space on general background.
    for i,check in checks.items():
        for item in check.get('support_quotes',[]):
            k=item.get('evidence_id')
            quote=item.get('quote','')
            if k in by_id and quote and contains(by_id[k]['text'],quote):
                add(i,k,quote)

    # One pass across goals before offering a second and third source to any goal.
    for rank in range(5):
        for i,candidates in enumerate(clean_groups):
            if rank>=len(candidates) or len(goal_ids[i])>=max(5,len(focus_trace[i]['items'])):
                continue
            k=candidates[rank]
            if k in goal_ids[i]:
                continue
            text=by_id[k]['text']
            if k in selected:
                goal_ids[i][k]=None
                continue
            _,_,window=candidate_excerpt(by_id[k],goals[i],needs[i] if i<len(needs) else None)
            excerpt=text if estimate_tokens(text)<=360 else window
            signature=set(word_tokens(excerpt))
            if any(len(signature & prev)/max(1,len(signature|prev))>.75 for prev in (
                set(word_tokens(selected[key]['text'])) for key in goal_ids[i]
            )):
                continue
            add(i,k,excerpt)
    if not selected and by_id:
        k=next(iter(by_id))
        add(0,k,by_id[k]['text'])
    for entry in focus_trace:
        entry['selected_candidate_ids']=list(goal_ids[entry['id']])
    return list(selected.values()),{'policy':'facet_coverage_token_budget','goal_support':focus_trace,
        'selected':len(selected),'max_estimated_tokens':limit,'used_estimated_tokens':limit-remaining}
