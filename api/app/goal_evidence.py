"""Bind per-goal support to the text actually supplied to the generator."""
import re
from .evidence_budget import answer_text


def contains(text, quote):
    return ''.join(quote.split()) in ''.join(text.split())


def passages(text):
    segments = re.findall(r'[^。！？；]+[。！？；]*', answer_text(text))
    return [segment[start:start + 240].strip() for segment in segments
            for start in range(0, len(segment), 240) if segment[start:start + 240].strip()]


def bind_quotes(check, rows):
    support = check.get('support')
    if not isinstance(support, list) or not 1 <= len(support) <= 6:
        return []
    if check.get('basis') not in ('direct', 'inference'):
        return []
    bound = []
    for pair in support:
        if not isinstance(pair, list) or len(pair) != 2:
            return []
        index, quote = pair
        if type(index) is not int or not 0 <= index < len(rows):
            return []
        row = rows[index]
        if type(quote) is int:
            segments = passages(row['text'])
            if not 0 <= quote < len(segments):
                return []
            quote = segments[quote]
        if not isinstance(quote, str) or not 10 <= len(''.join(quote.split())) <= 240:
            return []
        if not contains(answer_text(row['text']), quote):
            return []
        bound.append({'evidence_id': row['evidence_id'], 'quote': quote})
    if {item['evidence_id'] for item in bound} != set(check['evidence_ids']):
        return []
    return bound


def generation_goals(plan, evidence):
    sources = {e['evidence_id']: (i, e['text']) for i, e in enumerate(evidence, 1)}
    checks = {c['id']: c for c in plan.get('coverage', [])}
    goals = []
    for item in plan.get('subquestions', []):
        check = checks.get(item['id'], {})
        quotes = check.get('support_quotes', [])
        kept = [{'number': sources[q['evidence_id']][0], 'quote': q['quote']}
                for q in quotes if q['evidence_id'] in sources
                and contains(sources[q['evidence_id']][1], q['quote'])]
        status = 'unverified' if check.get('sufficient') is None else 'insufficient'
        if check.get('sufficient') is True:
            status = check['basis'] if quotes and len(kept) == len(quotes) else 'support_lost'
        goals.append({'id': item['id'], 'question': item['question'], 'status': status,
                      **({'question_types': item['question_types']} if item.get('question_types') else {}),
                      'support': kept,
                      **({'evidence_focus':[
                          {'term':focus['term'],'source_number':sources[focus['evidence_id']][0]
                           if focus['evidence_id'] in sources else None}
                          for focus in item['evidence_focus']]}
                         if len(item.get('evidence_focus',[]))>1 else {}),
                      'source_numbers':[sources[key][0] for key in item.get('selected_evidence_ids',[]) if key in sources],
                      'missing_concepts': check.get('missing_concepts', [])})
    return goals


def standard_definition_sources(queries, allocations, rows):
    texts={row['evidence_id']:row['text'] for row in rows}
    checks={}
    for query, allocation in zip(queries,allocations):
        match=re.fullmatch(r'(?:什么是\s*(.{2,18})|(.{2,18}?)(?:是什么|的定义|的含义))\s*[？?。]?',query.strip())
        if not match:
            continue
        topic=next(value for value in match.groups() if value is not None).strip(' ？?。')
        if re.search(r'不|无|与|和|、|，|区别|条件|计算|公式|原因|限制|前提',topic):
            continue
        definition=re.escape(topic)+r'\s*(?:\([^)]{1,30}\)|（[^）]{1,30}）)?\s*(?:是指|指的是|定义为|是)\s*[^。！？；\n]{10,}'
        key=next((key for key in allocation['selected_candidate_ids'][:2] if re.search(definition,texts.get(key,''))),None)
        if key is not None:
            i=allocation['id']
            checks[i]={'id':i,'stage':'direct_definition','sufficient':None,'evidence_ids':[key]}
    return checks


def unchanged_support(coverage,before,after):
    current={row['evidence_id']:row['text'] for row in after}
    previous={row['evidence_id']:row['text'] for row in before}
    return {item['id']:item for item in coverage if (item.get('sufficient') is True or item.get('stage')=='direct_definition')
            and item.get('evidence_ids')
            and all(key in current and current[key]==previous.get(key) for key in item['evidence_ids'])
            and all(contains(current.get(quote['evidence_id'],''),quote['quote'])
                    for quote in item.get('support_quotes',[]))}


def compact_catalog(rows,queries,groups,*,wide=False,allocations=()):
    """Keep explicit per-goal support and compact contiguous raw excerpts."""
    allocated={entry['id']:entry['selected_candidate_ids'] for entry in allocations}
    row_by_id={row['evidence_id']:row for row in rows}
    ranked={}
    for index,query in queries.items():
        for key in allocated.get(index,[])[:3]+[row['evidence_id'] for row in groups[index][:2]]:
            if key in row_by_id:
                ranked.setdefault(key,[]).append(query)
    for key,questions in ranked.items():
        row=row_by_id[key]
        parts=passages(row['text'])
        width=5 if wide else 3
        if len(parts)>width:
            terms={q[i:i+2] for q in questions for i in range(len(q)-1)}
            windows=[parts[i:i+width] for i in range(len(parts)-width+1)]
            parts=max(windows,key=lambda window:sum(t in ''.join(window) for t in terms))
        yield row,parts
