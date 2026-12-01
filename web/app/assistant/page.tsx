'use client';

import {CSSProperties,ReactNode,Suspense,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {createPortal} from 'react-dom';
import ChatPanel from '../../components/ChatPanel';
import MemoryPreferences from '../../components/MemoryPreferences';
import QuestionTutor from '../../components/QuestionTutor';
import LearningAttachments,{LearningAttachment,attachmentKey} from '../../components/LearningAttachments';
import ReaderIcon from '../../components/ReaderIcons';
import PinStar from '../../components/PinStar';
import RichText from '../../components/RichText';
import {useHub,api,post,Modal,Citation} from '../../components/Hub';
import {sourceHref} from '../../components/readerTypes';
import './assistant.css';

type LearningRecord={
 key:string;continue_as_new?:boolean;kind:string;title:string;updated:number;subject:string;status?:string;pinned?:boolean;topics?:string[];
 origin_links?:{url:string;title:string}[];conversation_id?:string;submission_id?:string;question_id?:string;exercise_id?:string;origin:string;
 page?:number;document_id?:string;document_title?:string;reading_context?:any;news_items?:any[];
 attachments?:LearningAttachment[];
};
const kinds:Record<string,string>={general:'自主提问',reading:'资料解疑',practice:'练习指导',question:'逐题复盘',home:'消息解读',legacy:'试卷讲解'};
const defaultSubjects:Record<string,string>={gis:'地理信息系统',survey:'测量工程',photo:'摄影测量',remote:'遥感',math:'数学',english:'英语',politics:'政治'};
const date=(timestamp:number)=>new Date(timestamp*1000).toLocaleDateString('zh-CN');
const displayStatus=(status:string|undefined)=>status==='unresolved'?'仍有疑问':status==='resolved'?'已理解':'';
const originLabel=(kind:string)=>kind==='home'?'查看消息':kind==='reading'?'查看资料':['question','practice','legacy'].includes(kind)?'查看原题':'查看来源';

export default function Page(){
 return <Suspense fallback={<div className="hub-loading">正在读取学习记录…</div>}><Assistant/></Suspense>;
}

function Assistant(){
 const [subjects,setSubjects]=useState<Record<string,string>>(defaultSubjects),[shownSubjects,setShownSubjects]=useState<string[]>([]),[addingSubject,setAddingSubject]=useState(false);
 const h=useHub(),[records,setRecords]=useState<LearningRecord[]>([]),[active,setActive]=useState<LearningRecord|null>(null);
 const [query,setQuery]=useState(''),[kind,setKind]=useState(''),[subject,setSubject]=useState(''),[status,setStatus]=useState('');
 const [collapsed,setCollapsed]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState('');
 const [picker,setPicker]=useState(false),[editing,setEditing]=useState(false),[saving,setSaving]=useState(false);
 const [side,setSide]=useState<'sources'|'related'|null>(null),[sources,setSources]=useState<Citation[]>([]),[seed,setSeed]=useState('');
 const [revision,setRevision]=useState(0);
 const [searchOpen,setSearchOpen]=useState(false),[closedGroups,setClosedGroups]=useState<string[]>([]);
 const [filtersOpen,setFiltersOpen]=useState(false),[menu,setMenu]=useState<{record:LearningRecord;anchor:HTMLElement}|null>(null),[deleting,setDeleting]=useState<LearningRecord|null>(null);
 const initialized=useRef(false),current=useRef<LearningRecord|null>(null);
 current.current=active;
 const storage='huiyan-assistant-active:'+h.studentId;


 const filterButton=useRef<HTMLButtonElement>(null);
 const hubRef=useRef<HTMLDivElement>(null),resizeRef=useRef<{id:number;x:number;width:number}|null>(null);
 const [sidebarWidth,setSidebarWidth]=useState(268),[resizing,setResizing]=useState(false);
 const widthStorage='huiyan-assistant-width:'+h.studentId;
 function sidebarMax(){const width=hubRef.current?.clientWidth||window.innerWidth;return Math.max(220,Math.min(520,width-360-(side&&width>1150?310:0)));}
 function adjustWidth(width:number,save=false){const value=Math.round(Math.max(220,Math.min(sidebarMax(),width)));setSidebarWidth(value);if(save)localStorage.setItem(widthStorage,String(value));return value;}
 useEffect(()=>{const stored=Number(localStorage.getItem(widthStorage));setSidebarWidth(Number.isFinite(stored)&&stored>=220?Math.min(520,stored):268);},[widthStorage]);

 useEffect(()=>{try{setClosedGroups(JSON.parse(localStorage.getItem('huiyan-assistant-groups:'+h.studentId)||'[]'));}catch{setClosedGroups([]);}},[h.studentId]);
 function toggleGroup(key:string){setClosedGroups(old=>{const next=old.includes(key)?old.filter(item=>item!==key):[...old,key];localStorage.setItem('huiyan-assistant-groups:'+h.studentId,JSON.stringify(next));return next;});}
 function choose(record:LearningRecord){
  setActive(record);setSide(null);setSeed('');setError('');setMenu(null);
  const group=record.pinned?'pinned':record.kind==='home'?'news':record.subject||'other';
  setClosedGroups(old=>{const next=old.filter(key=>key!==group&&key!=='subjects');localStorage.setItem('huiyan-assistant-groups:'+h.studentId,JSON.stringify(next));return next;});
  localStorage.setItem(storage,record.key);
  window.history.replaceState(null,'','?'+new URLSearchParams({record:record.key}));
  if(window.matchMedia('(max-width:900px)').matches)setCollapsed(true);
 }
 useEffect(()=>{if(!h.ready)return;const key=new URLSearchParams(window.location.search).get('record')||localStorage.getItem(storage);if(key?.startsWith('c:'))void h.loadRoom(key.slice(2)).catch(()=>{});},[h.ready,storage]);
 useEffect(()=>{
  const screen=window.matchMedia('(max-width:900px)');
  const adapt=()=>{if(screen.matches)setCollapsed(true);};
  adapt();screen.addEventListener('change',adapt);
  return()=>screen.removeEventListener('change',adapt);
 },[]);
 useEffect(()=>{
  if(!h.ready)return;
  const request=new AbortController();
  const timer=setTimeout(()=>{
   setLoading(true);
   api((!initialized.current?'/assistant/workspace?':'/assistant/records?')+new URLSearchParams({q:query,kind,subject,status}),{signal:request.signal}).then(data=>{
    const rows=Array.isArray(data)?data:data.records;
    if(!request.signal.aborted&&!Array.isArray(data)){setSubjects(data.labels);setShownSubjects(data.shown);}
    if(request.signal.aborted)return;
    setRecords(rows);
    if(!initialized.current){
     initialized.current=true;
     const key=new URLSearchParams(window.location.search).get('record')||localStorage.getItem(storage);
     const saved=rows.find((row:LearningRecord)=>row.key===key)||rows[0];
     if(saved)choose(saved);
    }else if(current.current){
     const updated=rows.find((row:LearningRecord)=>row.key===current.current?.key);
     if(updated){setActive(updated);if(updated.subject!==current.current?.subject){setClosedGroups(old=>old.filter(key=>key!==updated.subject&&key!=='subjects'));}}
    }
   }).catch(error=>{if(!request.signal.aborted)setError(error.message);})
    .finally(()=>{if(!request.signal.aborted)setLoading(false);});
  },query?180:0);
  return()=>{clearTimeout(timer);request.abort();};
 },[h.ready,storage,query,kind,subject,status,revision]);
 useEffect(()=>{
  const sync=()=>{if(!document.hidden)setRevision(value=>value+1);};
  document.addEventListener('visibilitychange',sync);
  window.addEventListener('huiyan-conversation-updated',sync);
  return()=>{document.removeEventListener('visibilitychange',sync);window.removeEventListener('huiyan-conversation-updated',sync);};
 },[]);
 async function create(items:LearningAttachment[]=[],prompt='',course?:string){
  setSaving(true);
  try{
   const scope=h.documents.filter(doc=>!doc.processing.archived&&['lecture','book'].includes(doc.processing.course_role||'')).map(doc=>doc.id);
   const inherit=items.length===1&&items[0].kind==='history';
   const room=inherit?await post('/assistant/records/'+encodeURIComponent(items[0].id)+'/continue',{}):await post('/conversations',{kind:'general',mode:scope.length?'materials':'exchange',scope});
   const key='c:'+room.id;
   let state:any=room.state||{};
   if(items.length||course)state=await post('/assistant/records/'+encodeURIComponent(key)+'/state',{...(items.length?{attachments:items}:{}),...(course?{subject:course}:{})},'PUT');
   choose({key,kind:'general',title:'新问题',updated:Date.now()/1000,subject:'',origin:'',conversation_id:room.id,...state});
   setSeed(prompt);setRevision(value=>value+1);
   return true;
  }catch(error){setError((error as Error).message);}
  finally{setSaving(false);}
 }
 async function changeState(payload:any,record=active){
  if(!record)return;
  const state=await post('/assistant/records/'+encodeURIComponent(record.key)+'/state',payload,'PUT');
  const updated={...record,...state};
  setRecords(items=>items.map(row=>row.key===record.key?updated:row));
  if(current.current?.key===record.key)setActive(updated);
  setRevision(value=>value+1);
 }
 const attachments=active?.attachments||[];
 const isGeneral=active?.kind==='general';
 const topics=active?.topics||[];
 const [linked,setLinked]=useState<LearningRecord[]>([]);
 const topicKey=topics.join('|');
 useEffect(()=>{
  if(side!=='related'||!topicKey){setLinked([]);return;}
  const request=new AbortController();
  api('/assistant/records',{signal:request.signal}).then(rows=>{
   if(!request.signal.aborted)setLinked(rows.filter((record:LearningRecord)=>record.key!==active?.key&&topics.some(topic=>record.topics?.includes(topic))));
  }).catch(error=>{if(!request.signal.aborted)setError(error.message);});
  return()=>request.abort();
 },[side,active?.key,topicKey]);
 const visible=records;
 const fixedSubjects={gis:'地理信息系统',survey:'测量工程',photo:'摄影测量',remote:'遥感'};
 const groupSubjects={...fixedSubjects,...Object.fromEntries(Object.entries(subjects).filter(([key])=>!['math','english','politics'].includes(key)||shownSubjects.includes(key)||visible.some(record=>record.subject===key))),other:'其他'};
 const groups=[{key:'pinned',label:'置顶',items:visible.filter(record=>record.pinned)},{key:'news',label:'消息解读',items:visible.filter(record=>!record.pinned&&record.kind==='home')},...Object.entries(groupSubjects).map(([key,label])=>({key,label,items:visible.filter(record=>!record.pinned&&record.kind!=='home'&&(record.subject||'other')===key)}))];
 const [legacy,setLegacy]=useState<any[]>([]);
 useEffect(()=>{
  if(active?.kind!=='legacy'){setLegacy([]);return;}
  const request=new AbortController();
  api('/assistant/legacy/'+encodeURIComponent(active.key.split(':')[1]),{signal:request.signal}).then(setLegacy)
   .catch(error=>{if(!request.signal.aborted)setError(error.message);});
  return()=>request.abort();
 },[active?.key]);
 function renderGroup(group:{key:string;label:string;items:LearningRecord[]}){
  return <section className="hub-subject-group" key={group.key}><button className="hub-group-heading" aria-expanded={!closedGroups.includes(group.key)} onClick={()=>toggleGroup(group.key)}><ReaderIcon name={group.key==='pinned'?'notes':'library'}/><span>{group.label}</span><ReaderIcon name="chevron"/></button>{!closedGroups.includes(group.key)&&<>
   {group.items.map(record=><div className={'hub-record'+(active?.key===record.key?' selected':'')} key={record.key}>
    <button type="button" className="hub-record-open" title={record.title} onClick={()=>choose(record)}><RecordTitle text={record.title}/></button>
    <div className="hub-record-tools"><button type="button" className="hub-record-pin" aria-label={(record.pinned?'取消置顶 ':'置顶 ')+record.title} aria-pressed={!!record.pinned} onClick={()=>void changeState({pinned:!record.pinned},record).catch(error=>setError(error.message))}><PinStar active={!!record.pinned}/></button><button className="hub-icon" aria-label={'更多操作：'+record.title} aria-haspopup="menu" aria-expanded={menu?.record.key===record.key} onClick={event=>setMenu(menu?.record.key===record.key?null:{record,anchor:event.currentTarget})}>⋯</button></div>
   </div>)}
   {!group.items.length&&group.key==='news'&&<p className="hub-empty-subject">从首页消息开始解读</p>}
   {!group.items.length&&group.key!=='news'&&<button className="hub-empty-subject" disabled={saving} onClick={()=>{void create([],'',group.key);}}>＋ 新问题</button>}
  </>}</section>;
 }
 return <div ref={hubRef} style={{'--hub-sidebar-width':sidebarWidth+'px'} as CSSProperties} className={'learning-hub'+(collapsed?' hub-sidebar-collapsed':'')+(side?' hub-detail-open':'')+(resizing?' hub-resizing':'')}>
  {collapsed&&<button type="button" className="hub-sidebar-edge" aria-label="展开学习记录" title="展开学习记录" onClick={()=>setCollapsed(false)}><ReaderIcon name="chevron"/></button>}
  <aside className="hub-sidebar">
   <header><strong>学习记录</strong><div className="hub-sidebar-actions">
    <button type="button" className="hub-icon" aria-label="搜索学习记录" title="搜索学习记录" aria-expanded={searchOpen} onClick={()=>setSearchOpen(value=>!value)}><ReaderIcon name="search"/>{query&&<i/>}</button>
    <button ref={filterButton} type="button" className="hub-icon" aria-label="筛选学习记录" title="筛选学习记录" aria-expanded={filtersOpen} onClick={()=>setFiltersOpen(value=>!value)}><ReaderIcon name="filter"/>{(kind||subject||status)&&<i/>}</button>
    <button type="button" className="hub-icon hub-collapse-arrow" aria-label="收起学习记录" title="收起学习记录" onClick={()=>setCollapsed(true)}><ReaderIcon name="chevron"/></button>
   </div></header>
   <button className="hub-new" disabled={saving} onClick={()=>void create()}><ReaderIcon name="write"/>新问题</button>

   {searchOpen&&<input type="search" autoFocus aria-label="搜索学习记录" placeholder="搜索问题、正文或知识点" value={query} onChange={event=>setQuery(event.target.value)}/>}
   {!searchOpen&&query&&<div className="hub-active-filters"><button onClick={()=>{setSearchOpen(true);}}>搜索：{query}</button><button onClick={()=>setQuery('')}>清除搜索</button></div>}
   {filtersOpen&&filterButton.current&&<FilterPopover anchor={filterButton.current} close={()=>setFiltersOpen(false)}>
    <div className="hub-filter-panel"><div className="hub-filter-title"><strong>筛选</strong><button type="button" disabled={!kind&&!subject&&!status} onClick={()=>{setKind('');setSubject('');setStatus('');}}>重置</button></div>
     <fieldset className="hub-filter-section"><legend>对话来源</legend><div className="hub-filter-choices" role="group" aria-label="对话来源筛选">
      {[['','全部'],...Object.entries(kinds)].map(([key,label])=><button type="button" key={key} aria-pressed={kind===key} onClick={()=>setKind(key)}>{label}</button>)}
     </div></fieldset>
     <fieldset className="hub-filter-section"><legend>科目</legend><div className="hub-filter-choices" role="group" aria-label="科目筛选">
      {[['','全部'],...Object.entries(subjects),['other','其他']].map(([key,label])=><button type="button" key={key} title={label} aria-pressed={subject===key} onClick={()=>setSubject(key)}>{label}</button>)}
     </div></fieldset>
     <fieldset className="hub-filter-section"><legend>理解状态</legend><div className="hub-filter-choices" role="group" aria-label="理解状态筛选">
      {[['','全部'],['unresolved','仍有疑问'],['resolved','已理解']].map(([key,label])=><button type="button" key={key} aria-pressed={status===key} onClick={()=>setStatus(key)}>{label}</button>)}
     </div></fieldset>
     <footer className="hub-filter-footer"><span>{visible.length} 条记录</span><button type="button" onClick={()=>setFiltersOpen(false)}>完成</button></footer>
    </div>
   </FilterPopover>}
   {(kind||subject||status)&&<div className="hub-active-filters">{kind&&<button onClick={()=>setKind('')}>{kinds[kind]} ×</button>}{subject&&<button onClick={()=>setSubject('')}>{subjects[subject]||'其他'} ×</button>}{status&&<button onClick={()=>setStatus('')}>{status==='unresolved'?'未解决':'已理解'} ×</button>}<button onClick={()=>{setKind('');setSubject('');setStatus('');}}>清除</button></div>}
   <div className="hub-record-list" aria-busy={loading}>
    {loading&&!visible.length?<p role="status">正在读取…</p>:<>
     {groups[0].items.length>0&&renderGroup(groups[0])}
     <div className="hub-subjects-heading"><button type="button" aria-expanded={!closedGroups.includes('subjects')} onClick={()=>toggleGroup('subjects')}>Subjects<ReaderIcon name="chevron"/></button><button type="button" className="hub-icon" aria-label="添加科目" title="添加科目" onClick={()=>setAddingSubject(true)}><svg aria-hidden="true" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round"><path d="M12 5v14M5 12h14"/></svg></button></div>
     {!closedGroups.includes('subjects')&&groups.slice(1).filter(group=>group.items.length>0||(!query&&!kind&&!subject&&!status&&(['gis','survey','photo','remote','news','other'].includes(group.key)||shownSubjects.includes(group.key)))).map(renderGroup)}
     {!visible.length&&<p className="hub-subtle">没有找到相关记录</p>}
    </>}
   </div>
   <div className="hub-sidebar-resizer" role="separator" aria-label="调整学习记录宽度" aria-orientation="vertical" aria-valuemin={220} aria-valuemax={520} aria-valuenow={sidebarWidth} tabIndex={0} title="拖动调整宽度，双击恢复默认" onDoubleClick={()=>{setSidebarWidth(268);localStorage.setItem(widthStorage,'268');}}
    onPointerDown={event=>{if(event.button!==0)return;event.preventDefault();event.currentTarget.setPointerCapture(event.pointerId);resizeRef.current={id:event.pointerId,x:event.clientX,width:event.currentTarget.parentElement!.getBoundingClientRect().width};setResizing(true);}}
    onPointerMove={event=>{const drag=resizeRef.current;if(drag?.id===event.pointerId)adjustWidth(drag.width+event.clientX-drag.x);}}
    onPointerUp={event=>{const drag=resizeRef.current;if(drag?.id===event.pointerId){adjustWidth(drag.width+event.clientX-drag.x,true);resizeRef.current=null;setResizing(false);event.currentTarget.releasePointerCapture(event.pointerId);}}}
    onPointerCancel={()=>{resizeRef.current=null;setResizing(false);}}
    onLostPointerCapture={()=>{resizeRef.current=null;setResizing(false);}}
    onKeyDown={event=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(event.key)){event.preventDefault();adjustWidth(event.key==='Home'?220:event.key==='End'?sidebarMax():sidebarWidth+(event.key==='ArrowLeft'?-16:16),true);}}}/>
  </aside>
  <main className="hub-main">
   <header className="hub-main-heading">

    <div className="hub-heading-title"><h1>{active?.title||'慧研助手'}</h1>
     <span>{active?kinds[active.kind]:'从一个问题开始，联系资料、题目和此前的思考'}</span></div>
    <div className="hub-heading-actions"><MemoryPreferences/>

     {active&&<button type="button" className="hub-icon" aria-label="编辑记录信息" onClick={()=>setEditing(true)}>⋯</button>}
    </div>
   </header>
   {error&&<div className="hub-error" role="alert">{error}<button type="button" onClick={()=>setError('')}>关闭</button></div>}
   {active&&<div className="hub-context-bar">
    <span className="hub-subject-label">科目 · {subjects[active.subject]||'其他'}</span>
    {displayStatus(active.status)&&<span className="hub-understanding-label">理解状态 · {displayStatus(active.status)}</span>}
    {active.origin&&<Link className="hub-origin-link" href={active.origin} target="_blank" rel="noopener noreferrer" title="在新标签页打开"><ReaderIcon name={active.kind==='reading'?'outline':'notes'}/>{originLabel(active.kind)}</Link>}
    {(active.origin_links?.length||0)>1&&active.origin_links!.map((link,index)=><a key={link.url} className="hub-origin-link" href={link.url} target="_blank" rel="noopener noreferrer" title={link.title}><ReaderIcon name="notes"/>消息原文 {index+1}</a>)}
    {active.document_title&&<span className="hub-document-name">{active.document_title} · 第 {active.page||1} 页</span>}
    {topics.map(topic=><button type="button" className="hub-topic" key={topic} onClick={()=>{setQuery(topic);setSide('related');}}>{topic}</button>)}
    {attachments.length>0&&<button type="button" className="hub-link" onClick={()=>setSide(side==='related'?null:'related')}>已指定参考 · {attachments.length}</button>}
   </div>}
   {attachments.length>0&&<div className="hub-attachment-strip">
    {attachments.map(item=><div key={attachmentKey(item)}><span>{item.title}{item.page?' · 第 '+item.page+' 页':''}</span>
     <button type="button" aria-label={'移除 '+item.title} onClick={()=>void changeState({attachments:attachments.filter(x=>attachmentKey(x)!==attachmentKey(item))}).catch(error=>setError(error.message))}>×</button></div>)}
   </div>}
   <div className="hub-chat-body">
    {!active?<div className="hub-welcome"><ReaderIcon name="robot"/><h2>把相关的内容放在一起想清楚</h2>
     <p>继续已有疑问，或结合资料、题目和笔记提出一个新问题。</p>
     <button type="button" className="hub-new" disabled={saving} onClick={()=>void create()}>＋ 新问题</button></div>:
     active.kind==='question'?<QuestionTutor key={active.key} embedded composerActions={<button type="button" className="hub-reference-tool" aria-label={isGeneral?'指定参考资料':'结合其他资料另问'} title={isGeneral?'可选：指定资料、笔记或题目；不选也会自动检索':'带上本段对话与其他资料，另开一个问题'} onClick={()=>setPicker(true)}><ReaderIcon name="library"/></button>} onUnderstanding={()=>void changeState({status:active.status==='unresolved'?'resolved':'unresolved'}).catch(error=>setError(error.message))} understanding={active.status==='unresolved'} open thread={{submission:active.submission_id!,question:active.question_id!}} close={()=>{}}/>:
     active.kind==='legacy'?<div className="hub-legacy">{legacy.map(turn=><div key={turn.id}><article className="message user"><div className="user-bubble">{turn.question}</div></article><article className="message assistant"><div className="assistant-label">慧研</div><RichText text={turn.answer}/></article></div>)}
      <button className="hub-action" onClick={()=>void create([{kind:'history',id:active.key,title:active.title}],'请结合这段历史讲解继续帮助我理解。')}>带入新问题继续问</button></div>:
     <ChatPanel workspace onSendOverride={active.continue_as_new?async (question,context)=>{try{const room=await post('/assistant/records/'+encodeURIComponent(active.key)+'/new-question',{});choose({key:'c:'+room.id,kind:'general',title:question.slice(0,40),updated:Date.now()/1000,subject:'',origin:'',conversation_id:room.id});setRevision(value=>value+1);h.notify('已转为新问题，使用当前专业课资料检索。');const done=await h.send(room.id,question,context);if(!done)setSeed(question);return done;}catch(error){setError((error as Error).message);return false;}}:undefined} composerActions={<button type="button" className="hub-reference-tool" aria-label={isGeneral?'指定参考资料':'结合其他资料另问'} title={isGeneral?'可选：指定资料、笔记或题目；不选也会自动检索':'带上本段对话与其他资料，另开一个问题'} onClick={()=>setPicker(true)}><ReaderIcon name="library"/></button>} onUnderstanding={()=>void changeState({status:active.status==='unresolved'?'resolved':'unresolved'}).catch(error=>setError(error.message))} understanding={active.status==='unresolved'} key={active.key} id={active.conversation_id!} minimal initialPrompt={seed}
      promptVersion={seed?1:0} emptyText="直接提问即可，慧研会检索课程知识库。也可以补充指定资料、笔记或题目。"
      {...(active.kind==='reading'?{page:active.page||1,readingContext:active.reading_context?.reading_scope?active.reading_context:{reading_scope:'page'},readingLabel:'资料解疑'}:{})}
      {...(active.kind==='home'?{newsItems:active.news_items||[]}:{})}
      onSources={items=>{setSources(items);setSide('sources');}}/>}
   </div>
   {active&&isGeneral&&attachments.some(item=>['note','memo','question'].includes(item.kind))&&<div className="hub-content-actions">
    {isGeneral&&attachments.filter(item=>item.kind==='question').length>0&&<button className="hub-action" onClick={()=>setSeed('请逐题核对我关联的作答与评分，归纳共同错因，解释适用条件，并指出对应的复习资料。')}>归纳错因</button>}
    {isGeneral&&attachments.some(item=>['note','memo'].includes(item.kind))&&<>
     <button className="hub-action" onClick={()=>setSeed('请对照关联的原文检查我的笔记，逐项说明正确、需修改和证据不足的内容，并附上依据。')}>检查笔记</button>
     <button className="hub-action" onClick={()=>setSeed('请对照关联的原文列出笔记遗漏的必要条件和关键内容，给出可补入笔记的建议，并附上依据。')}>建议补全</button>
    </>}

   </div>}
  </main>
  {side&&<aside className="hub-detail">
   <header><strong>{side==='sources'?'本轮依据':'参考内容'}</strong><button type="button" className="hub-icon" aria-label="关闭依据栏" onClick={()=>setSide(null)}><ReaderIcon name="close"/></button></header>
   {side==='sources'?sources.length?<ol className="hub-evidence-list" aria-label="本轮资料出处">{sources.map((source,index)=>{
    const label=<><span className="hub-evidence-number">{index+1}</span><span>{source.title}</span><span className="hub-evidence-launch" aria-hidden="true">↗</span></>;
    return <li key={source.evidence_id+'-'+index}>
     {source.url?<a className="hub-evidence-link" href={source.url} target="_blank" rel="noopener noreferrer">{label}</a>:
      <Link className="hub-evidence-link" href={sourceHref({document_id:source.document_id,page:source.physical_page,block:source.block_id,rect:source.rect})}
       target="_blank" rel="noopener noreferrer" prefetch={false}>{label}</Link>}
    </li>;
   })}</ol>:<p className="hub-subtle">本轮没有原文依据</p>:
    <><p className="hub-subtle">{isGeneral?'参考内容会在发送下一条问题时使用。':'保留原对话；补充参考后将另开问题，带上此前的讨论。'}</p>
     {attachments.map(item=><section key={attachmentKey(item)}><h3>{item.title}</h3>{item.href&&<Link href={item.href} target="_blank" rel="noopener noreferrer">打开原内容 ↗</Link>}</section>)}
     <button className="hub-action" onClick={()=>setPicker(true)}>补充参考</button>
     <h3>相关学习记录</h3>{linked.length?linked.map(record=><button key={record.key} className="hub-related-record" onClick={()=>choose(record)}>{record.title}<small>{kinds[record.kind]}</small></button>):<p className="hub-subtle">可在记录信息中关联知识点，查看具有相同知识点的学习记录。</p>}
     <button type="button" className="hub-link" onClick={()=>{setKind('');setStatus('unresolved');}}>查看未解决的问题</button>
    </>}
  </aside>}
  {menu&&<RecordMenu record={menu.record} anchor={menu.anchor} close={()=>setMenu(null)} pin={()=>{const record=menu.record;setMenu(null);void changeState({pinned:!record.pinned},record).catch(error=>setError(error.message));}} edit={()=>{choose(menu.record);setEditing(true);}} follow={()=>{const record=menu.record;setMenu(null);void create([{kind:'history',id:record.key,title:record.title}],'请结合此前的讨论继续帮助我理解。');}} remove={()=>{setDeleting(menu.record);setMenu(null);}}/>}
  {addingSubject&&<AddSubject close={()=>setAddingSubject(false)} save={async name=>{const item=await post('/assistant/subjects',{name});setSubjects(old=>({...old,[item.key]:item.label}));setShownSubjects(old=>Array.from(new Set([...old,item.key])));setClosedGroups(old=>old.filter(key=>key!=='subjects'&&key!==item.key));}}/>}
  {picker&&<LearningAttachments initial={isGeneral?attachments:active?[{kind:'history',id:active.key,title:active.title}]:[]} close={()=>setPicker(false)} save={async items=>{
   if(isGeneral)await changeState({attachments:items});
   else if(!await create(items))throw Error('创建关联对话失败，请重试');
  }}/>}
  {deleting&&<Modal title="删除对话" close={()=>{if(!saving)setDeleting(null);}}><p className="hub-subtle">删除“{deleting.title}”及其对话记录？{['question','legacy','practice'].includes(deleting.kind)?'试卷、作答和评分会保留。':'原始资料和笔记会保留。'}删除后无法恢复。</p><div className="hub-dialog-actions"><button className="secondary" disabled={saving} onClick={()=>setDeleting(null)}>取消</button><button className="primary" disabled={saving} onClick={async()=>{setSaving(true);try{await api('/assistant/records/'+encodeURIComponent(deleting.key),{method:'DELETE'});if(active?.key===deleting.key){setActive(null);setSide(null);setSeed('');localStorage.removeItem(storage);window.history.replaceState(null,'',window.location.pathname);}setRecords(rows=>rows.filter(row=>row.key!==deleting.key));setDeleting(null);setRevision(value=>value+1);window.dispatchEvent(new Event('huiyan-conversation-updated'));}catch(error){setError((error as Error).message);setDeleting(null);}finally{setSaving(false);}}}>{saving?'正在删除…':'删除'}</button></div></Modal>}
  {editing&&active&&<RecordEditor record={active} close={()=>setEditing(false)} save={changeState} subjects={subjects}/>}
 </div>;
}

function RecordEditor({record,close,save,subjects}:{record:LearningRecord;close:()=>void;save:(data:any)=>Promise<void>;subjects:Record<string,string>}){
 const [title,setTitle]=useState(record.title),[subject,setSubject]=useState(record.subject||''),[topics,setTopics]=useState((record.topics||[]).join('、'));
 const [status,setStatus]=useState(record.status||'open'),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 return <Modal title="记录信息" close={close}><form className="form-stack" onSubmit={async event=>{
  event.preventDefault();setBusy(true);try{await save({title,subject,status,topics:topics.split(/[、,，]/).map(s=>s.trim()).filter(Boolean)});close();}
  catch(error){setError((error as Error).message);}finally{setBusy(false);}
 }}>
  <label>问题标题<input value={title} onChange={event=>setTitle(event.target.value)} required maxLength={120}/></label>
  <label>科目<select value={subject} onChange={event=>setSubject(event.target.value)}><option value="">其他</option>{Object.entries(subjects).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label>
  <label>知识点<input value={topics} onChange={event=>setTopics(event.target.value)} placeholder="例如 空间误差、网络分析"/></label>
  <label>理解状态<select value={status} onChange={event=>setStatus(event.target.value)}><option value="open">进行中</option><option value="unresolved">仍不理解</option><option value="resolved">已理解</option></select></label>
  {error&&<p role="alert" className="error">{error}</p>}<button className="primary" disabled={busy}>保存</button>
 </form></Modal>;
}


function RecordTitle({text}:{text:string}){
 const viewport=useRef<HTMLSpanElement>(null),content=useRef<HTMLElement>(null);
 const [distance,setDistance]=useState(0);
 useEffect(()=>{const measure=()=>setDistance(Math.max(0,(content.current?.scrollWidth||0)-(viewport.current?.clientWidth||0)));measure();const observer=new ResizeObserver(measure);if(viewport.current)observer.observe(viewport.current);return()=>observer.disconnect();},[text]);
 return <span ref={viewport} className={'hub-title-viewport'+(distance>0?' overflowing':'')} style={{'--title-travel':-distance+'px','--title-duration':Math.max(3.5,distance/27+1.5)+'s'} as CSSProperties}><strong ref={content} className="hub-title-text">{text}</strong></span>;
}

function RecordMenu({record,anchor,close,pin,edit,follow,remove}:{record:LearningRecord;anchor:HTMLElement;close:()=>void;pin:()=>void;edit:()=>void;follow:()=>void;remove:()=>void}){
 const ref=useRef<HTMLDivElement>(null),[position,setPosition]=useState({left:0,top:0,ready:false});
 useEffect(()=>{
  const rect=anchor.getBoundingClientRect(),width=204,height=ref.current?.offsetHeight||180;
  setPosition({left:Math.max(8,Math.min(window.innerWidth-width-8,rect.right+6)),top:Math.max(8,Math.min(window.innerHeight-height-8,rect.top)),ready:true});
  ref.current?.querySelector<HTMLButtonElement>('button')?.focus();
  const outside=(event:PointerEvent)=>{if(!ref.current?.contains(event.target as Node)&&!anchor.contains(event.target as Node))close();};
  const dismiss=()=>close();
  document.addEventListener('pointerdown',outside);window.addEventListener('resize',dismiss);window.addEventListener('scroll',dismiss,true);
  return()=>{document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',dismiss);window.removeEventListener('scroll',dismiss,true);};
 },[anchor]);
 return createPortal(<div ref={ref} className="hub-floating-menu" role="menu" aria-label="对话操作" style={{left:position.left,top:position.top,visibility:position.ready?'visible':'hidden'}} onKeyDown={event=>{
  const buttons=Array.from(ref.current?.querySelectorAll<HTMLButtonElement>('button')||[]),index=buttons.indexOf(document.activeElement as HTMLButtonElement);
  if(event.key==='Escape'){event.preventDefault();close();anchor.focus();}
  else if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){event.preventDefault();buttons[event.key==='Home'?0:event.key==='End'?buttons.length-1:(index+(event.key==='ArrowUp'?-1:1)+buttons.length)%buttons.length]?.focus();}
  else if(event.key==='Tab')close();
 }}>

  <button role="menuitem" onClick={edit}><ReaderIcon name="write"/>编辑记录</button>
  <button role="menuitem" onClick={follow}><ReaderIcon name="robot"/>另开问题继续问</button>
  <hr/><button role="menuitem" className="hub-danger" onClick={remove}><ReaderIcon name="close"/>删除对话</button>
 </div>,document.body);
}

function AddSubject({close,save}:{close:()=>void;save:(name:string)=>Promise<void>}){
 const [name,setName]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 return <Modal title="添加科目" close={close}><form className="form-stack" onSubmit={async event=>{event.preventDefault();setBusy(true);setError('');try{await save(name.trim());close();}catch(error){setError((error as Error).message);}finally{setBusy(false);}}}>
  <label>科目名称<input autoFocus value={name} maxLength={30} required onChange={event=>setName(event.target.value)} placeholder="例如 高等数学"/></label>
  {error&&<p role="alert" className="error">{error}</p>}<div className="hub-dialog-actions"><button type="button" className="secondary" onClick={close}>取消</button><button className="primary" disabled={busy||!name.trim()}>{busy?'正在添加…':'添加'}</button></div>
 </form></Modal>;
}


function FilterPopover({anchor,close,children}:{anchor:HTMLElement;close:()=>void;children:ReactNode}){
 const ref=useRef<HTMLDivElement>(null),[position,setPosition]=useState({left:0,top:0,ready:false});
 useEffect(()=>{
  const rect=anchor.getBoundingClientRect(),height=ref.current?.offsetHeight||390,width=288;
  setPosition({left:Math.max(8,Math.min(innerWidth-width-8,rect.right+6)),top:Math.max(8,Math.min(innerHeight-height-8,rect.top)),ready:true});
  ref.current?.focus({preventScroll:true});
  const outside=(event:PointerEvent)=>{if(!ref.current?.contains(event.target as Node)&&!anchor.contains(event.target as Node))close();};
  const resize=()=>close();document.addEventListener('pointerdown',outside);window.addEventListener('resize',resize);
  return()=>{document.removeEventListener('pointerdown',outside);window.removeEventListener('resize',resize);};
 },[anchor]);
 return createPortal(<div ref={ref} role="dialog" tabIndex={-1} aria-label="筛选学习记录" className="hub-filter-popover" style={{left:position.left,top:position.top,visibility:position.ready?'visible':'hidden'}} onKeyDown={event=>{if(event.key==='Escape'){event.preventDefault();close();anchor.focus();}}}>{children}</div>,document.body);
}
