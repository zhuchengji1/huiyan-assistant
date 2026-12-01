'use client';
import {useState} from 'react';
import Link from 'next/link';
import {api,post,Modal} from './Hub';
import LoadingProgress from './LoadingProgress';
import ReaderIcon from './ReaderIcons';

type Event={id:string;question:string;feedback:string;created:number;href?:string;result?:{score?:number;max_score?:number}};
type Insight={status:string;observations:{text:string;sources:Pick<Event,'id'|'question'|'href'>[]}[]};
const feedbackLabel:Record<string,string>={not_recorded:'未反馈',understood:'这次已理解',still_unclear:'仍有疑问'};
const statusLabel:Record<string,string>={insufficient:'目前还没有足够的记录归纳出稳定的学习习惯。',disabled:'Hindsight 尚未启用。',unavailable:'暂时读不到 Hindsight 的归纳，请稍后再打开。',changed:'学习记录刚刚更新，重新打开可查看最新结果。'};

export default function MemoryPreferences(){
 const [open,setOpen]=useState(false),[tab,setTab]=useState<'memory'|'events'>('memory');
 const [events,setEvents]=useState<Event[]>(),[insight,setInsight]=useState<Insight>();
 const [error,setError]=useState(''),[busy,setBusy]=useState(false);
 const loadMemory=()=>api('/learning-events/insights').then(setInsight).catch(()=>setInsight({status:'unavailable',observations:[]}));
 const loadEvents=()=>api('/learning-events').then(value=>setEvents(value.items||[])).catch(e=>setError(e.message));
 function show(){
  setTab('memory');setOpen(true);setError('');setInsight(undefined);setEvents(undefined);
  void loadMemory();void loadEvents();
 }
 async function edit(work:()=>Promise<unknown>){
  setBusy(true);setError('');
  try{await work();await loadEvents();setInsight(undefined);void loadMemory();}
  catch(e){setError((e as Error).message);}
  finally{setBusy(false);}
 }
 return <>
  <button type="button" className="hub-action hub-memory-trigger" aria-haspopup="dialog" aria-expanded={open} onClick={show}>
   <ReaderIcon name="history"/>学习记忆
  </button>
  {open&&<Modal title="我的学习记忆" close={()=>setOpen(false)}><div className="memory-workspace">
   <div className="memory-navigation" role="group" aria-label="学习记忆分类">
    <button type="button" aria-pressed={tab==='memory'} onClick={()=>setTab('memory')}><ReaderIcon name="history"/>自动归纳</button>
    <button type="button" aria-pressed={tab==='events'} onClick={()=>setTab('events')}><ReaderIcon name="notes"/>学习经历</button>
   </div>
   {tab==='memory'?<section aria-label="Hindsight 自动归纳" className="memory-section">
    <p className="memory-caption">Hindsight 根据已有对话、练习和反馈自动归纳。</p>
    {!insight?<LoadingProgress label="正在读取学习记忆…"/>:
     insight.observations.length?<div className="memory-insight-list">{insight.observations.map((item,index)=><article key={index} className="memory-insight">
      <p>{item.text}</p><details><summary>查看依据 · {item.sources.length} 条</summary>
       <ul>{item.sources.map(source=><li key={source.id}>{source.href?<Link href={source.href} onClick={()=>setOpen(false)}>{source.question}</Link>:source.question}</li>)}</ul>
      </details>
     </article>)}</div>:<p className="memory-empty">{statusLabel[insight.status]}</p>}
   </section>:<section aria-label="学习经历" className="memory-section">
    {error&&<p role="alert" className="memory-caption">{error}</p>}
    {!events&&!error&&<LoadingProgress label="正在读取学习经历…"/>}
    {events?.length===0&&<p className="memory-empty">完成学习对话或练习后，记录会出现在这里。</p>}
    <div className="memory-event-list">{events?.map(event=><article key={event.id} className="memory-event">
     <div className="memory-event-detail">
      {event.href?<Link href={event.href} onClick={()=>setOpen(false)}>{event.question}</Link>:<strong>{event.question}</strong>}
      <small>{new Date(event.created*1000).toLocaleString('zh-CN')}{typeof event.result?.score==='number'?' · '+event.result.score+' / '+event.result.max_score+' 分':''}</small>
     </div>
     <div className="memory-event-actions">
      <select aria-label={'理解反馈 '+event.id} value={event.feedback} disabled={busy} onChange={e=>{const feedback=e.target.value;void edit(()=>post('/learning-events/'+event.id+'/feedback',{feedback},'PUT'));}}>
       {Object.entries(feedbackLabel).map(([value,label])=><option key={value} value={value}>{label}</option>)}
      </select>
      <button type="button" disabled={busy} aria-label={'删除学习经历 '+event.question} onClick={()=>void edit(()=>post('/learning-events/'+event.id,{},'DELETE'))}>删除</button>
     </div>
    </article>)}</div>
   </section>}
  </div></Modal>}
 </>;
}
