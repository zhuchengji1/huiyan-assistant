'use client';

import {useRef,useState} from 'react';
import Link from 'next/link';
import {api,Modal,post,useHub} from './Hub';
import {publicPath} from './paths';

type Photo = {id:string;day:string;kind:string;tag:string;text:string;status:string;error:string};
type Action = 'check'|'expand';
type Review = {reply:string;draft:string;references:{document_id:string;title:string;physical_page:number}[]};
const actions = {check:'笔记检查',expand:'笔记补全'};
const statuses:Record<string,string> = {queued:'识别中',ready:'已识别',empty:'待补录',failed:'识别失败'};
const kinds:Record<string,string> = {notes:'笔记',exercise:'纸质习题',textbook:'批注教材'};

export default function StudyPhotos({records,today,reload}:{records:Photo[];today?:string;reload:()=>Promise<void>}){
 const h=useHub();
 const picker=useRef<HTMLInputElement>(null);
 const [busy,setBusy]=useState(false),[picked,setPicked]=useState<Photo|null>(null),[action,setAction]=useState<Action|null>(null);
 const [choose,setChoose]=useState(false);
 const photos=records.filter(record=>record.day===today);
 const selected=picked&&(records.find(record=>record.id===picked.id)||picked);
 const upload=async(input:HTMLInputElement)=>{
  const file=input.files?.[0];
  if(!file)return;
  setBusy(true);
  try{
   const form=new FormData();
   form.append('file',file);
   const record=await api('/home/photos',{method:'POST',body:form});
   await reload();
   setPicked(record);
   h.notify(record.duplicate?'已打开之前保存的照片。':'照片已保存，正在识别文字。');
  }catch(err:any){h.notify(err.message);}
  finally{input.value='';setBusy(false);}
 };
 const open=(mode:Action)=>{
  setAction(mode);
  if(records.length===1)setPicked(records[0]);else setChoose(true);
 };
 return <>
  <div className="next-actions study-photo-actions" role="group" aria-label="学习照片与笔记">
   <button type="button" className="secondary" onClick={()=>picker.current?.click()} disabled={busy}>{busy?'上传中…':'上传图片'}</button>
   <button type="button" className="secondary" onClick={()=>open('check')}>笔记检查</button>
   <button type="button" className="secondary" onClick={()=>open('expand')}>笔记补全</button>
   <input hidden ref={picker} type="file" accept="image/jpeg,image/png,image/webp" aria-label="上传学习图片" onChange={e=>void upload(e.currentTarget)}/>
  </div>
  {!!photos.length&&<div className="photo-records">{photos.map(record=><button key={record.id} className="photo-record" onClick={()=>{setAction(null);setPicked(record);}}>
   <img src={publicPath('/api/home/photos/'+record.id+'/image')} alt="学习照片" loading="lazy"/>
   <span>{record.tag||kinds[record.kind]}</span><small>{statuses[record.status]}</small>
  </button>)}</div>}
  {choose&&<Modal title={action?actions[action]:'选择学习照片'} close={()=>{setChoose(false);setAction(null);}}>
   <div className="study-photo-picker">
    {records.length?records.map(record=><button key={record.id} className="secondary" onClick={()=>{setChoose(false);setPicked(record);}}>{record.tag||kinds[record.kind]} · {record.day} · {statuses[record.status]}</button>):
     <div><p>先上传图片，识别后即可处理笔记。</p><button className="secondary" onClick={()=>{setChoose(false);picker.current?.click();}}>上传图片</button></div>}
   </div>
  </Modal>}
  {selected&&<PhotoEditor key={selected.id} photo={selected} requested={action} close={()=>{setPicked(null);setAction(null);}} reload={reload}/>}
 </>;
}

function PhotoEditor({photo,requested,close,reload}:{photo:Photo;requested:Action|null;close:()=>void;reload:()=>Promise<void>}){
 const h=useHub();
 const [day,setDay]=useState(photo.day),[kind,setKind]=useState(photo.kind),[tag,setTag]=useState(photo.tag);
 const [edited,setEdited]=useState<string|null>(null),[documentId,setDocumentId]=useState('');
 const [busy,setBusy]=useState(''),[error,setError]=useState(''),[review,setReview]=useState<Review|null>(null);
 const [applied,setApplied]=useState(false);
 const text=edited??photo.text;
 const queued=photo.status==='queued';
 const run=async(mode:Action)=>{
  setError('');setBusy(mode);setReview(null);setApplied(false);
  try{setReview(await post('/home/photos/'+photo.id+'/review',{action:mode,text,tag,document_id:documentId}));}
  catch(err:any){setError(err.message);}
  finally{setBusy('');}
 };
 return <Modal title={requested?actions[requested]:'学习照片'} close={close}>
  <img className="offline-preview" src={publicPath('/api/home/photos/'+photo.id+'/image')} alt="学习照片原图"/>
  <form className="form-stack" onSubmit={async e=>{
   e.preventDefault();setBusy('save');setError('');
   try{await post('/home/photos/'+photo.id,{day,kind,tag,text},'PUT');await reload();close();}
   catch(err:any){setError(err.message);}
   finally{setBusy('');}
  }}>
   <div className="study-photo-fields">
    <label>日期<input type="date" required value={day} onChange={e=>setDay(e.target.value)}/></label>
    <label>类型<select value={kind} onChange={e=>setKind(e.target.value)}>{Object.entries(kinds).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
   </div>
   <label>知识点或章节<input value={tag} maxLength={200} onChange={e=>setTag(e.target.value)}/></label>
   <label>识别文字<textarea rows={7} value={text} maxLength={50000} disabled={queued||!!busy} placeholder={queued?'正在识别印刷文字与手写内容…':'可对照原图修正文字或公式'} onChange={e=>setEdited(e.target.value)}/></label>
   {queued&&<p role="status">正在识别文字。完成后可编辑或请求笔记建议。</p>}
   {photo.error&&<p className="notice">{photo.error}</p>}
   <label>参考资料（可选）<select value={documentId} onChange={e=>setDocumentId(e.target.value)}>
    <option value="">一般学习建议</option>{h.documents.map(doc=><option key={doc.id} value={doc.id}>{doc.title}</option>)}
   </select></label>
   <div className="next-actions">
    {(requested?[requested]:['check','expand'] as const).map(mode=><button key={mode} type="button" className="secondary" disabled={queued||!!busy||!text.trim()} onClick={()=>void run(mode)}>{busy===mode?'生成建议中…':actions[mode]}</button>)}
    <button type="button" className="secondary" disabled={queued||!!busy} onClick={async()=>{
     if(text.trim()&&!confirm('重识别成功后会更新提取文字，继续吗？'))return;
     setBusy('recognize');setError('');
     try{await post('/home/photos/'+photo.id+'/recognize',{});setEdited(null);setReview(null);await reload();}
     catch(err:any){setError(err.message);}
     finally{setBusy('');}
    }}>重新识别</button>
   </div>
   {review&&<section className="study-note-result" aria-live="polite">
    <h3>慧研建议</h3><p>{review.reply}</p>
    {!!review.references.length&&<ol>{review.references.map((ref,i)=><li key={i}><Link href={'/reading?document='+ref.document_id+'&page='+ref.physical_page}>{ref.title} · 第 {ref.physical_page} 页 ↗</Link></li>)}</ol>}
    {!!review.draft&&<><h4>补全草稿</h4><p>{review.draft}</p><button type="button" className="secondary" disabled={applied} onClick={()=>{setEdited(text+'\n\n'+review.draft);setApplied(true);}}>{applied?'已追加到编辑区':'追加到笔记'}</button></>}
   </section>}
   {error&&<p role="alert" className="error">{error}</p>}
   <div className="next-actions">
    <button type="button" className="quiet" disabled={queued||!!busy} onClick={async()=>{
     if(!confirm('删除照片及其文字记录？'))return;
     setBusy('delete');setError('');
     try{await api('/home/photos/'+photo.id,{method:'DELETE'});await reload();close();}
     catch(err:any){setError(err.message);}
     finally{setBusy('');}
    }}>删除记录</button>
    <button className="primary" disabled={queued||!!busy}>保存记录</button>
   </div>
  </form>
 </Modal>;
}
