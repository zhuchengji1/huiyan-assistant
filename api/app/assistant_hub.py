"""Owner-scoped learning history and attachments for the assistant workspace."""
import time
from collections import defaultdict
from urllib.parse import urlencode

from fastapi import Depends, HTTPException
from sqlalchemy import select

from .database import get_db
from .models import Document, DocumentChunk
from .platform_models import (AssistantRecordState, Conversation, Exercise, Message, QuestionTutoringTurn,
                              SavedItem, Submission, TutoringTurn)
from .platform_models import ReviewFavorite
from . import course803, news_assistant, reading, assistant_subjects
from .article_models import ArticleEntry, ArticleSource
from .video_models import VideoEntry
from .retrieval import retrieve_with_trace
from .reader_annotations import ReaderAnnotation


def metadata(db, uid, key):
    row = db.get(AssistantRecordState, (uid, key))
    return row.data if row else {}


def task_context(db,uid,key):
    """Resolve task facts from owned records, never browser-supplied scores."""
    owner,exam,question=record(db,uid,key)
    from . import learning_task
    state=learning_task.load(db,uid,key)
    result={'record_key':key,'learning_task':learning_task.describe(state),'role':'已保存学习记录；个人作答和历史讲解不是教材证据'}
    if question:
        graded=next(x for x in owner.result['items'] if x['question_id']==question['id'])
        result.update(kind='question',question={k:question[k] for k in ('id','prompt','type','points') if k in question},
                      question_rubric=[{k:p.get(k) for k in ('id','point','weight','requirement')} for p in question.get('rubric',[])],
                      question_scoring_points=question.get('scoring_points',[]),
                      student_answer=graded.get('student_answer',owner.answers.get(question['id'])),
                      score=graded.get('score'),feedback=graded.get('feedback'),
                      scoring_points=[{k:p.get(k) for k in ('point','status','reason','quotes','earned','weight')} for p in graded.get('points',[])],
                      reference_answer=str(graded.get('reference_answer',''))[:3000])
    elif isinstance(owner,Conversation):
        result.update(kind=owner.kind,document_id=owner.document_id)
        recent=db.scalar(select(Message).where(Message.conversation_id==owner.id,Message.role=='assistant',Message.status=='complete').order_by(Message.created.desc()).limit(1))
        if recent:result['last_position']={k:recent.context[k] for k in ('document_id','version','physical_page','block_id','selected_text','news_items') if k in recent.context}
    return result


def owned(db, model, uid, identifier):
    row = db.get(model, identifier)
    if not row or row.user_id != uid:
        raise HTTPException(404, '学习记录不存在')
    return row


def record(db, uid, key):
    parts = key.split(':')
    if len(parts) == 2 and parts[0] == 'c':
        return owned(db, Conversation, uid, parts[1]), None, None
    if len(parts) == 3 and parts[0] == 'q':
        sub = owned(db, Submission, uid, parts[1])
        exam = owned(db, Exercise, uid, sub.exercise_id)
        question = next((q for q in exam.snapshot['questions'] if q['id'] == parts[2]), None)
        if question and any(item['question_id'] == parts[2] for item in sub.result.get('items', [])):
            return sub, exam, question
    if len(parts) == 2 and parts[0] == 'legacy':
        return owned(db, Submission, uid, parts[1]), None, None
    raise HTTPException(404, '学习记录不存在')


def rows(db, uid):
    subject_labels=assistant_subjects.labels(db,uid)
    docs = {doc.id: doc for doc in db.scalars(select(Document).where(Document.user_id == uid))}
    subjects = {did: course803.detail(db, doc).get('course_module', '') for did, doc in docs.items()}
    states = {s.record_key: s.data for s in db.scalars(select(AssistantRecordState).where(AssistantRecordState.user_id == uid))}
    messages = defaultdict(list)
    for msg in db.scalars(select(Message).join(Conversation, Conversation.id == Message.conversation_id)
                          .where(Conversation.user_id == uid).order_by(Message.created)):
        messages[msg.conversation_id].append(msg)
    result = []
    for room in db.scalars(select(Conversation).where(Conversation.user_id == uid)):
        history = messages[room.id]
        last = history[-1].context if history else {}
        page = last.get('physical_page') or 1
        kind = {'general': 'general', 'reading': 'reading', 'practice': 'practice', 'home': 'home'}.get(room.kind, 'general')
        location={'document':room.document_id,'page':page,'conversation':room.id}
        if last.get('block_id'):location['block']=last['block_id']
        href = '/reading?' + urlencode(location) if room.document_id else '/'
        doc = docs.get(room.document_id)
        selected_news=next((m.context['news_items'] for m in reversed(history) if m.context.get('news_items')),[])
        links=news_assistant.source_links(db,uid,selected_news) if kind=='home' else []
        result.append({'key': 'c:' + room.id, 'conversation_id': room.id, 'kind': kind, 'title': room.title,
                       'subject': subjects.get(room.document_id, ''), 'updated': room.updated,
                       'continue_as_new': bool(kind=='reading' and doc and (course803.detail(db,doc).get('archived') or course803.detail(db,doc).get('course_role')=='journal')),
                       'origin': (links[0]['url'] if len(links)==1 else '') if kind=='home' else href if kind=='reading' else '/practice' if kind=='practice' else '',
                       'origin_links':links,
                       'page': page, 'document_id': room.document_id, 'document_title': doc.title if doc else '',
                       'reading_context': {k: last[k] for k in ('reading_scope','reading_block','reading_end','reading_documents') if k in last},
                       'news_items': selected_news, 'mode': room.mode, 'scope': room.scope,
                       'search_text': ' '.join(m.content for m in history)})
        if kind=='general' and 'subject' not in states.get('c:'+room.id,{}):
            routed_subject=next((m.context.get('subject') for m in reversed(history) if m.role=='assistant' and m.context.get('subject')), '')
            if routed_subject in subject_labels:
                result[-1]['subject']=routed_subject
                result[-1]['subject_provisional']=bool(last.get('subject_provisional'))
            elif len([m for m in history if m.role=='user'])>=2:
                result[-1]['subject']=assistant_subjects.guess([m.content for m in history if m.role=='user'][-6:])
        if last.get('block_id'):result[-1]['reading_context']['reading_block']=last['block_id']
        if last.get('region'):result[-1]['reading_context']['reading_rect']=last['region']
    sub_rows = {s.id: s for s in db.scalars(select(Submission).where(Submission.user_id == uid))}
    exams = {e.id: e for e in db.scalars(select(Exercise).where(Exercise.user_id == uid))}
    groups = defaultdict(list)
    for turn in db.scalars(select(QuestionTutoringTurn).where(QuestionTutoringTurn.user_id == uid).order_by(QuestionTutoringTurn.created)):
        groups[(turn.submission_id, turn.question_id)].append(turn)
    for (sid, qid), turns in groups.items():
        sub = sub_rows.get(sid)
        exam = exams.get(sub.exercise_id) if sub else None
        if not exam:
            continue
        q = next((q for q in exam.snapshot['questions'] if q['id'] == qid), None)
        if not q:
            continue
        subject = q.get('course_module') or exam.snapshot['scope'].get('module') or ''
        if not subject:
            source = next((e for e in exam.snapshot['evidence'] if e['evidence_id'] in q.get('evidence_ids', [])), {})
            subject = subjects.get(source.get('document_id'), '')
        result.append({'key': 'q:' + sid + ':' + qid, 'kind': 'question', 'title': q['prompt'],
                       'submission_id': sid, 'question_id': qid, 'exercise_id': exam.id,
                       'updated': turns[-1].created / 1e9, 'subject': subject,
                       'origin': '/practice?' + urlencode({'exercise': exam.id, 'ts': sid, 'tq': qid}),
                       'search_text': ' '.join(t.question + ' ' + t.answer for t in turns)})
    legacy = defaultdict(list)
    for turn in db.scalars(select(TutoringTurn).where(TutoringTurn.user_id == uid).order_by(TutoringTurn.created)):
        legacy[turn.submission_id].append(turn)
    for sid, turns in legacy.items():
        sub = sub_rows.get(sid)
        if not sub:
            continue
        result.append({'key': 'legacy:' + sid, 'kind': 'legacy', 'title': '试卷综合讲解',
                       'updated': turns[-1].created / 1e9, 'subject': '',
                       'origin': '/practice?' + urlencode({'exercise': sub.exercise_id, 'ts': sid}),
                       'search_text': ' '.join(t.question + ' ' + t.answer for t in turns)})
    for item in result:
        item.update(states.get(item['key'], {}))
    return sorted(result, key=lambda r: (bool(r.get('pinned')), r['updated']), reverse=True)


def canonical_attachment(db, uid, item):
    if not isinstance(item, dict) or not isinstance(item.get('id'), str):
        raise HTTPException(422, '学习内容选择无效')
    kind, identifier = item.get('kind'), item['id']
    if kind == 'document':
        doc = owned(db, Document, uid, identifier)
        if course803.detail(db, doc).get('archived'):
            raise HTTPException(409, '这份资料已归档')
        page = item.get('page')
        count = course803.detail(db, doc).get('page_count', 1)
        if page is not None and (type(page) is not int or not 1 <= page <= count):
            raise HTTPException(422, '资料页码超出范围')
        return {'kind':kind, 'id':identifier, 'title':doc.title, 'page':page,
                'href':reading.reading_href({'document_id':doc.id,'page':page})}
    if kind == 'note':
        note = owned(db, SavedItem, uid, identifier)
        return {'kind':kind,'id':identifier,'title':note.title,'href':reading.reading_href({'document_id':note.document_id,'page':note.page}) if note.document_id else ''}
    if kind == 'memo':
        parts=identifier.split('|')
        if len(parts)!=3:raise HTTPException(422,'页内笔记选择无效')
        doc=owned(db,Document,uid,parts[0])
        note=db.get(ReaderAnnotation,(doc.id,doc.version,parts[1],parts[2]))
        if not note or note.value.get('type') not in ('memo','text'):
            raise HTTPException(404,'页内笔记不存在')
        page=int(parts[1][1:]) if parts[1].startswith('p') else None
        block=parts[2].removeprefix('memo-') if parts[1]=='article' and parts[2].startswith('memo-') else note.value.get('block')
        return {'kind':kind,'id':identifier,'title':doc.title+' · '+('第 '+str(page)+' 页笔记' if page else '段落笔记'),
                'href':reading.reading_href({'document_id':doc.id,'page':page,'block':block})+'&marks=1'}
    if kind == 'question':
        sid, _, qid = identifier.partition(':')
        sub, exam, q = record(db, uid, 'q:' + sid + ':' + qid)
        return {'kind':kind,'id':identifier,'title':q['prompt'],
                'href':'/practice?' + urlencode({'exercise':exam.id,'ts':sub.id,'tq':qid})}
    if kind == 'history':
        record(db, uid, identifier)
        entry = next((x for x in rows(db, uid) if x['key'] == identifier), None)
        if not entry:
            raise HTTPException(404, '历史对话不存在')
        return {'kind':kind,'id':identifier,'title':entry['title'],'href':'/assistant?' + urlencode({'record':identifier})}
    if kind in ('video', 'article'):
        evidence = news_assistant.resolve(db, uid, [{'kind':kind,'id':identifier}])[0]
        return {'kind':kind,'id':identifier,'title':evidence['title'],'href':evidence['url']}
    raise HTTPException(422, '学习内容类型无效')


def validate_attachments(db, uid, items):
    if not isinstance(items, list) or len(items) > 8:
        raise HTTPException(422, '每次最多关联 8 项学习内容')
    result = []
    for raw in items:
        item = canonical_attachment(db, uid, raw)
        if not any((x['kind'],x['id'],x.get('page')) == (item['kind'],item['id'],item.get('page')) for x in result):
            result.append(item)
    return result


async def attachment_context(db, uid, items, query):
    evidence, personal = [], []
    for item in validate_attachments(db, uid, items):
        kind, identifier = item['kind'], item['id']
        if kind == 'document':
            found, _ = await retrieve_with_trace(db, uid, query, [identifier], item.get('page'))
            evidence.extend(found[:3])
        elif kind in ('video','article'):
            evidence.extend(news_assistant.resolve(db, uid, [{'kind':kind,'id':identifier}]))
        elif kind == 'note':
            note = owned(db, SavedItem, uid, identifier)
            personal.append({'title':note.title,'text':(note.note + '\n' + note.content)[:2400], 'kind':'student_note'})
            detail=db.get(reading.NoteDetail,note.id)
            for anchor in reading.note_data(detail).get('sources',[])[:2]:
                doc=owned(db,Document,uid,anchor['document_id'])
                if type(anchor.get('page')) is int:
                    found,_=reading.local_evidence(db,doc,anchor['page'],{'reading_scope':'page'}, {})
                    evidence.extend(found[:2])
                elif isinstance(anchor.get('block'),str):
                    found,_=reading.local_evidence(db,doc,1,{'reading_scope':'paragraph','reading_block':anchor['block']},{})
                    evidence.extend(found[:2])
        elif kind == 'memo':
            did,scope,key=identifier.split('|')
            doc=owned(db,Document,uid,did)
            note=db.get(ReaderAnnotation,(did,doc.version,scope,key))
            personal.append({'title':item['title'],'text':note.value.get('text','')[:6000],'kind':'student_note'})
            if scope.startswith('p'):
                found,_=reading.local_evidence(db,doc,int(scope[1:]),{'reading_scope':'page'}, {})
            else:
                block=key.removeprefix('memo-') if key.startswith('memo-') else note.value.get('block')
                found,_=reading.local_evidence(db,doc,1,{'reading_scope':'paragraph','reading_block':block},{})
            evidence.extend(found[:2])
        elif kind == 'question':
            sid, _, qid = identifier.partition(':')
            sub, exam, question = record(db, uid, 'q:' + sid + ':' + qid)
            graded = next(x for x in sub.result['items'] if x['question_id'] == qid)
            personal.append({'kind':'graded_answer','title':question['prompt'],
                             'text':str({'question':question['prompt'],'student_answer':sub.answers.get(qid),
                                         'score':graded.get('score'),'feedback':graded.get('feedback'),
                                         'reference':graded.get('reference_answer'),
                                         'scoring_points':[{k:p.get(k) for k in ('point','status','reason','quotes','earned','weight')}
                                                           for p in graded.get('points',[])]})[:4500]})
            evidence.extend(e for e in graded.get('citations',[]) if e.get('document_id') and db.get(Document,e['document_id']) and db.get(Document,e['document_id']).user_id == uid)
        elif kind == 'history':
            owner, _, _ = record(db, uid, identifier)
            if identifier.startswith('c:'):
                history = list(db.scalars(select(Message).where(Message.conversation_id == owner.id).order_by(Message.created.desc()).limit(6)))
                text = '\n'.join(m.role + ': ' + m.content[:1300] for m in reversed(history))
            elif identifier.startswith('q:'):
                qid = identifier.split(':')[2]
                turns = list(db.scalars(select(QuestionTutoringTurn).where(QuestionTutoringTurn.user_id == uid,
                    QuestionTutoringTurn.submission_id == owner.id,QuestionTutoringTurn.question_id == qid)
                    .order_by(QuestionTutoringTurn.created.desc()).limit(3)))
                text = '\n'.join(t.question + '\n' + t.answer[:1500] for t in reversed(turns))
            else:
                turns = list(db.scalars(select(TutoringTurn).where(TutoringTurn.user_id==uid,TutoringTurn.submission_id==owner.id)
                                       .order_by(TutoringTurn.created.desc()).limit(3)))
                text = '\n'.join(t.question + '\n' + t.answer[:1500] for t in reversed(turns))
            personal.append({'kind':'prior_discussion','title':item['title'],'text':text[:4500]})
    evidence = list({(e['evidence_id'],e.get('document_id')):e for e in evidence}.values())[:12]
    return evidence, personal


def install(app, current_user):
    @app.post('/api/assistant/records/{key}/continue')
    def continue_task(key:str,user=Depends(current_user),db=Depends(get_db)):
        source=task_context(db,user.id,key)
        from . import learning_task
        previous=learning_task.load(db,user.id,key)
        card=next((r for r in rows(db,user.id) if r['key']==key),None)
        if card is None:raise HTTPException(404,'学习记录不存在')
        attachments=validate_attachments(db,user.id,[{'kind':'history','id':key}])
        subject=card.get('subject','');scope=[]
        for doc in db.scalars(select(Document).where(Document.user_id==user.id)):
            detail=course803.detail(db,doc)
            if not detail.get('archived') and detail.get('course_role') in {'lecture','book'} and (not subject or detail.get('course_module')==subject):scope.append(doc.id)
        room=Conversation(user_id=user.id,kind='general',mode='materials' if scope else 'exchange',scope=scope,updated=int(time.time()))
        db.add(room);db.flush()
        db.add(AssistantRecordState(user_id=user.id,record_key='c:'+room.id,data={
            'attachments':attachments,'subject':subject,'subject_source':'auto','origin_record':key,
            'learning_task':{**previous,'origin_record':key} if previous else {'origin_record':key}},updated=int(time.time())))
        db.commit()
        return {**{k:getattr(room,k) for k in ('id','kind','mode','scope')},'state':metadata(db,user.id,'c:'+room.id),'task_context':source}

    @app.get('/api/assistant/subjects')
    def subjects(user=Depends(current_user),db=Depends(get_db)):
        return {'labels':assistant_subjects.labels(db,user.id),
                'shown':assistant_subjects.subject_config(db,user.id).get('shown',[])}

    @app.post('/api/assistant/subjects')
    def add_subject(payload:dict,user=Depends(current_user),db=Depends(get_db)):
        return assistant_subjects.add_subject(db,user.id,payload.get('name'))

    @app.get('/api/assistant/workspace')
    def workspace(q:str='',kind:str='',subject:str='',status:str='',user=Depends(current_user),db=Depends(get_db)):
        return {'records':index(q,kind,subject,status,user,db),
                'labels':assistant_subjects.labels(db,user.id),
                'shown':assistant_subjects.subject_config(db,user.id).get('shown',[])}

    @app.get('/api/assistant/records')
    def index(q:str='', kind:str='', subject:str='', status:str='', user=Depends(current_user), db=Depends(get_db)):
        result = rows(db,user.id)
        terms = q.casefold().split()
        result = [r for r in result if (not kind or r['kind']==kind)
                  and (not subject or (not r.get('subject') if subject=='other' else r.get('subject')==subject))
                  and (not status or r.get('status','open')==status)
                  and all(term in ' '.join([r['title'],r.get('search_text',''),*r.get('topics',[])]).casefold() for term in terms)]
        return [{k:v for k,v in item.items() if k!='search_text'} for item in result]

    @app.post('/api/assistant/records/{key}/new-question')
    def new_question(key:str,user=Depends(current_user),db=Depends(get_db)):
        owner,_,_=record(db,user.id,key)
        if not key.startswith('c:') or owner.kind!='reading':
            raise HTTPException(422,'此记录无需转换')
        source=owned(db,Document,user.id,owner.document_id)
        meta=course803.detail(db,source)
        if not (meta.get('archived') or meta.get('course_role')=='journal'):
            raise HTTPException(422,'这份资料可以继续在原对话提问')
        scope=[]
        for doc in db.scalars(select(Document).where(Document.user_id==user.id)):
            detail=course803.detail(db,doc)
            if detail.get('course_role') in ('lecture','book') and not detail.get('archived'): scope.append(doc.id)
        room=Conversation(user_id=user.id,kind='general',mode='materials' if scope else 'exchange',
                          scope=scope,document_id=None,updated=int(time.time()))
        db.add(room);db.commit()
        return {'id':room.id,'kind':room.kind,'mode':room.mode,'scope':room.scope}

    @app.delete('/api/assistant/records/{key}')
    async def remove(key:str, user=Depends(current_user), db=Depends(get_db)):
        from . import main
        owner, _, _ = record(db,user.id,key)
        parts=key.split(':')
        lock=owner.id if parts[0]=='c' else ((user.id,'q',owner.id,parts[2]) if parts[0]=='q' else (user.id,'legacy',owner.id))
        if lock in main.busy:
            raise HTTPException(409,'此对话仍在生成，请待回答完成后再删除')
        for linked in db.scalars(select(AssistantRecordState).where(AssistantRecordState.user_id==user.id)):
            items=linked.data.get('attachments',[])
            kept=[item for item in items if not (item.get('kind')=='history' and item.get('id')==key)]
            if len(kept)!=len(items): linked.data={**linked.data,'attachments':kept}
        if parts[0]=='c':
            return main.delete_conversation(owner.id,user,db)
        from . import learning_events
        learning_events.delete_origin(db,user.id,key)
        thread_key=(user.id,'q',owner.id,parts[2]) if parts[0]=='q' else (user.id,'legacy',owner.id)
        if thread_key in main.busy:
            raise HTTPException(409,'此对话仍在生成，请待回答完成后再删除')
        model=QuestionTutoringTurn if parts[0]=='q' else TutoringTurn
        statement=select(model).where(model.user_id==user.id,model.submission_id==owner.id)
        if parts[0]=='q': statement=statement.where(model.question_id==parts[2])
        for turn in db.scalars(statement): db.delete(turn)
        state=db.get(AssistantRecordState,(user.id,key))
        if state: db.delete(state)
        db.commit()
        return {'deleted':True}

    @app.put('/api/assistant/records/{key}/state')
    def state(key:str, payload:dict, user=Depends(current_user), db=Depends(get_db)):
        record(db,user.id,key)
        data={**metadata(db,user.id,key)}
        feedback_event=None
        if 'title' in payload:
            if not isinstance(payload['title'],str) or not 1<=len(payload['title'].strip())<=120:
                raise HTTPException(422,'标题需为 1–120 字')
            data['title']=payload['title'].strip()
        if 'pinned' in payload:
            if type(payload['pinned']) is not bool: raise HTTPException(422,'收藏状态无效')
            data['pinned']=payload['pinned']
        if 'status' in payload:
            if payload['status'] not in ('open','unresolved','resolved'): raise HTTPException(422,'问题状态无效')
            data['status']=payload['status']
            if data.get('learning_task'):
                state=dict(data['learning_task'])
                if payload['status']=='resolved':state.update(unresolved='',understanding='user_confirmed')
                elif payload['status']=='unresolved':state.update(unresolved=state.get('last_user_question') or state.get('topic',''),understanding='not_confirmed')
                data['learning_task']=state
            if payload['status'] in ('resolved','unresolved'):
                from . import learning_events
                state=data.get('learning_task',{})
                feedback_event=learning_events.record(db,user.id,key+':feedback:'+str(time.time_ns()),'user_understanding',
                    state.get('topic') or state.get('last_user_question') or '对当前学习记录的理解反馈',{'subject':data.get('subject','')},
                    result={'scope':'用户对这次讲解的明确反馈，不等于长期掌握'},origin_record=key,
                    feedback='understood' if payload['status']=='resolved' else 'still_unclear')
        if 'subject' in payload:
            if payload['subject'] not in ('',*assistant_subjects.labels(db,user.id)): raise HTTPException(422,'科目无效')
            data['subject']=payload['subject']
            data['subject_source']='manual'
        if 'topics' in payload:
            topics=payload['topics']
            if not isinstance(topics,list) or len(topics)>5 or any(not isinstance(t,str) or not 1<=len(t.strip())<=30 for t in topics):
                raise HTTPException(422,'每条记录最多关联 5 个知识点，每个 1–30 字')
            data['topics']=list(dict.fromkeys(t.strip() for t in topics))
        if 'attachments' in payload:
            if not key.startswith('c:') or record(db,user.id,key)[0].kind!='general':
                raise HTTPException(422,'请在综合对话中关联其他学习内容')
            data['attachments']=validate_attachments(db,user.id,payload['attachments'])
        row=db.get(AssistantRecordState,(user.id,key))
        if row: row.data=data;row.updated=int(time.time())
        else: db.add(AssistantRecordState(user_id=user.id,record_key=key,data=data,updated=int(time.time())))
        db.commit()
        if feedback_event:
            from . import learning_events
            learning_events.schedule(user.id,feedback_event['id'])
        return data

    @app.get('/api/assistant/catalog')
    def catalog(kind:str='document', q:str='', user=Depends(current_user), db=Depends(get_db)):
        terms=q.casefold().split()
        found=[]
        def add(item):
            if all(term in item['title'].casefold() for term in terms):
                found.append(item)
        if kind=='document':
            for doc in db.scalars(select(Document).where(Document.user_id==user.id).order_by(Document.created_at.desc())):
                meta=course803.detail(db,doc)
                if meta.get('archived') or meta.get('course_role')=='journal':continue
                add({'kind':kind,'id':doc.id,'title':doc.title,'pages':meta.get('page_count',1),
                     'subject':meta.get('course_module',''),'href':reading.reading_href({'document_id':doc.id})})
        elif kind=='note':
            for note in db.scalars(select(SavedItem).where(SavedItem.user_id==user.id).order_by(SavedItem.updated.desc())):
                add({'kind':kind,'id':note.id,'title':note.title,'href':reading.reading_href({'document_id':note.document_id,'page':note.page}) if note.document_id else ''})
            for note,doc in db.execute(select(ReaderAnnotation,Document).join(Document,Document.id==ReaderAnnotation.document_id)
                                      .where(Document.user_id==user.id,ReaderAnnotation.version==Document.version)):
                if note.value.get('type') not in ('memo','text') or not note.value.get('text','').strip():continue
                item=canonical_attachment(db,user.id,{'kind':'memo','id':doc.id+'|'+note.scope+'|'+note.key})
                add(item)
        elif kind=='question':
            favorites=set(db.execute(select(ReviewFavorite.submission_id,ReviewFavorite.question_id)
                                     .join(Submission,Submission.id==ReviewFavorite.submission_id)
                                     .where(Submission.user_id==user.id)).all())
            for sub,exam in db.execute(select(Submission,Exercise).join(Exercise,Exercise.id==Submission.exercise_id)
                                      .where(Submission.user_id==user.id,Exercise.user_id==user.id).order_by(Submission.created.desc())):
                grades={r['question_id']:r for r in sub.result.get('items',[])}
                for question in exam.snapshot['questions']:
                    grade=grades.get(question['id'])
                    if not grade:continue
                    add({'kind':kind,'id':sub.id+':'+question['id'],'title':question['prompt'],
                         'score':grade.get('score'),'points':question['points'],
                         'favorite':(sub.id,question['id']) in favorites,
                         'paper_year':exam.snapshot['scope'].get('paper_year'),
                         'href':'/practice?'+urlencode({'exercise':exam.id,'ts':sub.id,'tq':question['id']})})
        elif kind=='history':
            for r in rows(db,user.id):
                add({'kind':kind,'id':r['key'],'title':r['title'],'href':'/assistant?'+urlencode({'record':r['key']})})
        elif kind=='news':
            for model,k in ((ArticleEntry,'article'),(VideoEntry,'video')):
                for entry in db.scalars(select(model).where(model.user_id==user.id,model.status.in_(('ready','partial','title_only'))).order_by(model.published.desc()).limit(100)):
                    add({'kind':k,'id':entry.id,'title':entry.title,'href':entry.url if k=='article' else 'https://www.bilibili.com/video/'+entry.bvid+'?p=1'})
        else:raise HTTPException(422,'学习内容分类无效')
        return found[:150]

    @app.get('/api/assistant/legacy/{sid}')
    def legacy(sid:str,user=Depends(current_user),db=Depends(get_db)):
        owned(db,Submission,user.id,sid)
        return [{'id':t.id,'question':t.question,'answer':t.answer} for t in db.scalars(
            select(TutoringTurn).where(TutoringTurn.user_id==user.id,TutoringTurn.submission_id==sid).order_by(TutoringTurn.created))]
