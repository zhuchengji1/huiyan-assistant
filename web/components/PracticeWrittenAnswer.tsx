'use client';
import {useEffect,useId,useRef,useState} from 'react';
import Link from 'next/link';
import ReaderIcon from './ReaderIcons';
import LoadingProgress from './LoadingProgress';
import {createPortal} from 'react-dom';
import {api} from './Hub';
import {practiceReviewHref,tutoringSourceHref,type TutoringThread} from './readerTypes';

export type PhotoAnswer={raw:string;corrected:string;active:'raw'|'corrected';suspect:string[];correction_status?:'ready'|'unavailable'};
type Source={evidence_id:string;document_id:string;physical_page:number;title:string};
type Mark={id:string;point:string;reason:string;status:string;quotes:string[];earned:number;weight:number;citations:Source[]};
const labels:Record<string,string>={met:'命中',wrong:'错误',uncertain:'待核对',missing:'未答到'};
const versions={raw:'原始识别',corrected:'AI 校对'};
const types:Record<string,string>={single:'单选',multiple:'多选',definition:'名词解释',short:'简答',essay:'论述／综合'};
export const questionType=(type:string)=>types[type]||type;
export const cleanReviewText=(text?:string|null)=>(text||'').replace(/[（(【\[]\s*待校对\s*[）)】\]]|待校对[：:]?/g, '').trim();
export const isWritten=(type:string)=>['definition','short','essay'].includes(type);
export const isBlank=(answer:any)=>typeof answer==='string'?!answer.trim():answer?.active?!answer[answer.active]?.trim():!answer?.length;

export function QuestionScore({graded}:{graded:any}){
 if(!graded)return null;
 const points=(grade:any)=>grade?.score==null?'评分未完成':grade.score+' 分'+(grade.needs_review?'（暂计）':'');
 return <div className="practice-question-score">{graded.versions?Object.entries(versions).map(([key,label])=>
  <span key={key}>{label} <strong>{points(graded.versions[key])}</strong></span>):<strong>{points(graded)}</strong>}</div>;
}

function Reason({mark,thread}:{mark:Mark;thread?:TutoringThread}){
 const id=useId(),button=useRef<HTMLButtonElement>(null),popup=useRef<HTMLDivElement>(null);
 const [open,setOpen]=useState(false),[position,setPosition]=useState({top:0,left:0});
 useEffect(()=>{
  if(!open)return;
  const place=()=>{
   const target=button.current?.getBoundingClientRect(),card=popup.current?.getBoundingClientRect();
   if(target&&card)setPosition({left:Math.max(8,Math.min(target.left,innerWidth-card.width-8)),
     top:target.bottom+card.height+12<=innerHeight?target.bottom+4:Math.max(8,target.top-card.height-4)});
  };
  const dismiss=(event:PointerEvent)=>{if(event.target instanceof Node&&!popup.current?.contains(event.target)&&!button.current?.contains(event.target))setOpen(false);};
  const escape=(event:KeyboardEvent)=>{if(event.key==='Escape'){setOpen(false);button.current?.focus();}};
  place();window.addEventListener('resize',place);window.addEventListener('scroll',place,true);
  document.addEventListener('pointerdown',dismiss);document.addEventListener('keydown',escape);
  return()=>{window.removeEventListener('resize',place);window.removeEventListener('scroll',place,true);document.removeEventListener('pointerdown',dismiss);document.removeEventListener('keydown',escape);};
 },[open]);
 return <span className="practice-reason">
  <button type="button" ref={button} aria-label={'查看判分理由：'+cleanReviewText(mark.point)} aria-expanded={open} aria-controls={open?id:undefined} onClick={()=>setOpen(!open)}><ReaderIcon name="help"/></button>
  {open&&createPortal(<div ref={popup} id={id} role="dialog" aria-label="判分理由" className="practice-reason-popup" style={position}>
   <strong>{labels[mark.status]} · {mark.earned}/{mark.weight} 分</strong><p>{cleanReviewText(mark.point)}</p><p>{cleanReviewText(mark.reason)}</p>
   {mark.citations.map(c=><Link key={c.evidence_id} href={thread?tutoringSourceHref({document_id:c.document_id,page:c.physical_page},thread):practiceReviewHref(c.document_id,c.physical_page)} target="_blank" rel="noopener noreferrer">{c.title} · 第 {c.physical_page} 页 ↗</Link>)}
  </div>,document.body)}
 </span>;
}

function AnswerMarkup({text,suspect,marks,thread}:{text:string;suspect:string[];marks:Mark[];thread?:TutoringThread}){
 const missing=marks.filter(mark=>mark.status==='missing');
 const anchors=marks.filter(mark=>mark.status!=='missing').flatMap(mark=>mark.quotes.map(quote=>({mark,start:text.indexOf(quote),end:text.indexOf(quote)+quote.length}))).filter(x=>x.start>=0);
 const flagged=suspect.map(quote=>({start:text.indexOf(quote),end:text.indexOf(quote)+quote.length})).filter(x=>x.start>=0);
 const boundaries=[...new Set([0,text.length,...[...anchors,...flagged].flatMap(x=>[x.start,x.end])])].sort((a,b)=>a-b);
 const priority:Record<string,number>={uncertain:3,wrong:2,met:1};
 return <div className="practice-answer-content practice-annotated-answer"><div>{boundaries.slice(0,-1).map((start,i)=>{
  const end=boundaries[i+1];
  const matching=anchors.filter(x=>x.start<=start&&x.end>=end).sort((a,b)=>priority[b.mark.status]-priority[a.mark.status]);
  const reasons=[...new Map(anchors.filter(x=>x.end===end).map(x=>[x.mark.id,x.mark])).values()];
  return <span key={start}><span data-mark={matching[0]?.mark.status} data-ocr={flagged.some(x=>x.start<=start&&x.end>=end)}>{text.slice(start,end)}</span>
   {reasons.map(mark=><Reason key={mark.id} mark={mark} thread={thread}/>)}</span>;
 })}{!text.trim()&&'（未作答）'}</div>
 {missing.length>0&&<section className="practice-missing-points">
  <h4>未答到</h4>
  <ul>{missing.map(mark=><li key={mark.id}>
   {cleanReviewText(mark.point)} <Reason mark={mark} thread={thread}/>
  </li>)}</ul>
 </section>}
 {marks.filter(mark=>mark.status!=='missing'&&!anchors.some(x=>x.mark.id===mark.id)).map(mark=><p key={mark.id}>{labels[mark.status]} · {cleanReviewText(mark.point)} <Reason mark={mark} thread={thread}/></p>)}
 </div>;
}

export default function PracticeWrittenAnswer({eid,qid,index,value,graded,onChange,onRecognizing,thread,locked=false}:{eid:string;qid:string;index:number;value:string|PhotoAnswer;graded:any;onChange:(value:string|PhotoAnswer)=>void;onRecognizing:(qid:string,busy:boolean)=>void;thread?:TutoringThread;locked?:boolean}){
 const photo=graded?.photo_answer||(typeof value==='object'?value:null);
 const [view,setView]=useState<'raw'|'corrected'>(photo?.active||'raw');
 const [pending,setPending]=useState(false),[error,setError]=useState('');
 const upload=useRef<HTMLInputElement>(null);
 const version=graded?view:photo?.active||'raw';
 const text=photo?photo[version]:graded?.student_answer??value;
 const outcome=graded?.versions?.[version]||graded;
 const suspect=version==='raw'?photo?.suspect||[]:[];
 const recognize=async(input:HTMLInputElement)=>{
  const file=input.files?.[0];input.value='';
  if(!file||pending)return;
  if(text.trim()&&!confirm('用这张照片的识别结果替换本题当前草稿？'))return;
  setError('');setPending(true);onRecognizing(qid,true);
  try{
   const data=new FormData();data.append('file',file);
   const result=await api('/exercises/'+eid+'/questions/'+qid+'/photo',{method:'POST',body:data});
   onChange(result);
  }catch(e){setError((e as Error).message);}
  finally{setPending(false);onRecognizing(qid,false);}
 };
 const marks:Mark[]=(outcome?.points||[]).filter((point:any)=>Array.isArray(point.quotes));
 return <div className="practice-written">
  <div className="practice-answer-box">
   {graded?<AnswerMarkup text={text} suspect={suspect} marks={marks} thread={thread}/>:<>
    <textarea aria-label={'第'+index+'题答案'} value={text} rows={8} disabled={pending||locked} maxLength={12000}
     placeholder="写下你的思路与依据…" onChange={e=>onChange(photo?{...photo,[version]:e.target.value}:e.target.value)}/>
    {!!suspect.length&&<div className="practice-ocr-preview" aria-label="待核对的识别行"><AnswerMarkup text={text} suspect={suspect} marks={[]}/></div>}
   </>}
   {photo&&<div className="practice-answer-toggle" aria-label="转写版本">{Object.entries(versions).map(([key,label])=>
    <button type="button" key={key} aria-pressed={version===key} disabled={locked||pending} onClick={()=>{
     const next=key as PhotoAnswer['active'];if(graded)setView(next);else onChange({...photo,active:next});
    }}>{label}</button>)}</div>}
  </div>
  {!graded&&<div className="practice-photo-actions">
   <button type="button" className="quiet" disabled={pending||locked} onClick={()=>upload.current?.click()}>上传答案</button>
   <input hidden ref={upload} type="file" accept="image/jpeg,image/png,image/webp" aria-label={'上传第'+index+'题手写答案'} onChange={e=>void recognize(e.currentTarget)}/>
  </div>}
  {photo?.correction_status==='unavailable'&&<p className="muted">本次未取得可靠的校对稿，暂以原始识别稿填充。</p>}
  {pending&&<LoadingProgress label="正在识别并校对文字…"/>}{error&&<p role="alert" className="error">{error}</p>}
 </div>;
}
