'use client';
import {publicPath} from './paths';

import {useEffect,useState} from 'react';
import Link from 'next/link';
import {api,post,Modal,useHub} from './Hub';
import RichText from './RichText';
import {NoteSource} from './ReaderNotes';
import {ReaderNote} from './readerTypes';
export default function Notebook({close}:{close:()=>void}){
 const h=useHub(),[items,setItems]=useState<ReaderNote[]>([]),[query,setQuery]=useState(''),[editing,setEditing]=useState<string|null>(null),[note,setNote]=useState('');
 useEffect(()=>{let active=true;api('/notes?q='+encodeURIComponent(query)).then(v=>{if(active)setItems(v);}).catch(e=>h.notify(e.message));return()=>{active=false;};},[query]);
 return <Modal title="我的收藏与学习笔记" close={close}><input className="full-input" aria-label="搜索收藏和笔记" placeholder="搜索回答、笔记或标题" value={query} onChange={e=>setQuery(e.target.value)}/><p><a href={publicPath('/api/notes/export')} className="text-link">导出全部笔记 Markdown ↗</a></p>{!items.length&&<p className="empty">还没有匹配的收藏或笔记。</p>}{items.map(n=><section key={n.id} className="evidence"><span className="badge">{({ai:'AI 讲解',topic:'专题笔记',excerpt:'摘录',highlight:'高亮'} as Record<string,string>)[n.type]||'学习笔记'}</span><h3>{n.title}</h3>{n.content&&<RichText text={n.content}/>}{n.note&&<RichText text={n.note}/>}<p className="muted">{n.tags.map(t=>"#"+t).join(" ")}</p>{n.sources.map((source,i)=><NoteSource source={source} key={i} onNavigate={close}/>)}{!n.sources.length&&n.document_id&&<Link href={`/reading?document=${n.document_id}&page=${n.page}`} onClick={close}>v{n.version} · 物理页 {n.page} ↗</Link>}{editing===n.id?<form className="form-stack" onSubmit={async e=>{e.preventDefault();try{const value=await post('/notes/'+n.id,{note},'PUT');setItems(rows=>rows.map(r=>r.id===n.id?value:r));setEditing(null);}catch(err:any){h.notify(err.message);}}}><textarea aria-label="修改收藏笔记" value={note} onChange={e=>setNote(e.target.value)}/><button className="primary">保存笔记</button></form>:<button className="quiet" onClick={()=>{setEditing(n.id);setNote(n.note);}}>编辑个人笔记</button>}</section>)}</Modal>;
}
