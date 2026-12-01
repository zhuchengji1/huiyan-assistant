'use client';

import {ReactNode,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {api,Modal} from './Hub';
import {publicPath} from './paths';
import LoadingProgress from './LoadingProgress';
import {AssistantHeader,AssistantComposer} from './AssistantChrome';
import RichText from './RichText';
import ReaderIcon from './ReaderIcons';
import {usePromptFiles} from './PromptFiles';
import {tutoringSourceHref, type TutoringThread} from './readerTypes';

type Source={number:number;document_id:string;title:string;page?:number;block?:string};
type Turn={id:string;question:string;answer:string;sources:Source[]};
type ThreadData={exercise_id:string;prompt:string;turns:Turn[]};
type ReadingContext={document_id:string;page:number;block?:string;selection?:string};

export default function QuestionTutor({thread,reading,open,close,onGuide,embedded=false,composerActions,onUnderstanding,understanding=false}:{thread:TutoringThread;reading?:ReadingContext;open:boolean;close:()=>void;onGuide?:()=>void;embedded?:boolean;composerActions?:ReactNode;onUnderstanding?:()=>void;understanding?:boolean}){
 const files=usePromptFiles();
 const [saved,setSaved]=useState<string[]>([]);
 const [data,setData]=useState<ThreadData>(),[message,setMessage]=useState(''),[error,setError]=useState('');
 const [loading,setLoading]=useState(true),[sending,setSending]=useState(false),[expand,setExpand]=useState(false);
 const [draft,setDraft]=useState(''),[progress,setProgress]=useState('正在读取本题');
 const [retry,setRetry]=useState(0);
 const [citations,setCitations]=useState<Source[]|null>(null);
 const composer=useRef<HTMLTextAreaElement>(null),log=useRef<HTMLDivElement>(null),pending=useRef<AbortController>();
 const closeButton=useRef<HTMLButtonElement>(null);
 const endpoint='/submissions/'+encodeURIComponent(thread.submission)+'/questions/'+encodeURIComponent(thread.question)+'/discussion';
 useEffect(()=>{
  const request=new AbortController();
  setLoading(true);setError('');
  api(endpoint,{signal:request.signal}).then(value=>{if(!request.signal.aborted)setData(value);})
   .catch(err=>{if(!request.signal.aborted)setError(err.message);})
   .finally(()=>{if(!request.signal.aborted)setLoading(false);});
  return()=>{request.abort();pending.current?.abort();};
 },[endpoint,retry]);
 useEffect(()=>{
  const request=new AbortController();
  const refresh=()=>{
   if(document.hidden||pending.current)return;
   api(endpoint,{signal:request.signal}).then(value=>{
    if(!request.signal.aborted&&!pending.current)setData(current=>!current?.turns.some(turn=>
     !value.turns.some((saved:Turn)=>saved.id===turn.id))?value:current);
   }).catch(()=>{});
  };
  document.addEventListener('visibilitychange',refresh);
  return()=>{request.abort();document.removeEventListener('visibilitychange',refresh);};
 },[endpoint]);
 useEffect(()=>{if(open&&!embedded)closeButton.current?.focus({preventScroll:true});else setCitations(null);},[open,embedded]);
 useEffect(()=>{if(open&&log.current)log.current.scrollTop=log.current.scrollHeight;},[data,sending,open,draft]);
 async function send(){
  const question=message.trim()||(files.files.length?'请解读附件内容。':'');
  if(!question||files.uploading||pending.current||!data)return;
  const request=new AbortController();pending.current=request;
  setSending(true);setError('');setDraft('');setProgress('正在读取本题');
  try{
   const response=await fetch(publicPath('/api'+endpoint+'/stream'),{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify({message:question,reading,expand,prompt_files:files.ids}),signal:request.signal});
   if(!response.ok)throw Error((await response.json().catch(()=>({}))).detail||'无法开始本题辅导。');
   if(!response.body)throw Error('未收到辅导数据。');
   const reader=response.body.getReader(),decoder=new TextDecoder();
   let buffer='',answer='',turn:Turn|undefined;
   try{
    for(;;){
     const next=await reader.read();
     buffer=(buffer+decoder.decode(next.value,{stream:!next.done})).replace(/\r\n/g,'\n');
     let end;
     while((end=buffer.indexOf('\n\n'))>=0){
      const frame=buffer.slice(0,end);buffer=buffer.slice(end+2);
      const lines=frame.split('\n');
      const type=lines.find(line=>line.startsWith('event:'))?.slice(6).trim();
      const raw=lines.filter(line=>line.startsWith('data:')).map(line=>line.slice(5).trim()).join('\n');
      if(!type||!raw)continue;
      const value=JSON.parse(raw);
      if(type==='progress')setProgress(value.label);
      if(type==='delta'){answer+=value.text;setDraft(answer);}
      if(type==='error')throw Error(value.message);
      if(type==='done')turn=value;
     }
     if(next.done||turn)break;
    }
   }finally{await reader.cancel().catch(()=>{});}
   if(!turn)throw Error('辅导连接中断，本次提问可重试。');
   const savedTurn=turn;
   if(!request.signal.aborted){setData(current=>current&&({...current,turns:[...current.turns,savedTurn]}));setMessage('');files.clear();window.dispatchEvent(new Event('huiyan-conversation-updated'));}
  }catch(err){if(!request.signal.aborted)setError((err as Error).message);}
  finally{if(pending.current===request)pending.current=undefined;if(!request.signal.aborted)setSending(false);}
 }
 const suggestions=[
  {label:'错因',prompt:'解释我的错因，并指出我漏掉的得分点。'},
  {label:'举例',prompt:'用一个例子讲清这道题的关键知识。'},
  {label:'解读引用',prompt:'带我读懂引用页，指出原文如何支持这道题的答案。'},
 ];
 return <aside id={embedded?'hub-question-thread':'question-tutor-popover'} hidden={!open} className={embedded?'hub-question-thread':'huiyan-assistant question-tutor reader-v2-helper reader-assistant-popover'}
  role={embedded?'region':'dialog'} aria-label={embedded?'逐题辅导对话':'慧研小助手'} onKeyDown={event=>{
   if(event.key==='Escape'&&!citations){event.stopPropagation();close();}
  }}>
  {!embedded&&<AssistantHeader subtitle="试卷辅导" close={close} closeRef={closeButton} closeLabel="关闭逐题辅导" actions={<Link href={'/assistant?'+new URLSearchParams({record:'q:'+thread.submission+':'+thread.question})} className="assistant-close" aria-label="在慧研助手中继续此题" title="带着原题、作答和疑问继续"><ReaderIcon name="robot"/></Link>}/>}
  {data&&!embedded&&<div className="question-tutor-topic">
   <p>{data.prompt}</p>
   {reading&&<Link href={'/practice?'+new URLSearchParams({exercise:data.exercise_id,ts:thread.submission,tq:thread.question})}>返回试卷原题</Link>}
   {onGuide&&<button type="button" className="quiet" onClick={onGuide}>返回练习指导</button>}
  </div>}
  <div className="message-scroll question-tutor-log" ref={log} role="log" aria-label="本题对话" aria-live="polite">
   {loading&&<LoadingProgress label="正在读取本题对话…"/>}
   {data?.turns.map(turn=><div key={turn.id}>
    <article className="message user" aria-label="你的提问"><div className="user-bubble">{turn.question}</div></article>
    <article className="message assistant" aria-label="慧研回答">
     <div className="assistant-label"><img src={publicPath('/favicon.svg')} alt=""/>慧研</div>
     <RichText text={turn.answer} citationNumbers={turn.sources.map(source=>source.number)}
      onCitation={number=>setCitations(turn.sources.filter(source=>source.number===number))}/>
     <div className="message-actions">
      <button type="button" aria-label="复制回答" title="复制回答" onClick={()=>navigator.clipboard.writeText(turn.answer)}><ReaderIcon name="excerpt"/></button>
      {!!turn.sources.length&&<button type="button" aria-label="核对原文" title={'核对原文 · '+turn.sources.length} onClick={()=>setCitations(turn.sources)}><ReaderIcon name="outline"/></button>}
      {embedded&&<button type="button" aria-label="存入笔记" title={saved.includes(turn.id)?'已存入笔记':'存入笔记'} disabled={saved.includes(turn.id)} onClick={async event=>{
       const button=event.currentTarget;button.disabled=true;
       try{await api('/notes',{method:'POST',body:JSON.stringify({title:data?.prompt,note:turn.answer,type:'ai',
        sources:turn.sources.map(source=>({document_id:source.document_id,page:source.page,block:source.block}))})});setSaved(old=>[...old,turn.id]);}
       catch(error){setError((error as Error).message);button.disabled=false;}
      }}><ReaderIcon name="notes"/></button>}
      {onUnderstanding&&<button type="button" aria-label={understanding?'标为已理解':'仍不理解'} title={understanding?'标为已理解':'仍不理解'} aria-pressed={understanding} onClick={onUnderstanding}><ReaderIcon name="help"/></button>}
     </div>
    </article>
   </div>)}
   {sending&&<><article className="message user" aria-label="你的提问"><div className="user-bubble">{message.trim()}</div></article>
    {draft?<article className="message assistant"><RichText text={draft} citationNumbers={[]}/></article>:<LoadingProgress label={progress}/>}</>}
  </div>
  {error&&<div className="question-tutor-error" role="alert">{error}
   {!data&&<button type="button" className="secondary" onClick={()=>setRetry(value=>value+1)}>重新加载</button>}
  </div>}
  {data&&<form className="question-tutor-form" onSubmit={event=>{event.preventDefault();void send();}}>
   <div className="question-tutor-suggestions">
    {suggestions.map(({label,prompt})=><button key={label} type="button" disabled={sending} title={prompt}
     onClick={()=>{setMessage(prompt);composer.current?.focus();}}>{label}</button>)}
   </div>
   {reading&&<span className="question-tutor-selection">{reading.selection?'附上选中文字':'附上当前页 · '+reading.page}</span>}
   <AssistantComposer textareaRef={composer} label="对这道题提问" value={message} onChange={setMessage} disabled={sending} canSend={!files.uploading} allowEmpty={embedded&&files.files.length>0} attachments={embedded?files.badges:undefined}
    options={<>{embedded&&files.button}{composerActions}<label className="assistant-scope-option"><input type="checkbox" checked={expand} onChange={event=>setExpand(event.target.checked)}/>扩展查找同科资料</label></>}/>
  </form>}
  {citations&&<Modal title="本轮资料证据" close={()=>setCitations(null)}>
   {citations.map(source=><section className="evidence" key={source.number}>
    <strong>证据 {source.number} · {source.title}</strong>
    <p className="muted">{source.block?'原文段落':'第 '+source.page+' 页'}</p>
    <Link className="text-link" href={tutoringSourceHref(source,thread)} target="_blank" rel="noopener noreferrer">打开对应原页 →</Link>
   </section>)}
  </Modal>}
 </aside>;
}
