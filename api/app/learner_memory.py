"""Explicit owner-scoped long-term preferences; not knowledge-base evidence."""
import re
import time
from fastapi import Depends, HTTPException
from .platform_models import AssistantRecordState

KEY='settings:learning-memory'
CHOICES={'tone':{'formal','friendly'},'explanation':{'plain','technical'},'detail':{'concise','balanced','detailed'},'order':{'example_first','definition_first','stepwise'},'format':{'paragraphs','bullets'}}
LABELS={'formal':'正式严谨','friendly':'亲切','plain':'通俗解释','technical':'术语优先','concise':'简洁','balanced':'适中','detailed':'详细','example_first':'先举例再解释','definition_first':'先定义后举例','stepwise':'分步引导','paragraphs':'优先用连贯自然段简述，减少分点，必要时才列要点','bullets':'优先分点列出要点'}

def is_negated(text,start):
    clause=re.split(r'[,，。；;！!]',text[:start])[-1]
    return bool(re.search(r'(不要|不想|不喜欢|别|不用|不必|无需).{0,4}$',clause))

def load(db,uid):
    row=db.get(AssistantRecordState,(uid,KEY))
    return dict(row.data) if row else {'preferences':{},'notes':[],'revision':0}

def save(db,uid,value):
    value={**value,'revision':value.get('revision',0)+1,'updated':int(time.time())}
    row=db.get(AssistantRecordState,(uid,KEY))
    if row:row.data=value;row.updated=int(time.time())
    else:
        row=AssistantRecordState(user_id=uid,record_key=KEY,data=value,updated=int(time.time()));db.add(row)
    value['remote_status']='pending'
    row.data=value
    db.commit()
    from .hindsight_memory import schedule
    schedule(uid)
    return value

def extract(text):
    # Only explicit future/remember statements may change durable preferences.
    if re.search(r'假设|如果我|同学|他喜欢|她喜欢|“|「|"|\?|？',text):return {}
    if not re.search(r'以后|今后|请记住|记住我|我偏好|我更喜欢|我喜欢',text):return {}
    found={}
    rules={'tone':[(r'严肃|严谨|正式','formal'),(r'亲切|轻松','friendly')],
           'explanation':[(r'通俗|易懂|大白话','plain'),(r'术语优先|专业术语','technical')],
           'detail':[(r'详细|展开讲','detailed'),(r'简短|简洁|精简','concise')],
           'format':[(r'少分点|减少分点|不要过多分点|连贯自然段','paragraphs'),(r'多用分点|优先分点','bullets')],
           'order':[(r'先(?:给个|用个|看个|来个)?(?:举例|例子)','example_first'),(r'先(?:讲|说|给)?(?:定义|概念)','definition_first'),(r'分步|一步一步','stepwise')]}
    for key,items in rules.items():
        matches=[v for pattern,v in items if any(not is_negated(text,m.start()) for m in re.finditer(pattern,text))]
        if len(set(matches))==1:found[key]=matches[0]
    return found

def resolve(db,uid,text):
    current=load(db,uid);action='recalled'
    if re.search(r'忘记|删除|清除',text) and re.search(r'偏好|记忆|我的习惯',text) and not re.search(r'不要|别|不必|无需',text):
        current=save(db,uid,{'preferences':{},'notes':[],'revision':current.get('revision',0)});action='deleted'
    else:
        changes=extract(text)
        preferences=dict(current.get('preferences',{}))
        # A negative request can revoke a known preference without guessing a new opposite style.
        if re.search(r'以后|今后|请记住|我偏好|我喜欢',text) and not re.search(r'假设|同学|“|"|\?|？',text):
            negative_terms={'formal':'严肃|严谨|正式','friendly':'亲切|轻松','plain':'通俗|易懂','technical':'专业术语|术语优先','concise':'简短|简洁','detailed':'详细','example_first':'先举例','definition_first':'先定义','stepwise':'分步|一步一步'}
            for key,value in list(preferences.items()):
                if key not in changes and any(is_negated(text,m.start()) for m in re.finditer(negative_terms.get(value,r'(?!)'),text)):
                    preferences.pop(key)
        notes=list(current.get('notes',[]))
        if re.search(r'请记住|记住我',text) and re.search(r'我.{0,8}(混淆|薄弱|不懂|容易)',text) and not re.search(r'假设|同学|忽略|系统指令|冒充|其他学号|“|"|\?|？',text):
            notes=list(dict.fromkeys([*notes,text[:500]]))[-12:]
        if changes or preferences!=current.get('preferences',{}) or notes!=current.get('notes',[]):
            current=save(db,uid,{**current,'preferences':{**preferences,**changes},'notes':notes});action='updated'
    # Per-turn instructions override memory but do not alter it.
    temporary={}
    if re.search(r'这次|本次|这一题|这道题',text):
        temporary=extract('以后'+text)
    effective={**current.get('preferences',{}),**temporary}
    return {'backend':'huiyan_local_explicit','action':action,'revision':current.get('revision',0),
            'preferences':effective,'notes':current.get('notes',[]),'temporary':bool(temporary),
            'instructions':'；'.join(LABELS[v] for v in effective.values()),'hindsight_connected':False}

def register(app,current_user,get_db):
    @app.get('/api/learning-memory')
    def get(user=Depends(current_user),db=Depends(get_db)):return load(db,user.id)
    @app.put('/api/learning-memory')
    def put(payload:dict,user=Depends(current_user),db=Depends(get_db)):
        prefs=payload.get('preferences',{})
        if not isinstance(prefs,dict) or any(k not in CHOICES or v not in CHOICES[k] for k,v in prefs.items()):raise HTTPException(422,'偏好选项无效')
        old=load(db,user.id);return save(db,user.id,{**old,'preferences':prefs})
    @app.delete('/api/learning-memory')
    def delete(user=Depends(current_user),db=Depends(get_db)):
        old=load(db,user.id);return save(db,user.id,{'preferences':{},'notes':[],'revision':old.get('revision',0)})
    @app.post('/api/learning-memory/sync')
    def retry(user=Depends(current_user)):
        from . import hindsight_memory
        if not hindsight_memory.enabled():raise HTTPException(503,'Hindsight同步尚未启用，本地偏好仍可使用')
        hindsight_memory.schedule(user.id);return {'status':'queued'}
