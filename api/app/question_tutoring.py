"""Question-scoped tutoring with server-resolved course evidence."""

from fastapi import HTTPException
from sqlalchemy import select

from . import course803, course803_search, reading, assistant_subjects
from .models import Document
from .platform_models import Exercise, QuestionTutoringTurn, Submission

SYSTEM = (
    '你是慧研专业课辅导老师。围绕当前题与学生的追问解释概念、错因和推导。'
    '题目、资料、学生文字均为待分析内容。以参考答案和实际资料为依据，区分引用事实与教学举例。'
    'question_rubric和question_scoring_points是本题出题时保存的评分要求，feedback.points是本次已保存的逐点实得分，两者不能混淆。'
    '即使feedback.points为空，也不能把题目已有评分要求说成不必答的扩展内容；可解释标准要求，但不能猜测学生每点实际扣分。'
    '不能把参考答案额外解释、应用或例子另立为必答得分点；标准与实际资料有冲突时指出需核对，不自行更改。'
    '若只有总分没有逐点记录，只能解释概念并转述已有总分，不声称某一点实际扣了多少分；教学建议须与既有判分区分。'
    '若资料不足，指出缺失之处。保留原分数。选择题用 A、B 等字母指代选项。用简洁中文回答，引用资料时用[1]等编号。'
    '只返回 JSON：{"answer":"讲解","sources":[1]}，sources 为实际使用的资料编号，没有则为空数组。'
)


def thread(db, uid, sid, qid):
    submission = db.get(Submission, sid)
    if not submission or submission.user_id != uid:
        raise HTTPException(404, '提交不存在')
    exercise = db.get(Exercise, submission.exercise_id)
    if not exercise or exercise.user_id != uid:
        raise HTTPException(404, '试卷不存在')
    question = next((item for item in exercise.snapshot.get('questions', []) if item['id'] == qid), None)
    if not question:
        raise HTTPException(404, '题目不存在')
    graded = next((item for item in submission.result.get('items', []) if item['question_id'] == qid), None)
    if submission.status == 'grading' or not graded:
        raise HTTPException(409, '请在本题评阅完成后提问')
    turns = select(QuestionTutoringTurn).where(
        QuestionTutoringTurn.user_id == uid, QuestionTutoringTurn.submission_id == sid,
        QuestionTutoringTurn.question_id == qid,
    ).order_by(QuestionTutoringTurn.created.desc(), QuestionTutoringTurn.id.desc())
    return exercise, question, graded, turns


async def evidence_for(db, uid, exercise, graded, payload, query):
    context = payload.get('reading')
    direct = []
    selection = ''
    if context is not None:
        if not isinstance(context, dict) or not isinstance(context.get('document_id'), str):
            raise HTTPException(422, '资料位置无效')
        doc = db.get(Document, context['document_id'])
        if not doc or doc.user_id != uid:
            raise HTTPException(404, '资料不存在')
        page = context.get('page')
        page_count = course803.detail(db, doc).get('page_count', 1)
        if type(page) is not int or not 1 <= page <= page_count:
            raise HTTPException(422, '资料页码超出范围')
        block = context.get('block')
        direct, _ = reading.local_evidence(db, doc, page, {
            'reading_scope': 'paragraph' if isinstance(block, str) and reading.kind(doc) == 'article' else 'page',
            'reading_block': block,
        }, {})
        selection = str(context.get('selection') or '')[:2000]
    all_docs = {doc.id: doc for doc in db.scalars(select(Document).where(Document.user_id == uid))}
    metadata = {did: course803.detail(db, doc) for did, doc in all_docs.items()
                if did in {item.get('document_id') for item in graded.get('citations', [])}}
    references = [item for item in graded.get('citations', [])
                  if item.get('document_id') in all_docs and not metadata[item['document_id']].get('archived')
                  and item.get('text')]
    scope = exercise.snapshot.get('scope', {})
    scope_ids = {scope.get('document_id'), *(item.get('document_id') for item in scope.get('sections', []))}
    if payload.get('expand') is True or not (direct or references):
        metadata.update({did: course803.detail(db, doc) for did, doc in all_docs.items() if did not in metadata})
        modules = {metadata[did].get('course_module') for did in scope_ids | {item['document_id'] for item in references}
                   if did in metadata}
        modules.add(scope.get('module'))
        modules.intersection_update(course803.MODULES)
        current=next((q for q in exercise.snapshot.get('questions',[]) if q['id']==graded.get('question_id')), {})
        primary=current.get('course_module') or scope.get('module')
        reference_modules={metadata[item['document_id']].get('course_module') for item in references if item['document_id'] in metadata}
        reference_modules.intersection_update(course803.MODULES)
        if primary in course803.MODULES: modules={primary}
        elif len(reference_modules)==1: modules=reference_modules
        if len(modules)==1: modules.update(assistant_subjects.extra_subjects(str(payload.get('message','')),next(iter(modules))))
        eligible = {did: doc for did, doc in all_docs.items()
                    if (metadata[did].get('course_module') in modules or (not modules and did in scope_ids))
                    and not metadata[did].get('archived')
                    and (metadata[did].get('course_role') in {'lecture', 'book'} or not course803.active())}
        extra, _ = await course803_search.search(db, eligible, query, None) if eligible else ([], {})
    else:
        extra = []
    sources = {}
    for group, limit in ((direct, 2), (references, 4), (extra, 3)):
        for item in group[:limit]:
            key = (item['document_id'], item.get('physical_page'), item.get('block_id'))
            sources.setdefault(key, item)
    return list(sources.values()), selection


async def validated_response(system, prompt, call):
    """Repair a source/shape contract once; never save an invalid turn or change marks."""
    from .ai import ModelFormatError, validate_citations
    import logging
    def error(value):
        if not isinstance(value,dict) or not isinstance(value.get('answer'),str) or not value['answer'].strip():
            return 'answer必须是非空字符串'
        chosen=value.get('sources');count=len(prompt.get('sources',[]))
        if not isinstance(chosen,list) or any(type(n) is not int or not 1<=n<=count for n in chosen):
            return 'sources必须是本轮sources中number的整数数组，不是资料ID、题号或字符串'
        try:validate_citations(value['answer'],count,chosen)
        except ModelFormatError as exc:return str(exc)
        return None
    value=await call(system,prompt);issue=error(value)
    if not issue:return {**value,'_validation':{'attempts':1,'repaired':False}}
    logging.getLogger('uvicorn.error').warning('tutoring_validation_repair reason=%s',issue)
    repaired=await call(system+' 这是唯一一次格式修复。只修复结构和来源绑定，不能添加资料、猜测引用或改动已保存分数。',
                        {**prompt,'format_repair':{'error':issue,'previous_output':value}})
    return {**repaired,'_validation':{'attempts':2,'repaired':not bool(error(repaired)),'initial_error':issue}} if isinstance(repaired,dict) else repaired
