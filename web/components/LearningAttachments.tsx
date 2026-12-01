'use client';
import {useEffect,useState} from 'react';
import {api,Modal} from './Hub';

export type LearningAttachment={kind:string;id:string;title:string;page?:number|null;href?:string;pages?:number;score?:number|null;points?:number;subject?:string;favorite?:boolean;paper_year?:number};
export const attachmentKey=(item:LearningAttachment)=>item.kind+':'+item.id+':'+(item.page||'');

export default function LearningAttachments({initial,close,save}:{
 initial:LearningAttachment[];close:()=>void;save:(items:LearningAttachment[])=>Promise<void>;
}){
 const [kind,setKind]=useState('document'),[query,setQuery]=useState(''),[rows,setRows]=useState<LearningAttachment[]>([]);
 const [selected,setSelected]=useState(initial),[loading,setLoading]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const [wrongOnly,setWrongOnly]=useState(false);
 useEffect(()=>{
  const request=new AbortController();
  setLoading(true);setRows([]);
  const timer=setTimeout(()=>{
   setError('');
   api('/assistant/catalog?'+new URLSearchParams({kind,q:query}),{signal:request.signal}).then(setRows)
    .catch(error=>{if(!request.signal.aborted)setError(error.message);}).finally(()=>{if(!request.signal.aborted)setLoading(false);});
  },180);
  return()=>{clearTimeout(timer);request.abort();};
 },[kind,query]);
 const isSelected=(item:LearningAttachment)=>selected.some(s=>s.kind===item.kind&&s.id===item.id);
 const shown=kind==='question'&&wrongOnly?rows.filter(row=>row.favorite||row.score!=null&&row.score<(row.points||0)):rows;
 return <Modal title="补充参考（可选）" close={close}>
  <div className="hub-attachment-picker">
   <div className="hub-tabs" role="group" aria-label="学习内容分类">
    {[['document','资料'],['note','笔记'],['question','题目'],['news','每日信息'],['history','历史对话']].map(([value,label])=>
     <button type="button" key={value} aria-pressed={kind===value} onClick={()=>setKind(value)}>{label}</button>)}
   </div>
   <input type="search" aria-label="搜索学习内容" placeholder="按标题搜索" value={query} onChange={event=>setQuery(event.target.value)}/>
   <p className="hub-subtle">已选 {selected.length} / 8{kind==='question'?' · 分析多道题时可请慧研归纳共同错因':''}</p>
   {kind==='question'&&<label className="hub-subtle"><input type="checkbox" checked={wrongOnly} onChange={event=>setWrongOnly(event.target.checked)}/>只看错题或已收藏题目</label>}
   <div className="hub-picker-list">
    {loading?<p role="status">正在读取…</p>:!shown.length?<p className="hub-subtle">没有找到相关内容</p>:shown.map(item=>
     <div className="hub-picker-row" key={item.kind+item.id}>
      <label><input type="checkbox" checked={isSelected(item)} disabled={busy||(!isSelected(item)&&selected.length>=8)}
       onChange={event=>setSelected(items=>event.target.checked?[...items,item]:items.filter(s=>s.kind!==item.kind||s.id!==item.id))}/>
       <span>{item.title}{item.kind==='question'&&<small>{item.score??'—'} / {item.points} 分{item.paper_year?' · '+item.paper_year+' 年真题':''}</small>}</span>
      </label>
      {item.kind==='document'&&isSelected(item)&&<label className="hub-page-field">页码<input type="number" aria-label={'页码：'+item.title}
       placeholder="整份" min={1} max={item.pages||1} value={selected.find(s=>s.kind===item.kind&&s.id===item.id)?.page||''}
       onChange={event=>{const value=event.target.value;setSelected(items=>items.map(s=>s.kind===item.kind&&s.id===item.id?{...s,page:value?Number(value):null}:s));}}/></label>}
     </div>)}
   </div>
   {error&&<p role="alert" className="error">{error}</p>}
   <footer className="hub-dialog-actions">
    <button type="button" className="secondary" onClick={close}>取消</button>
    <button type="button" className="primary" disabled={busy} onClick={async()=>{
     setBusy(true);setError('');try{await save(selected);close();}catch(error){setError((error as Error).message);}finally{setBusy(false);}
    }}>{busy?'保存中…':'使用这些内容'}</button>
   </footer>
  </div>
 </Modal>;
}
