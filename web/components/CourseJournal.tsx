'use client';

import {useEffect,useState} from 'react';
import Link from 'next/link';
import {api,Modal,post} from './Hub';

type Snippet={note_id:string;title:string;block:string;quote:string;question_candidate:boolean};
type Entry=Omit<Snippet,'title'|'question_candidate'>&{id:string;page:number;reflection:string;open_question:number};

export default function CourseJournal({did,page,topic,close}:{did:string;page:number;topic:string;close:()=>void}){
 const [query,setQuery]=useState(''),[data,setData]=useState<{snippets:Snippet[];links:Entry[]}>(),[busy,setBusy]=useState(true),[error,setError]=useState('');
 const [reflections,setReflections]=useState<Record<string,string>>({});
 const load=async(value:string)=>{
  setBusy(true);setError('');
  try{setData(await api('/course803/notes/'+did+'?q='+encodeURIComponent(value)));}
  catch(e){setError((e as Error).message);}
  finally{setBusy(false);}
 };
 useEffect(()=>{void load(topic);},[did,topic]);
 const current=(data?.links||[]).filter(entry=>entry.page===page);
 const openQuestions=(data?.links||[]).filter(entry=>entry.open_question&&entry.page!==page);
 return <Modal title={'当时的笔记 · 第 '+page+' 张'} close={close}>
  <section className="course-journal">
   <form className="reader-search" onSubmit={event=>{event.preventDefault();void load(query);}}>
    <input aria-label="搜索同科旧笔记" value={query} onChange={event=>setQuery(event.target.value)} placeholder="按概念或关键词搜索旧笔记"/>
    <button type="submit" className="secondary" disabled={busy}>搜索</button>
   </form>
   {error&&<p role="alert">{error}</p>}
   {busy&&<p role="status">正在读取学习档案…</p>}
   {!!current.length&&<h3>已关联到本张</h3>}
   {current.map(entry=><article key={entry.id} className="evidence">
    <blockquote>{entry.quote}</blockquote>
    <Link href={'/reading?document='+entry.note_id+'&block='+encodeURIComponent(entry.block)} onClick={close}>回到原笔记</Link>
    <label>现在的理解<textarea value={reflections[entry.id]??entry.reflection} onChange={event=>setReflections({...reflections,[entry.id]:event.target.value})} maxLength={3000}/></label>
    <button className="secondary" disabled={busy} onClick={async()=>{
     try{await post('/course803/journal/'+entry.id,{reflection:reflections[entry.id]??entry.reflection},'PUT');await load(query);}
     catch(e){setError((e as Error).message);}
    }}>保存这次理解</button>
    <button className="quiet" disabled={busy} onClick={async()=>{
     try{await post('/course803/journal/'+entry.id,{open_question:!entry.open_question},'PUT');await load(query);}
     catch(e){setError((e as Error).message);}
    }}>{entry.open_question?'标为已弄清':'记为待弄清'}</button>
    <button className="quiet" disabled={busy} onClick={async()=>{
     try{await api('/course803/journal/'+entry.id,{method:'DELETE'});await load(query);}
     catch(e){setError((e as Error).message);}
    }}>解除关联</button>
   </article>)}
   {!!openQuestions.length&&<details><summary>本讲其他待弄清 · {openQuestions.length}</summary>{openQuestions.map(item=><p key={item.id}><Link href={'/reading?document='+did+'&page='+item.page} onClick={close}>第 {item.page} 张</Link> · {item.quote}</p>)}</details>}
   {!busy&&data?.snippets.length===0&&<p>未找到同科旧笔记片段，可换一个关键词。</p>}
   {data?.snippets.map(item=><article className="evidence" key={item.note_id+item.block}>
    <strong>{item.title}</strong><blockquote>{item.quote}</blockquote>
    <Link href={'/reading?document='+item.note_id+'&block='+encodeURIComponent(item.block)} onClick={close}>打开原笔记</Link>
    <button className="quiet" disabled={busy||current.some(row=>row.note_id===item.note_id&&row.block===item.block)} onClick={async()=>{
     try{await post('/course803/notes/'+did,{note_id:item.note_id,block:item.block,page});await load(query);}
     catch(e){setError((e as Error).message);}
    }}>关联到本张</button>
    {item.question_candidate&&<button className="quiet" disabled={busy||current.some(row=>row.note_id===item.note_id&&row.block===item.block)} onClick={async()=>{
     try{await post('/course803/notes/'+did,{note_id:item.note_id,block:item.block,page,open_question:true});await load(query);}
     catch(e){setError((e as Error).message);}
    }}>关联并记为待弄清</button>}
   </article>)}
  </section>
 </Modal>;
}
