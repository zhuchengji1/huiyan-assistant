'use client';

import {useEffect,useRef,useState} from 'react';
import {api} from './Hub';
import {AssistantHeader} from './AssistantChrome';
import ChatPanel from './ChatPanel';
import LoadingProgress from './LoadingProgress';
import Link from 'next/link';
import ReaderIcon from './ReaderIcons';

type Question = {id:string;title:string};

export default function PracticeGuide({open,close,questions,onQuestion,exerciseId}:{
 open:boolean; close:()=>void; questions:Question[]; onQuestion:(id:string)=>void;exerciseId?:string;
}){
 const [id,setId]=useState<string|null>(null),[error,setError]=useState(''),[attempt,setAttempt]=useState(0);
 const closeRef=useRef<HTMLButtonElement>(null);
 useEffect(()=>{if(open)closeRef.current?.focus({preventScroll:true});},[open]);
 useEffect(()=>{
  if(!open||id)return;
  const request=new AbortController();
  setError('');
  async function load(){
   try{
    const rooms=await api('/conversations?kind=practice',{signal:request.signal});
    if(request.signal.aborted)return;
    const room=rooms[0]||await api('/conversations',{method:'POST',body:JSON.stringify({kind:'practice'}),signal:request.signal});
    if(!request.signal.aborted)setId(room.id);
   }catch(error){if(!request.signal.aborted)setError((error as Error).message);}
  }
  void load();
  return()=>request.abort();
 },[open,id,attempt]);
 return <aside id="practice-guide-popover" hidden={!open} className="huiyan-assistant question-tutor reader-v2-helper reader-assistant-popover"
  role="dialog" aria-label="慧研小助手" onKeyDown={event=>{
   if(event.key==='Escape'&&event.target instanceof Element&&!event.target.closest('dialog')){event.stopPropagation();close();}
  }}>
  <AssistantHeader subtitle="练习指导" close={close} closeRef={closeRef} closeLabel="关闭练习指导" actions={id?<Link className="assistant-close" href={'/assistant?'+new URLSearchParams({record:'c:'+id})} title="带着当前练习任务继续" aria-label="在慧研助手中继续练习指导"><ReaderIcon name="robot"/></Link>:undefined}/>
  {questions.length>0&&<div className="practice-guide-question">
   <label>逐题辅导 <select value="" onChange={event=>{if(event.target.value)onQuestion(event.target.value);}}>
    <option value="">选择已评阅题目</option>
    {questions.map(question=><option key={question.id} value={question.id}>{question.title}</option>)}
   </select></label>
  </div>}
  {id?<ChatPanel id={id} minimal readingContext={{exercise_id:exerciseId||null} as any} emptyText="可以问怎么安排练习、选择题型，或怎么复盘错题。"/>:
   error?<div className="question-tutor-error" role="alert">{error}
    <button type="button" className="secondary" onClick={()=>setAttempt(n=>n+1)}>重试</button>
   </div>:open&&<LoadingProgress label="正在打开练习指导…"/>}
 </aside>;
}
