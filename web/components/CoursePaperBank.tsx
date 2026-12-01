'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import LoadingProgress from './LoadingProgress';
import {api,Modal} from './Hub';
import ReaderIcon from './ReaderIcons';
import {paperReadingHref} from './readerTypes';

type PaperSet={year:number;files:string[]};
type StyleReview={status:string;remote?:string;error?:string;name?:string;profile?:{rules:{kind:string;text:string;index:number}[];examples:{id:string;location:string;quote:string}[];review_notes:string}};

export default function CoursePaperBank({close}:{close:()=>void}){
 const [sets,setSets]=useState<PaperSet[]>(),[error,setError]=useState('');
 const [year,setYear]=useState(new Date().getFullYear()),[file,setFile]=useState<File|null>(null);
 const [review,setReview]=useState<StyleReview>(),[submitting,setSubmitting]=useState(false);
 const polling=review?.status==='queued'||review?.remote==='pending';
 useEffect(()=>{
  const request=new AbortController();
  const refresh=()=>api('/course803/exam-styles/'+year,{signal:request.signal}).then(setReview).catch(()=>{});
  void refresh();
  const timer=polling?window.setInterval(()=>{if(!document.hidden)void refresh();},3500):undefined;
  return()=>{request.abort();if(timer!==undefined)window.clearInterval(timer);};
 },[year,polling]);
 async function audit(){
  setSubmitting(true);setError('');
  try{
   const form=new FormData();
   if(file)form.append('file',file);
   setReview(await api('/course803/exam-styles/'+year,{method:'POST',body:form}));
  }catch(e){setError((e as Error).message);}
  finally{setSubmitting(false);}
 }
 useEffect(()=>{
  const request=new AbortController();
  api('/course803/paper-sets',{signal:request.signal}).then(setSets)
   .catch(e=>{if(!request.signal.aborted)setError(e.message);});
  return()=>request.abort();
 },[]);
 return <Modal title="803 历年题库" close={close}>
  {error&&<p role="alert">{error}</p>}
  {!sets&&!error&&<LoadingProgress label="正在读取试卷目录…"/>}
  <section className="evidence" aria-label="真题风格审核">
   <h3>真题风格审核</h3>
   <label>真题年份 <input type="number" min={2000} max={2100} value={year}
    disabled={submitting} onChange={event=>{setYear(Number(event.target.value));setReview(undefined);}}/></label>
   <label>上传 PDF 或 DOCX <input type="file" accept=".pdf,.docx" onChange={event=>setFile(event.target.files?.[0]||null)}/></label>
   <button type="button" className="secondary" disabled={submitting||year<2000||year>2100}
    onClick={()=>void audit()}>{file?'审核上传真题':'审核题库同年原件'}</button>
   {review?.status==='queued'&&<LoadingProgress label="正在提取并独立审核真题风格…"/>}
   {review?.status==='rejected'&&<p role="alert">{review.error||'风格审核未通过'}</p>}
   {review?.status==='ready'&&<details>
    <summary>查看已审核题型风格 · {review.profile?.rules.length||0} 项{review.remote==='ready'?' · 已同步 Hindsight':''}</summary>
    {review.profile?.review_notes&&<p>{review.profile.review_notes}</p>}
    <ul>{review.profile?.rules.map(item=><li key={item.index}>{item.text}</li>)}</ul>
    <ul>{review.profile?.examples.map(item=><li key={item.id}>{item.location} · 第 {item.id} 题 · {item.quote}</li>)}</ul>
   </details>}
  </section>
  <div className="paper-set-list">{sets?.slice().sort((a,b)=>b.year-a.year).map(({year,files})=>{
   const primary=files.find(file=>file===year+'.pdf'||file===year+'.docx')||files[0];
   return <div className="paper-set" key={year}>
    <Link href={paperReadingHref(primary,year)} target="_blank" rel="noopener noreferrer">
     <ReaderIcon name="notes"/><strong>{year} 年真题</strong><span aria-hidden="true">↗</span>
    </Link>
    {files.filter(file=>file!==primary&&file!=='深大真题.docx').map(file=><Link className="paper-set-extra" key={file}
     href={paperReadingHref(file,year)} target="_blank" rel="noopener noreferrer">图版 ↗</Link>)}
   </div>;
  })}</div>
 </Modal>;
}
