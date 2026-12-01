'use client';
import {Suspense,useEffect,useRef,useState} from 'react';
import {useSearchParams} from 'next/navigation';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import {useHub,api,post,useActivity,Modal} from '../../components/Hub';
import RichText from '../../components/RichText';
import ReaderAssistantDock from '../../components/ReaderAssistantDock';
const PracticeGuide=dynamic(()=>import('../../components/PracticeGuide'));
const QuestionTutor=dynamic(()=>import('../../components/QuestionTutor'));
const CoursePaperBank=dynamic(()=>import('../../components/CoursePaperBank'));
import './practice.css';
import {paperReadingHref,practiceReviewHref,tutoringSourceHref,type TutoringThread} from '../../components/readerTypes';
import LoadingProgress from '../../components/LoadingProgress';
import ReaderIcon from '../../components/ReaderIcons';
import PinStar from '../../components/PinStar';
import PracticeWrittenAnswer,{cleanReviewText,QuestionScore,isBlank,isWritten,questionType} from '../../components/PracticeWrittenAnswer';

type PracticeMode='custom'|'original'|'simulation';
type MaterialRange={document_id:string;start_page:number;end_page:number;title:string};
type Catalog={books:Record<string,{title:string;start:number;end:number}[]>;years:{year:number;count:number}[];simulation_year:number;outline:{url:string}};
const rangeKey=(range:MaterialRange)=>[range.document_id,range.start_page,range.end_page].join(':');

const subjects={gis:'地理信息系统',photo:'摄影测量',remote:'遥感',survey:'测量工程'};
export default function Page(){return <Suspense fallback={<LoadingProgress label="正在准备练习…"/>}><Practice/></Suspense>;}
function Practice(){
 const {studentId}=useHub(),params=useSearchParams();
 return <PracticeSession key={JSON.stringify([studentId,params.toString()])}/>;
}

type ReferenceSource={evidence_id:string;document_id:string;physical_page:number;title:string};

function ReferenceAnswer({id,answer,explanation,sources=[],thread,askButton}:{id:string;answer?:string|number[];explanation?:string;sources?:ReferenceSource[];thread?:TutoringThread;askButton?:React.ReactNode}){
 const [expanded,setExpanded]=useState(false);
 const reference=Array.isArray(answer)?answer.map(index=>String.fromCharCode(65+index)).join('、'):cleanReviewText(answer||'');
 const analysis=cleanReviewText(explanation||'');
 if(!reference&&!analysis&&!sources.length&&!askButton)return null;
 return <section className="practice-answer-box practice-reference">
  <header className="practice-reference-heading">
   <button type="button" className="practice-reference-toggle" onClick={()=>setExpanded(open=>!open)}
    aria-expanded={expanded} aria-controls={id}>
    <ReaderIcon name="notes"/>参考答案与解析<span className="practice-reference-chevron"><ReaderIcon name="chevron"/></span>
   </button>
   {askButton}
  </header>
  {expanded&&<div id={id} className="practice-answer-content practice-reference-content">
   {(reference||sources.length>0)&&<section>
    <h4>参考答案</h4>
    {reference&&<RichText text={reference}/>}
    {sources.length>0&&<div className="source-links practice-reference-sources">{sources.map(source=><Link key={source.evidence_id}
     href={thread?tutoringSourceHref({document_id:source.document_id,page:source.physical_page},thread):practiceReviewHref(source.document_id,source.physical_page)} target="_blank" rel="noopener noreferrer">
     {source.title} · 物理页 {source.physical_page} ↗
    </Link>)}</div>}
   </section>}
   {analysis&&<section><h4>解析</h4><RichText text={analysis}/></section>}
  </div>}
 </section>;
}

function PracticeSession(){
 const h=useHub(),params=useSearchParams();const [count,setCount]=useState(3),[types,setTypes]=useState(['single','multiple','short']),[level,setLevel]=useState('标准'),[focus,setFocus]=useState('章节重点'),[busy,setBusy]=useState(false),[exercise,setExercise]=useState<any>(null),[answers,setAnswers]=useState<any>({}),[result,setResult]=useState<any>(null),[history,setHistory]=useState<any[]>([]),[review,setReview]=useState<any[]>([]),[saveState,setSaveState]=useState('');const submitKey=useRef(''),saveQueue=useRef<Promise<any>>(Promise.resolve());
 const [submissions,setSubmissions]=useState<any[]>([]);
 const latestAnswers=useRef<any>({});
 const [settingsOpen,setSettingsOpen]=useState(true);
 const [restored,setRestored]=useState(false),[opening,setOpening]=useState(false),[openError,setOpenError]=useState('');
 const [historyLoading,setHistoryLoading]=useState(true);
 const openRequest=useRef<AbortController>();
 const resumeKey=useRef('');
 const [tutor,setTutor]=useState<TutoringThread|null>(null);
 const [tutorOpen,setTutorOpen]=useState(false),[tutorMounted,setTutorMounted]=useState(false);
 useEffect(()=>{if(tutorOpen)setTutorMounted(true);},[tutorOpen]);
 const tutorDock=useRef<HTMLButtonElement>(null);
 const linkedSubmission=params.get('ts'),linkedQuestion=params.get('tq'),linkedExercise=params.get('exercise');
 useEffect(()=>{
  if(linkedSubmission&&linkedSubmission===result?.id&&linkedQuestion&&result?.result?.items?.some((item:any)=>item.question_id===linkedQuestion)){
   setTutor({submission:linkedSubmission,question:linkedQuestion});setTutorOpen(true);
   requestAnimationFrame(()=>document.getElementById('practice-question-'+linkedQuestion)?.scrollIntoView({block:'start'}));
  }
 },[linkedSubmission,linkedQuestion,result?.id]);
 const storageKey='huiyan-practice:'+h.studentId;
 const [recognizing,setRecognizing]=useState<string[]>([]);
 const trackRecognition=(id:string,pending:boolean)=>setRecognizing(ids=>pending?[...ids,id]:ids.filter(item=>item!==id));
 const [materialsOpen,setMaterialsOpen]=useState(false);
 const [papersOpen,setPapersOpen]=useState(false),[selectedRanges,setSelectedRanges]=useState<MaterialRange[]>([]);
 const [mode,setMode]=useState<PracticeMode>('custom'),[paperYear,setPaperYear]=useState(0),[catalog,setCatalog]=useState<Catalog>(),[catalogError,setCatalogError]=useState('');
 const readyBooks=h.documents.filter(doc=>doc.status==='ready'&&doc.processing.course_role==='book').map(doc=>doc.id+':'+doc.version).sort().join(',');
 useEffect(()=>{
  if(!h.ready)return;
  const request=new AbortController();
  api('/practice/catalog',{signal:request.signal}).then(setCatalog).catch(e=>{if(!request.signal.aborted)setCatalogError(e.message);});
  return()=>request.abort();
 },[h.ready,readyBooks]);
 useActivity('practice',selectedRanges[0]?.document_id,undefined,busy);
 const materials=h.documents.filter(doc=>doc.processing.course_role!=='journal'&&!doc.processing.archived);
 const groups=Object.entries(subjects).map(([key,label])=>({key,label,docs:materials.filter(doc=>doc.processing.course_module===key).sort((a,b)=>(a.processing.lecture_number||Infinity)-(b.processing.lecture_number||Infinity))}));
 const chapter=materials.find(doc=>doc.id===selectedRanges[0]?.document_id);
 const lectures=groups.flatMap(group=>group.docs).filter(doc=>doc.processing.course_role==='lecture');
 const selectedSlides=lectures.filter(doc=>selectedRanges.some(range=>range.document_id===doc.id));
 const isRelated=(module:string|undefined,title:string)=>selectedSlides.some(doc=>{
  if(doc.processing.course_module!==module)return false;
  const clean=(text:string)=>text.replace(/^第?\d+讲?[\s.、-]*|第[一二三四五六七八九十\d]+章/g,'')
   .replace(/地理信息系统原理|测量学原理|摄影测量学|遥感原理与应用|数据科学|[^\p{Script=Han}]/gu,'');
  const text=clean(doc.title), heading=clean(title);
  return heading.length>=2&&Array.from({length:heading.length-1},(_,index)=>heading.slice(index,index+2)).some(term=>text.includes(term));
 });
 const renderRange=(item:MaterialRange,related:boolean)=>{
  const selected=selectedRanges.some(range=>rangeKey(range)===rangeKey(item)
   ||range.document_id===item.document_id&&lectures.some(doc=>doc.id===item.document_id));
  const module=materials.find(doc=>doc.id===item.document_id)?.processing.course_module;
  return <label className="practice-material-option" data-related={related} key={rangeKey(item)}>
   <input type="checkbox" checked={selected} disabled={busy||(!selected&&(selectedRanges.length>=10||(focus==='单科考核'&&!!chapter&&chapter.processing.course_module!==module)))}
    onChange={()=>{
     generationKey.current='';
     setSelectedRanges(current=>selected?current.filter(range=>rangeKey(range)!==rangeKey(item)
      &&!(range.document_id===item.document_id&&lectures.some(doc=>doc.id===item.document_id))):[...current,item]);
    }}/>
   <span>{item.title}{related&&<small className="practice-related-label">与已选课件相关</small>}</span>
  </label>;
 };
 const exerciseArea=useRef<HTMLElement>(null);
 const [recordPanel,setRecordPanel]=useState<'history'|'review'|null>(null);
 const [pins,setPins]=useState<{history:string[];review:string[]}>({history:[],review:[]});
 const [updatingPin,setUpdatingPin]=useState('');
 const changePin=async(kind:'history'|'review',id:string)=>{
  setUpdatingPin(id);
  const pinned=!pins[kind].includes(id);
  try{
   await post('/practice/pins/'+kind+'/'+encodeURIComponent(id),{pinned},'PUT');
   setPins(previous=>({...previous,[kind]:pinned?[id,...previous[kind]]:previous[kind].filter(item=>item!==id)}));
  }catch(error){h.notify((error as Error).message);}
  finally{setUpdatingPin('');}
 };
 const pinOrder=(kind:'history'|'review',id:string)=>{
  const index=pins[kind].indexOf(id);
  return index===-1?Infinity:index;
 };
 const renderPin=(kind:'history'|'review',id:string,title:string)=>{
  const pinned=pins[kind].includes(id);
  return <button type="button" className="pin-star-button" disabled={!!updatingPin} aria-pressed={pinned}
   aria-label={(pinned?'取消置顶 ':'置顶 ')+title} onClick={()=>void changePin(kind,id)}><PinStar active={pinned}/></button>;
 };
 const [reviewTarget,setReviewTarget]=useState<{qid:string;sid:string}>();
 const [savingFavorite,setSavingFavorite]=useState<string>();
 useEffect(()=>{
  if(opening||!reviewTarget||result?.id!==reviewTarget.sid)return;
  const question=document.getElementById('practice-question-'+reviewTarget.qid);
  if(question){question.scrollIntoView({block:'start'});setReviewTarget(undefined);}
 },[opening,reviewTarget,result?.id]);
 const reviewItems=review.find(row=>row.submission_id===result?.id)?.items||[];
 const toggleFavorite=async(qid:string,selected:boolean)=>{
  setSavingFavorite(qid);
  try{
   await post('/review/'+result.id+'/'+qid,{favorite:!selected},'PUT');
   setReview(await api('/review'));
  }catch(e){h.notify((e as Error).message);}
  finally{setSavingFavorite(undefined);}
 };
 const referencePending=exercise?.questions.filter((question:any)=>question.reference_pending).length||0;
 const exerciseId=exercise?.id;
 useEffect(()=>{
  if(!exerciseId||!referencePending)return;
  const request=new AbortController();
  let timer:ReturnType<typeof setTimeout>;
  const refreshQuestions=async()=>{
   try{
    const next=await api('/exercises/'+exerciseId,{signal:request.signal});
    if(!request.signal.aborted)setExercise((current:any)=>current?.id===exerciseId?{...current,questions:next.questions}:current);
   }catch{}
   if(!request.signal.aborted)timer=setTimeout(refreshQuestions,2500);
  };
  timer=setTimeout(refreshQuestions,1000);
  return()=>{request.abort();clearTimeout(timer);};
 },[exerciseId,referencePending]);
 useEffect(()=>{
  if(exercise?.id&&window.matchMedia('(max-width:900px)').matches)exerciseArea.current?.scrollIntoView({block:'start'});
 },[exercise?.id]);
 useEffect(()=>{
  if(!restored||!params.has('document'))return;
  const document=materials.find(item=>item.id===params.get('document'));
  if(document)setSelectedRanges([{document_id:document.id,title:document.title,
   start_page:Number(params.get('start'))||1,end_page:Number(params.get('end'))||1}]);
 },[restored,h.documents]);
 const refresh=async()=>{const [past,wrong]=await Promise.all([api('/exercises'),api('/review')]);setHistory(past);setReview(wrong);};
 useEffect(()=>{
  if(h.ready)api('/practice/pins').then(setPins).catch(error=>h.notify(error.message));
 },[h.ready]);
 useEffect(()=>{
  if(h.ready)refresh().catch(e=>h.notify(e.message)).finally(()=>setHistoryLoading(false));
 },[h.ready]);
 const load=async(id:string,view?:string)=>{
  openRequest.current?.abort();
  const request=new AbortController();openRequest.current=request;
  setOpening(true);setOpenError('');
  try{
   const value=await api('/exercises/'+id,{signal:request.signal});
   if(request.signal.aborted)return;
   let draft=value.draft||{};
   try{draft=JSON.parse(localStorage.getItem('huiyan-exercise-'+id)||'null')||draft;}catch{}
   setExercise(value);latestAnswers.current=draft;setAnswers(draft);
   const submissions=value.submissions||[];
   setSubmissions(submissions);
   setResult(view==='draft'?null:submissions.find((item:any)=>item.id===view)||submissions[0]||null);
   submitKey.current=crypto.randomUUID();setSaveState('已恢复作答草稿');
  }catch(e){if(!request.signal.aborted)setOpenError((e as Error).message);}
  finally{if(!request.signal.aborted)setOpening(false);}
 };
 useEffect(()=>{
  if(!h.ready||!h.studentId)return;
  try{
   const saved=JSON.parse(localStorage.getItem(storageKey)||'null');
   if(saved){
    if(!params.has('document')){
     setMode(saved.practiceMode||'custom');setPaperYear(saved.paperYear||0);
     const prior=[saved.did,...(saved.extras||[])].filter(Boolean);
     setSelectedRanges(saved.materialRanges||prior.flatMap((id:string,index:number)=>{
      const doc=materials.find(item=>item.id===id);
      return doc?[{document_id:id,title:doc.title,start_page:index?1:saved.start||1,end_page:index?doc.processing.page_count||1:saved.end||1}]:[];
     }));
    }
    setCount(saved.count);setTypes(saved.types);setLevel(saved.gradingLevel||'标准');setFocus(saved.questionFocus==='知识细节'?'章节知识点':saved.questionFocus==='重点与细节'?'章节重点':saved.questionFocus||'章节重点');setSettingsOpen(saved.settingsOpen);
    if(!linkedExercise&&saved.exerciseId)void load(saved.exerciseId,saved.view);
    resumeKey.current=saved.pending||'';
    generationKey.current=resumeKey.current;
   }else if(!linkedExercise&&!params.has('document')){
    const request=new AbortController();openRequest.current=request;setOpening(true);
    api('/exercises',{signal:request.signal}).then(rows=>{
     if(request.signal.aborted)return;
     if(rows[0])void load(rows[0].id);else setOpening(false);
    }).catch(()=>{if(!request.signal.aborted)setOpening(false);});
   }
  }catch{}
  if(linkedExercise)void load(linkedExercise,linkedSubmission||undefined);
  setRestored(true);
  return()=>openRequest.current?.abort();
 },[h.ready,storageKey]);
 useEffect(()=>{
  if(!restored||!h.studentId)return;
  try{
   const previous=JSON.parse(localStorage.getItem(storageKey)||'{}');
   const viewed=opening||openError?{exerciseId:previous.exerciseId,view:previous.view}:{exerciseId:exercise?.id,view:result?.id||'draft'};
   localStorage.setItem(storageKey,JSON.stringify({count,types,gradingLevel:level,questionFocus:focus,materialRanges:selectedRanges,practiceMode:mode,paperYear,settingsOpen,...viewed,pending:generationKey.current}));
  }catch{}
 },[restored,opening,openError,storageKey,count,types,level,focus,selectedRanges,mode,paperYear,settingsOpen,exercise?.id,result?.id]);
 const saveAnswers=(next:any)=>{
  latestAnswers.current=next;
  setAnswers(next);setSaveState('保存中…');
  let cached=false;
  try{localStorage.setItem('huiyan-exercise-'+exercise.id,JSON.stringify(next));cached=true;}catch{}
  const eid=exercise.id;
  saveQueue.current=saveQueue.current.catch(()=>{}).then(()=>post('/exercises/'+eid+'/draft',next,'PUT'))
   .then(()=>setSaveState('草稿已保存'))
   .catch(e=>setSaveState((cached?'本机已保留草稿，':'')+'服务器保存失败：'+e.message));
 };
 const change=(qid:string,value:any)=>saveAnswers({...latestAnswers.current,[qid]:value});
 const revisionTarget=useRef<HTMLElement|null>(null);
 const revise=(button:HTMLButtonElement)=>{
  revisionTarget.current=button.closest('.question-card');
  const previous=result.answers||Object.fromEntries((result.result?.items||[])
   .map((item:any)=>[item.question_id,item.photo_answer??item.student_answer])
   .filter(([,value]:[string,unknown])=>value!=null));
  submitKey.current=crypto.randomUUID();
  saveAnswers(previous);
  setResult(null);
 };
 useEffect(()=>{
  if(result||!revisionTarget.current)return;
  const question=revisionTarget.current;
  revisionTarget.current=null;
  question.querySelector<HTMLElement>('textarea,input[type=radio]:checked,input[type=checkbox]:checked')?.focus({preventScroll:true});
  if(!question.contains(document.activeElement)){
   question.querySelector<HTMLElement>('input[type=radio],input[type=checkbox]')?.focus({preventScroll:true});
  }
  question.scrollIntoView({block:'nearest'});
 },[result]);
 const showSubmission=(value:any)=>{
  setResult(value);
  setSubmissions(rows=>rows.some(row=>row.id===value.id)?rows.map(row=>row.id===value.id?value:row):[value,...rows]);
 };

 const [styleYear,setStyleYear]=useState(0),[styleYears,setStyleYears]=useState<number[]>([]);
 useEffect(()=>{
  if(mode!=='simulation')return;
  const request=new AbortController();
  api('/course803/exam-styles',{signal:request.signal}).then((rows:{year:number;status:string}[])=>
    setStyleYears(rows.filter(row=>row.status==='ready').map(row=>row.year).sort((a,b)=>b-a))).catch(()=>{});
  return()=>request.abort();
 },[mode,papersOpen]);
 const generationKey=useRef('');
 const [generationProgress,setGenerationProgress]=useState<{value:number;max:number}>();
 const [generation,setGeneration]=useState(''),[generationError,setGenerationError]=useState('');
 const polling=useRef<AbortController>();
 useEffect(()=>()=>polling.current?.abort(),[]);
 const generate=async(resuming=false)=>{
  if((mode==='custom'&&!selectedRanges.length&&!resuming)||polling.current)return;
  const controller=new AbortController();
  polling.current=controller;
  setBusy(true);setGenerationProgress(undefined);setGeneration('准备测验…');setGenerationError('');
  const key=generationKey.current||crypto.randomUUID();
  generationKey.current=key;
  try{
   if(!resuming){
    const first=selectedRanges[0];
    const payload=mode==='custom'?{
     document_id:first.document_id,start_page:first.start_page,end_page:first.end_page,material_ranges:selectedRanges,
     count,types,question_focus:focus,grading_level:level,
    }:{paper_year:paperYear,...(mode==='simulation'&&styleYear?{style_year:styleYear}:{})};
    await post('/exercise-jobs',{...payload,practice_mode:mode,request_key:key});
   }
   savePendingJob(key);
   while(!controller.signal.aborted){
    const job=await api('/exercise-jobs/'+encodeURIComponent(key),{signal:controller.signal});
    if(job.status==='failed'){generationKey.current='';savePendingJob('');throw Error(job.error);}
    if(job.status==='complete'){
     openRequest.current?.abort();setOpening(false);setOpenError('');generationKey.current='';savePendingJob('',job.exercise.id);setExercise(job.exercise);latestAnswers.current=job.exercise.draft||{};setAnswers(latestAnswers.current);setSubmissions([]);setResult(null);
     submitKey.current=crypto.randomUUID();
     void refresh().catch(error=>h.notify(error.message));
     break;
    }
    if(job.total){setGenerationProgress({value:job.completed,max:job.total});setGeneration('已通过 '+job.completed+' / '+job.total+' 题'+(job.attempt>1?' · 正在重试第 '+job.question+' 题':''));}
    await new Promise(resolve=>setTimeout(resolve,1500));
   }
  }catch(e){
   if(!controller.signal.aborted){
    if((e as Error).message.includes('已过期')){generationKey.current='';savePendingJob('');}
    setGenerationError((e as Error).message);
   }
  }finally{
   polling.current=undefined;
   if(!controller.signal.aborted){setBusy(false);setGeneration('');}
  }
 };
 function savePendingJob(pending:string,exerciseId?:string){
  try{const saved=JSON.parse(localStorage.getItem(storageKey)||'{}');localStorage.setItem(storageKey,JSON.stringify({...saved,pending,...(exerciseId?{exerciseId,view:'draft'}:{})}));}catch{}
 }
 useEffect(()=>{
  if(!restored||!resumeKey.current)return;
  generationKey.current=resumeKey.current;resumeKey.current='';void generate(true);
 },[restored]);
 const gradingId=result?.status==='grading'?result.id:undefined;
 useEffect(()=>{
  if(!gradingId||!exercise?.id)return;
  const request=new AbortController();
  let timer:ReturnType<typeof setTimeout>;
  const poll=async()=>{
   try{
    const next=await api('/submissions/'+gradingId,{signal:request.signal});
    if(request.signal.aborted)return;
    if(next.status!=='grading'){
     showSubmission(next);
     void refresh().catch(error=>h.notify(error.message));
     return;
    }
   }catch{}
   if(!request.signal.aborted)timer=setTimeout(poll,2500);
  };
  void poll();
  return()=>{request.abort();clearTimeout(timer);};
 },[gradingId,exercise?.id]);
 const submit=async()=>{if(!exercise)return;const blank=exercise.questions.some((q:any)=>isBlank(answers[q.id]));if(blank&&!confirm('还有未答题，是否保留为空并交卷？'))return;setBusy(true);try{await saveQueue.current;await post('/exercises/'+exercise.id+'/draft',answers,'PUT');showSubmission(await post('/exercises/'+exercise.id+'/submissions',{answers,request_key:submitKey.current,confirm_blank:blank,defer:true}));await refresh();}catch(e:any){h.notify(e.message);}finally{setBusy(false);}};
 const availableTutor=tutor?.submission===result?.id&&result?.status!=='grading'?tutor:null;
 const visibleTutor=availableTutor&&tutorOpen?availableTutor:null;
 const showSettings=settingsOpen&&!tutorOpen;
 function closeTutor(){
  setTutorOpen(false);requestAnimationFrame(()=>tutorDock.current?.focus({preventScroll:true}));
 }
 return <div className="practice-page">
 <div className="practice-tutor-dock">
  <ReaderAssistantDock student={h.studentId} buttonRef={tutorDock} open={tutorOpen} disabled={false}
   panelId={availableTutor?'question-tutor-popover':'practice-guide-popover'} storageScope="practice" onToggle={()=>setTutorOpen(open=>!open)}>
   {(tutorOpen||tutorMounted)&&(availableTutor?<QuestionTutor key={availableTutor.submission+':'+availableTutor.question} thread={availableTutor}
    open={!!visibleTutor} close={closeTutor} onGuide={()=>setTutor(null)}/>:
    <PracticeGuide open={tutorOpen} close={closeTutor} exerciseId={exercise?.id}
     questions={result&&result.status!=='grading'?exercise.questions.flatMap((q:any,index:number)=>
      result.result?.items?.some((item:any)=>item.question_id===q.id)?[{id:q.id,title:'第 '+(index+1)+' 题 · '+questionType(q.type)}]:[]):[]}
     onQuestion={question=>setTutor({submission:result.id,question})}/>)}
  </ReaderAssistantDock>
 </div>
 {papersOpen&&<CoursePaperBank close={()=>setPapersOpen(false)}/>}<div className={'practice-layout'+(showSettings?'':' settings-hidden')}><div className="practice-settings-dock"><button type="button" className="practice-settings-arrow" aria-label={showSettings?'收起练习设置':'打开练习设置'} title={showSettings?'收起练习设置':'打开练习设置'} aria-expanded={showSettings} aria-controls="practice-settings" onClick={()=>{setTutorOpen(false);setSettingsOpen(!showSettings);}}><svg aria-hidden="true" viewBox="0 0 24 24" width="20" height="20"><path d={showSettings?'m14 6-6 6 6 6':'m10 6 6 6-6 6'} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/></svg></button><aside id="practice-settings" className="practice-config panel" hidden={!showSettings}><h2 className="practice-section-title">练习设置</h2>{lectures.length>0&&<button type="button" className="secondary" onClick={()=>setPapersOpen(true)}>803 历年题库</button>}{catalogError&&<p role="alert" className="error">{catalogError}</p>}<div className="segmented" role="group" aria-label="练习模式">
 <button type="button" disabled={busy} className={mode==='custom'?'active':''} aria-pressed={mode==='custom'} onClick={()=>{setMode('custom');generationKey.current='';}}>自定义练习</button>
 <button type="button" disabled={busy} className={mode!=='custom'?'active':''} aria-pressed={mode!=='custom'} onClick={()=>{setMode('original');generationKey.current='';}}>真题模式</button>
</div>
{mode==='custom'?<>
<button type="button" className="practice-material-trigger practice-list-card" aria-haspopup="dialog"
 aria-expanded={materialsOpen} onClick={()=>setMaterialsOpen(true)}>
 资料范围 <span className="practice-list-count">{selectedRanges.length} / 10</span><ReaderIcon name="chevron"/>
</button>
{materialsOpen&&<Modal title="资料范围" close={()=>setMaterialsOpen(false)}>
 <div className="practice-material-options" role="group" aria-label="练习资料">
 {groups.filter(group=>group.docs.length).map(group=><details key={group.key} className="practice-history-group">
  <summary>{group.label}<ReaderIcon name="chevron"/></summary>
  {(['lecture','book'] as const).map(role=>{
   const docs=group.docs.filter(doc=>doc.processing.course_role===role);
   return <details key={role} className="practice-material-role practice-history-group">
    <summary>{role==='lecture'?'课件':'书籍'}<ReaderIcon name="chevron"/></summary>
    {docs.length===0&&<p className="muted">暂无{role==='lecture'?'课件':'书籍'}</p>}
    {docs.map(doc=>{
     if(role==='lecture')return renderRange({document_id:doc.id,start_page:1,end_page:doc.processing.page_count||1,title:doc.title},false);
     return <details key={doc.id} className="practice-history-group practice-material-book">
      <summary><span>{doc.title}</span><ReaderIcon name="chevron"/></summary>
      {(catalog?.books[doc.id]||[]).map(ch=>renderRange({document_id:doc.id,start_page:ch.start,end_page:ch.end,title:ch.title},isRelated(doc.processing.course_module,ch.title)))}
      {!catalog&&<LoadingProgress label="正在读取教材章节…"/>}
     </details>;
    })}
   </details>;
  })}
 </details>)}
 {!groups.some(group=>group.docs.length)&&<p className="muted">尚无 803 资料</p>}
 </div>
 <div className="practice-material-actions">
  <span role="status">已选 {selectedRanges.length} / 10 项</span>
  <button type="button" className="primary" onClick={()=>setMaterialsOpen(false)}>完成</button>
 </div>
</Modal>}
{selectedRanges.length>0&&<ul className="practice-selected-ranges" aria-label="已选资料">
 {selectedRanges.map(item=><li key={rangeKey(item)}><span>{item.title} · {item.start_page}–{item.end_page} 页</span>
  <button type="button" disabled={busy} aria-label={`移除 ${item.title}`} onClick={()=>{
   generationKey.current='';setSelectedRanges(current=>current.filter(range=>rangeKey(range)!==rangeKey(item)));
  }}><ReaderIcon name="close"/></button>
 </li>)}
</ul>}
<label>题量<input type="number" disabled={!!generation} min={1} max={10} value={count} onChange={e=>{setCount(Number(e.target.value));generationKey.current='';}}/></label><label className="practice-difficulty">出题方向<select value={focus} disabled={busy} onChange={e=>{setFocus(e.target.value);generationKey.current='';}}>
 <option>单科考核</option><option>章节重点</option><option>章节知识点</option>
</select></label><label className="practice-difficulty">练习难度<select value={level} disabled={busy} onChange={e=>{setLevel(e.target.value);generationKey.current='';}}>
 <option>基础</option><option>标准</option><option>困难</option>
</select><small>{level==='基础'?'主观题答到相关且正确的意思即可得分':level==='标准'?'主观题需答出要点和关键限定':'主观题需准确答出术语、同义词或关键限定'}</small></label><fieldset className="practice-types"><legend>题型</legend><div className="practice-type-options">{[['single','单选'],['multiple','多选'],['definition','名词解释'],['short','简答'],['essay','论述／综合']].map(([v,l])=><label className="check-line" key={v}><input type="checkbox" checked={types.includes(v)} disabled={!!generation} onChange={e=>{setTypes(e.target.checked?[...types,v]:types.filter(t=>t!==v));generationKey.current='';}}/>{l}</label>)}</div></fieldset></>:<div className="practice-paper-mode">
 <label>试卷方式<select value={mode} disabled={busy} onChange={e=>{setMode(e.target.value as PracticeMode);generationKey.current='';}}>
  <option value="original">历年真题</option><option value="simulation">仿真卷</option>
 </select></label>
 {mode==='original'?<label>真题年份<select value={paperYear} disabled={busy} onChange={e=>{setPaperYear(Number(e.target.value));generationKey.current='';}}>
  <option value={0}>选择年份</option>
  {catalog?.years.map(y=><option key={y.year} value={y.year}>{y.year} 年 · 已录入 {y.count} 题</option>)}
 </select>{paperYear>0&&<small>已录入的题目可先作答。缺失选项和评阅资料会在后台准备。</small>}</label>:
 <><label>真题风格<select value={styleYear} disabled={busy} onChange={event=>{setStyleYear(Number(event.target.value));generationKey.current='';}}>
  <option value={0}>默认 · 优先采用最新同年审核结果</option>
  {styleYears.map(year=><option key={year} value={year}>{year} 年 · 已审核</option>)}
 </select></label>
 <p className="muted">按课程资料和大纲生成 150 分模拟卷。默认年份缺少审核画像时采用题库样例。{catalog?.outline.url&&<a href={catalog.outline.url} target="_blank" rel="noreferrer"> 查看大纲 ↗</a>}</p></>}
</div>}
<button className="primary" onClick={()=>void generate()} disabled={!restored||busy||(mode==='custom'?(!selectedRanges.length||!types.length):!catalog||(mode==='original'&&!paperYear))}>
 {generation?'正在生成测验…':mode==='original'?'开始真题练习':mode==='simulation'?'生成仿真卷':'生成测验'}
</button>{generation&&<LoadingProgress label={generation} {...generationProgress}/>}{generationError&&<p className="error" role="alert">{generationError}</p>}<p className="footnote">范围与题目固定后保存快照。客观题按完全匹配计分；主观题按评分点评阅。</p><div className="practice-records">
 <div className="practice-record-tabs" role="group" aria-label="练习记录">
  <button type="button" className="secondary" aria-haspopup="dialog" onClick={()=>setRecordPanel('history')}>
   <ReaderIcon name="notes"/>已练习 <span>{history.length}</span>
  </button>
  <button type="button" className="secondary" aria-haspopup="dialog" onClick={()=>setRecordPanel('review')}>
   <ReaderIcon name="outline"/>错题集 <span>{review.reduce((total,row)=>total+row.items.length,0)}</span>
  </button>
 </div>
 {recordPanel==='history'&&<Modal title="已练习" close={()=>setRecordPanel(null)}>
  <div className="practice-record-dialog">
   {historyLoading?<LoadingProgress label="正在读取历史试卷…"/>:!history.length&&<p className="muted">暂无练习记录</p>}
   {[['papers','真题练习'],...Object.entries(subjects),['other','其他资料']].map(([key,label])=>{
    const entries=history.filter(entry=>{
     const paper=['original','simulation'].includes(entry.scope.mode);
     if(key==='papers')return paper;
     return !paper&&(entry.scope.module||materials.find(doc=>doc.id===entry.scope.document_id)?.processing.course_module||'other')===key;
    }).sort((a,b)=>pinOrder('history',a.id)-pinOrder('history',b.id));
    return entries.length?<details key={key} className="practice-list-card practice-history-group" open>
     <summary><ReaderIcon name="library"/><span>{label}</span><span className="practice-list-count">{entries.length}</span><ReaderIcon name="chevron"/></summary>
     <ul>{entries.map(entry=>{
      const title=entry.scope.mode==='original'?`${entry.scope.paper_year} 年真题练习`:entry.scope.mode==='simulation'?`${entry.scope.paper_year} 年风格 · 仿真卷`:
       entry.scope.sections?.[0]?.title||materials.find(doc=>doc.id===entry.scope.document_id)?.title||'历史试卷';
      return <li className="practice-record-row" key={entry.id}>
       <button type="button" className="practice-record-open" disabled={!!generation||busy} onClick={()=>{setRecordPanel(null);void load(entry.id);}}>
        <strong title={title}>{title}</strong><small>{new Date(entry.created*1000).toLocaleDateString('zh-CN',{timeZone:'Asia/Shanghai'})} · {entry.question_count} 题</small>
       </button>{renderPin('history',entry.id,title)}
      </li>;
     })}</ul>
    </details>:null;
   })}
  </div>
 </Modal>}
 {recordPanel==='review'&&<Modal title="错题集" close={()=>setRecordPanel(null)}>
  <div className="practice-record-dialog">
   {historyLoading?<LoadingProgress label="正在读取错题…"/>:!review.length&&<p className="muted">暂无错题或收藏</p>}
   {[...Object.entries(subjects),['general','综合']].map(([key,label])=>{
    const entries=review.flatMap(row=>row.items.filter((item:any)=>(item.module||'general')===key).map((item:any)=>({
     row,item,id:row.submission_id+':'+item.question_id
    }))).sort((a,b)=>pinOrder('review',a.id)-pinOrder('review',b.id));
    return entries.length?<details key={key} className="practice-list-card practice-history-group" open>
     <summary><ReaderIcon name="library"/><span>{label}</span><span className="practice-list-count">{entries.length}</span><ReaderIcon name="chevron"/></summary>
     <ul>{entries.map(({row,item,id})=><li className="practice-record-row" key={id}>
      <button type="button" className="practice-record-open practice-review-open" disabled={!!generation||busy} onClick={()=>{
       setRecordPanel(null);
       setReviewTarget({qid:item.question_id,sid:row.submission_id});
       void load(row.exercise_id,row.submission_id);
      }}><span className="badge">{questionType(item.type||'short')}</span><strong title={item.prompt}>{item.prompt}</strong></button>
      {renderPin('review',id,item.prompt)}
     </li>)}</ul>
    </details>:null;
   })}
  </div>
 </Modal>}
</div></aside></div>
 <section ref={exerciseArea} className={'exercise-area'+(exercise?' practice-sheet panel':'')} aria-label="测验作答区">{!showSettings&&generation&&<LoadingProgress label={generation} {...generationProgress}/>} {!showSettings&&generationError&&<p role="alert" className="error">{generationError}</p>}{!restored||opening?<div className="panel"><LoadingProgress label="正在恢复试卷…"/></div>:openError?<div className="panel" role="alert">{openError}</div>:!exercise?<div className="empty-page panel"><h2 className="practice-section-title">AI测验</h2><p>先选择资料和页范围，生成前核对文字是否就绪。<br/>作答前不返回标准答案，提交后再查看解析。</p><Link className="text-link" href="/reading">先回到资料阅读 →</Link></div>:<><header className="exercise-heading"><h2 className="practice-section-title">{exercise.scope.mode==='original'?`${exercise.scope.paper_year} 年真题练习`:exercise.scope.mode==='simulation'?'803 仿真卷':'AI测验'}</h2>{result&&submissions.length>1&&<select aria-label="查看提交记录" value={result.id} disabled={busy} onChange={e=>setResult(submissions.find(row=>row.id===e.target.value))}>
   {submissions.map((row,index)=><option key={row.id} value={row.id}>第 {submissions.length-index} 次提交</option>)}
  </select>}{result?.result?.total!=null&&<strong className="practice-total-score" aria-label="试卷总分">
   {result.result.total}<small> / {result.result.max_score} 分</small>
  </strong>}</header>
 {referencePending>0&&<LoadingProgress label={`正在准备评阅资料 · ${exercise.questions.length-referencePending} / ${exercise.questions.length} 题`}
  value={exercise.questions.length-referencePending} max={exercise.questions.length}/>}
 {exercise.questions.map((q:any,index:number)=>{const graded=result?.result?.items?.find((r:any)=>r.question_id===q.id);const favorite=reviewItems.some((item:any)=>item.question_id===q.id&&item.favorite);
 const thread=graded&&result.status!=='grading'?{submission:result.id,question:q.id}:undefined;
 return <article className="question-card" key={q.id} id={'practice-question-'+q.id}>
 <header><span className="question-index">{String(index+1).padStart(2,'0')}</span><span className="badge">{questionType(q.type)}</span>
  {q.origin&&<span className="badge">{q.origin}</span>}
  {q.paper_source&&<Link className="practice-paper-source" href={paperReadingHref(q.paper_source,exercise.scope.paper_year)}
   target="_blank" rel="noopener noreferrer"><ReaderIcon name="notes"/>原件</Link>}
  <span className="muted practice-question-points">{q.points} 分</span>
  {graded&&<div className="practice-question-grading"><QuestionScore graded={graded}/>
   <button type="button" className="practice-question-star pin-star-button" aria-pressed={favorite} disabled={!!savingFavorite||result.status==='grading'}
    aria-label={`${favorite?'取消收藏':'收藏'}第 ${index+1} 题`} onClick={()=>toggleFavorite(q.id,favorite)}><PinStar active={favorite}/></button>
  </div>}
 </header><div className="practice-question-prompt">
  <RichText text={q.prompt}/>
  {result&&result.status!=='grading'&&<button type="button" className="secondary" aria-label={`修改第 ${index+1} 题答案`} disabled={busy}
   onClick={event=>revise(event.currentTarget)}>修改答案</button>}
 </div>{q.awaiting_options?<p className="muted" role="status">正在补全选项，可以先做其他题。</p>:isWritten(q.type)?<PracticeWrittenAnswer key={exercise.id+q.id+(result?.id||'draft')} eid={exercise.id} qid={q.id} index={index+1} value={answers[q.id]||''} graded={graded} thread={thread} onRecognizing={trackRecognition} locked={busy||result?.status==='grading'} onChange={value=>change(q.id,value)}/>:<div className="answer-options">{q.options.map((option:string,i:number)=>{const selected=result?graded?.student_answer||[]:answers[q.id]||[];return <label key={i} className={selected.includes(i)?'chosen':''}><input type={q.type==='single'?'radio':'checkbox'} name={q.id} disabled={!!result||busy} checked={selected.includes(i)} onChange={e=>change(q.id,q.type==='single'?[i]:e.target.checked?[...selected,i]:selected.filter((n:number)=>n!==i))}/><span>{String.fromCharCode(65+i)}</span><span className="answer-option-text">{option}</span></label>;})}</div>}
 {graded&&<div className="grading">{!graded.needs_review&&graded.score!=null&&<strong>{graded.score} / {q.points} 分</strong>}{graded.feedback&&<p>{cleanReviewText(graded.feedback)}</p>}{graded.points?.filter((p:any)=>!Array.isArray(p.quotes)).map((p:any,i:number)=><p key={i}>{p.covered?'✓':'○'} {cleanReviewText(p.point)}：{cleanReviewText(p.reason)}</p>)}<ReferenceAnswer id={'practice-reference-'+q.id} answer={graded.reference_answer} explanation={graded.explanation} sources={graded.citations}
   thread={thread} askButton={thread&&<button type="button" className="home-action practice-ask-tutor" aria-haspopup="dialog"
   aria-expanded={visibleTutor?.question===q.id} aria-controls={visibleTutor?.question===q.id?'question-tutor-popover':undefined}
   onClick={()=>{setTutor(thread);setTutorOpen(true);}}><ReaderIcon name="robot"/>问慧研</button>}/>
 </div>}</article>;})}
 {result?.status==='grading'?<LoadingProgress label="DeepSeek 正在评阅答案…"/>:!result?<div className="submission-bar"><span>{referencePending>0?'评阅资料准备完成后即可提交，作答会自动保存。':saveState||'提交前可以修改；跳转不会自动交卷。'}</span><button className="primary" disabled={busy||recognizing.length>0||referencePending>0} onClick={submit}>{busy&&!generation?'正在评阅…':'提交本次作答'}</button>{busy&&!generation&&<LoadingProgress label="正在评阅答案…"/>}</div>:((result.status==='needs_review'||exercise.scope.sections?.length>0)&&
  <section className="panel result-panel">
   {result.status==='needs_review'&&<>
    <h2>部分题评分未完成</h2>
    <button className="secondary" disabled={busy} onClick={async()=>{
     setBusy(true);
     try{showSubmission(await post('/submissions/'+result.id+'/retry',{defer:true}));}
     catch(e:any){h.notify(e.message);}
     finally{setBusy(false);}
    }}>对同一提交重试评分</button>
    {busy&&!generation&&<LoadingProgress label="正在处理评阅…"/>}
   </>}
   {exercise.scope.sections?.map((s:any)=><p key={s.document_id}>
    <Link className="text-link" href={practiceReviewHref(s.document_id,s.start_page,true)} target="_blank" rel="noopener noreferrer">
     回看此前笔记 · {s.title} ↗
    </Link>
   </p>)}
  </section>)}
 </>}
 </section></div></div>;
}
