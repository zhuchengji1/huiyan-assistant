"""Owner-scoped conversational learning state; never textbook evidence."""
import re
import time
from .platform_models import AssistantRecordState

VERSION=2
FOLLOWUP=r'^(?:那|这|它|刚才|上面|还是|再|能再|请再|接着|继续|能接着|请接着)|没懂|不明白|没听懂|举个例子|为什么会这样'

def load(db,uid,key):
    row=db.get(AssistantRecordState,(uid,key))
    return dict((row.data if row else {}).get('learning_task',{}))

def prepare(db,uid,key,question,context):
    state=load(db,uid,key)
    return {**state,'current_question':question[:1200],
            'current_position':{k:context[k] for k in ('document_id','version','physical_page','block_id') if k in context},
            'context_role':'历史学习过程，不是教材证据；未解决不等于能力差'}

def anchor(question,plan,state):
    """Use server-saved user wording only; never add model-generated facts."""
    if plan.get('topic_changed'):return plan
    query=plan['retrieval_query']
    prior=state.get('last_substantive_query','')
    if prior and re.search(FOLLOWUP,question) and plan.get('rewrite')=='original':
        from .assistant_subjects import mentioned
        if not mentioned(question):
            return {**plan,'retrieval_query':prior[:650]+'\n追问：'+question[:650], 'rewrite':'learning_task_anchor',
                    'tasks':(state.get('task_types') or ['knowledge']) if plan.get('tasks')==['clarify'] else plan.get('tasks', ['knowledge'])}
    return plan

def complete(db,uid,key,question,answer,context,status,message_id):
    if status!='complete':return None
    row=db.get(AssistantRecordState,(uid,key))
    data=dict(row.data) if row else {};state=dict(data.get('learning_task',{}))
    if state.get('last_message_id')==message_id:return state
    plan=context.get('task_plan',{})
    if plan.get('topic_changed'):state={}
    query=plan.get('retrieval_query',question)
    explicit_understood=bool(re.fullmatch(r'(?:好的[，, ]*)?(?:我)?(?:明白了|懂了|理解了|知道了|搞懂了)[。！!，, ]*',question))
    open_issue=state.get('unresolved','')
    if re.search(r'没懂|不懂|不理解|没理解|不明白|没明白|没听懂|为什么会这样',question):open_issue=question[:500]
    if explicit_understood:open_issue=''
    if plan.get('tasks')==['clarify']:open_issue=question[:500]
    from .assistant_subjects import mentioned
    substantive=bool(mentioned(question)) or not re.search(FOLLOWUP,question) or plan.get('topic_changed')
    state.update(version=VERSION,task_types=plan.get('tasks', ['knowledge']),subject=context.get('subject',state.get('subject','')),
                 topic=question[:200] if substantive else state.get('topic',question[:200]),
                 last_substantive_query=query[:900] if substantive else state.get('last_substantive_query',query[:900]),
                 last_user_question=question[:1200],last_explanation=answer[:1000],
                 explanation_role='AI历史讲解，仅用于了解讲解过程，不证明知识正确或学生掌握',
                 teaching_type=context.get('teaching_plan',{}).get('type',''),unresolved=open_issue,
                 practice_exercise_id=context.get('practice_task',{}).get('exercise_id'),
                 understanding='user_confirmed' if explicit_understood else 'not_confirmed',
                 references=[{k:e[k] for k in ('evidence_id','document_id','physical_page','title','url') if k in e}
                             for e in context.get('citations',[])[:6]],
                 position={k:context[k] for k in ('document_id','version','physical_page','block_id') if k in context},
                 last_message_id=message_id,updated=int(time.time()))
    data['learning_task']=state
    if row:row.data=data;row.updated=int(time.time())
    else:db.add(AssistantRecordState(user_id=uid,record_key=key,data=data,updated=int(time.time())))
    return state

def describe(state):
    return {k:state[k] for k in ('topic','last_substantive_query','unresolved','last_explanation','understanding','position','references') if k in state}
