'use client';

import {Suspense,useCallback,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import {useRouter,useSearchParams} from 'next/navigation';
import dynamic from 'next/dynamic';
import ReaderCanvas,{ReaderSelection} from '../../components/ReaderCanvas';
import ReaderIcon from '../../components/ReaderIcons';
import {LoadingRing} from '../../components/LoadingProgress';
import ReaderRecent,{rememberReading} from '../../components/ReaderRecent';
import ReaderNotePane from '../../components/ReaderNotePane';
import QuestionTutor from '../../components/QuestionTutor';
import {AssistantHeader} from '../../components/AssistantChrome';
import ReaderAssistantDock from '../../components/ReaderAssistantDock';
import {InkTool,useReaderInk} from '../../components/useReaderInk';
import {MarkTool,SelectedMark} from '../../components/ReaderAnnotationLayer';
import {defaultTextMarkStyle,TextMarkStyle,useReaderAnnotations} from '../../components/useReaderAnnotations';
import {api,Doc,Modal,post,useActivity,useHub} from '../../components/Hub';
import {publicPath} from '../../components/paths';
import {Box,NoteReview,ReaderContext,ReaderKind,ReaderNote,ReaderSource,ReaderStructure,WordBlock,sourceHref} from '../../components/readerTypes';

const ChatPanel = dynamic(() => import('../../components/ChatPanel'), {loading: () => <p role="status">正在打开小助手…</p>});
const ReaderLibrary = dynamic(() => import('../../components/ReaderLibrary'), {loading: () => <p role="status">正在打开资料库…</p>});

const readingStructures=new Map<string,ReaderStructure>();
type ReadingMode='learning'|'review';
type ReadingCheckpoint={href:string;updated:number};
type ReadingCheckpoints=Partial<Record<ReadingMode,ReadingCheckpoint>>;
const checkpointKey=(student:string|null)=>'huiyan-reading-checkpoints:'+student;

function readCheckpoints(student:string|null):ReadingCheckpoints{
  if(!student)return {};
  try{
    const saved=JSON.parse(localStorage.getItem(checkpointKey(student))||'{}');
    const valid=(value:ReadingCheckpoint|undefined)=>value?.href?.startsWith('/reading?document=')&&Number.isFinite(value.updated);
    return {
      learning:valid(saved?.learning)?saved.learning:undefined,
      review:valid(saved?.review)?saved.review:undefined,
    };
  }catch{return {};}
}

type NoteAddition={offset:number;prefix:string;inserted:string};

function findNoteAddition(text:string,addition:NoteAddition){
  const {offset,prefix,inserted}=addition;
  const first=text.indexOf(inserted);
  if(first<0)return -1;
  if(first===text.lastIndexOf(inserted))return first;
  return text.startsWith(inserted,offset)&&text.slice(Math.max(0,offset-prefix.length),offset)===prefix?offset:-1;
}

function ReadingResourceLoading(){
  return <div className="reader-resource-loading">
    <div className="huiyan-loading-progress" role="status">
      <span>正在加载资源中</span>
      <LoadingRing label="正在加载资源中"/>
    </div>
  </div>;
}

export default function Page(){
  return <Suspense fallback={<ReadingResourceLoading/>}><ReadingPage/></Suspense>;
}

function ReadingPage(){
  const h=useHub(),params=useSearchParams(),router=useRouter();
  const selected=params.get('document'),paper=params.get('paper');
  const paperYear=Number(params.get('year'))||0;
  const mode:ReadingMode=params.get('review')==='1'?'review':'learning';
  const [restored,setRestored]=useState(false);
  useEffect(()=>{
    if(selected||paper){setRestored(false);return;}
    const {learning,review}=readCheckpoints(h.studentId);
    const latest=learning&&review?(learning.updated>=review.updated?learning:review):learning||review;
    if(latest)router.replace(latest.href,{scroll:false});else setRestored(true);
  },[selected,paper,h.studentId,router]);
  const visible=h.documents.find(d=>d.id===(selected||(h.documents.find(d=>d.processing.course_role==='lecture')||h.documents[0])?.id));
  const [historical,setHistorical]=useState<Doc|null>(null),[missing,setMissing]=useState(false);
  useEffect(()=>{
    if(visible||!selected)return;
    let live=true;setMissing(false);
    api('/documents/'+encodeURIComponent(selected)).then(doc=>{if(live)setHistorical(doc);})
      .catch(()=>{if(live)setMissing(true);});
    return()=>{live=false;};
  },[selected,visible]);
  const doc=visible||(historical?.id===selected?historical:null);
  const reloadDocuments=h.reloadDocuments;
  const [paperError,setPaperError]=useState(''),[paperAttempt,setPaperAttempt]=useState(0);
  useEffect(()=>{
    if(!paper||!h.ready)return;
    const controller=new AbortController();
    setPaperError('');
    api('/course803/papers/source/'+encodeURIComponent(paper)+'/workspace',{
      method:'POST',body:JSON.stringify({year:paperYear||null}),signal:controller.signal,
    }).then(({document,page,block})=>{
      if(controller.signal.aborted)return;
      void reloadDocuments().catch(()=>{});
      router.replace(sourceHref({document_id:document.id,page:page||document.last_page||1,block})+(mode==='review'?'&review=1':''),{scroll:false});
    }).catch(error=>{if(!controller.signal.aborted)setPaperError(error.message);});
    return()=>controller.abort();
  },[paper,paperYear,paperAttempt,h.ready,reloadDocuments,router,mode]);
  if(paper)return paperError?<div className="empty-page">
    <p role="alert">{paperError}</p><button className="secondary" onClick={()=>setPaperAttempt(attempt=>attempt+1)}>重新打开</button>
  </div>:<ReadingResourceLoading/>;
  if((!selected&&!restored)||(selected&&!doc&&!missing))return <ReadingResourceLoading/>;
  if(!doc)return <div className="empty-page"><img src={publicPath('/favicon.svg')} alt=""/><h1>{selected?'找不到这份资料':'从一份复习资料开始'}</h1>
    <p>{selected?'可以从资料库重新选择文件。':'通过顶部「导入资料」加入 PDF、PPTX 或 DOCX。'}</p>
    {selected&&<Link className="secondary" href={h.documents[0]?sourceHref({document_id:h.documents[0].id}):'/reading'}>返回资料库</Link>}</div>;
  return <Reader key={doc.id+':'+mode} doc={doc} readingMode={mode}/>;
}

function Reader({doc,readingMode}:{doc:Doc;readingMode:ReadingMode}){
  const h=useHub(),params=useSearchParams(),router=useRouter();
  const [checkpoints,setCheckpoints]=useState(()=>readCheckpoints(h.studentId));
  useEffect(()=>{
    const sync=(event:StorageEvent)=>{if(event.key===checkpointKey(h.studentId))setCheckpoints(readCheckpoints(h.studentId));};
    window.addEventListener('storage',sync);
    return()=>window.removeEventListener('storage',sync);
  },[h.studentId]);
  const did=doc.id,count=doc.processing.page_count||1;
  const fileKind:ReaderKind=doc.processing.course_role==='lecture'||/\.pptx$/i.test(doc.original_name)?'slides':/\.docx$/i.test(doc.original_name)?'article':'pdf';
  const [page,setPage]=useState(()=>Math.max(1,Math.min(count,Number(params.get('page'))||doc.last_page||1)));
  const [pageField,setPageField]=useState(String(page)),[block,setBlock]=useState<string>();
  const structureKey=h.studentId+':'+did+':'+(doc.preview_revision||doc.version);
  const [structure,setStructure]=useState<ReaderStructure|undefined>(()=>readingStructures.get(structureKey)),[loadError,setLoadError]=useState('');
  const [original,setOriginal]=useState(()=>fileKind==='article'&&(params.has('page')||doc.processing.source==='exam_paper')&&!params.has('block')),[focus,setFocus]=useState(false),[panel,setPanel]=useState<'library'|'recent'|null>(null);
  const [showMarks,setShowMarks]=useState(()=>params.get('marks')==='1'||params.get('journal')==='1');
  const [helper,setHelper]=useState(()=>!!params.get('conversation')),[cid,setCid]=useState<string|null>(null);
  const tutorSubmission=params.get('ts'),tutorQuestion=params.get('tq');
  const [tutorOpen,setTutorOpen]=useState(()=>!!(tutorSubmission&&tutorQuestion));
  const [armedTool,setArmedTool]=useState<'highlight'|null>(null);
  const [inkTool,setInkTool]=useState<InkTool|null>(null),[fingerInk,setFingerInk]=useState(false);
  const [penColor,setPenColor]=useState('#192944'),[markerColor,setMarkerColor]=useState('#ffca35');
  const [penWidth,setPenWidth]=useState(.0035),[markerWidth,setMarkerWidth]=useState(.014);
  const [inkSelection,setInkSelection]=useState<string[]>([]);
  const [zoom,setZoom]=useState(100),[font,setFont]=useState(18),[leading,setLeading]=useState(1.8),[column,setColumn]=useState(74);
  const [selection,setSelection]=useState<ReaderSelection|null>(null);
  const [markTool,setMarkTool]=useState<MarkTool|null>(null),[selectedMark,setSelectedMark]=useState<SelectedMark|null>(null);
  const [textStyle,setTextStyle]=useState<TextMarkStyle>(defaultTextMarkStyle);
  const [frameColor,setFrameColor]=useState('#e94343'),[frameWidth,setFrameWidth]=useState<2|4|6|8>(4);
  const [notes,setNotes]=useState<ReaderNote[]>([]);
  const [noteReview,setNoteReview]=useState<(NoteReview&{page:number;block?:string})|null>(null);
  const [promptVersion,setPromptVersion]=useState(0);
  const [noteAdditions,setNoteAdditions]=useState<Record<string,NoteAddition[]>>({});
  const [scope,setScope]=useState('page'),[prompt,setPrompt]=useState('');
  const [color,setColor]=useState('yellow'),[handoff,setHandoff]=useState<{question:string}|null>(null);
  const [savingMark,setSavingMark]=useState(false);
  const main=useRef<HTMLElement>(null);
  const memoInput=useRef<HTMLTextAreaElement>(null);
  const robotButton=useRef<HTMLButtonElement>(null),closeRobotButton=useRef<HTMLButtonElement>(null);
  const markInFlight=useRef(false);
  const canvas=useRef<HTMLDivElement>(null), pending=useRef<ReturnType<typeof setTimeout>>(), scrollTick=useRef(0);
  const latestPosition=useRef<{page:number;block:string|null;scroll_ratio:number}>();
  const lastRatio=useRef(0);
  const initial=useRef(false),lastQuery=useRef(''),ignoreScroll=useRef(false),touch=useRef<{start:[number,number];last:[number,number];two:boolean}|null>(null);
  const kind=original?'pdf':fileKind;
  const inkAvailable=kind!=='article'&&doc.preview_ready;
  const ink=useReaderInk(h.studentId,did,doc.version,page,inkAvailable);
  const inkMode=inkAvailable?inkTool:null;
  useEffect(()=>{setInkSelection([]);setSelectedMark(null);},[page,kind]);
  const blocks=structure?.blocks||[];
  const currentBlock=blocks.find(p=>p.id===block);
  const memoBlock=blocks.slice(0,Math.max(0,blocks.findIndex(part=>part.id===block))+1)
    .reverse().find(part=>part.kind==='heading')||blocks[0];
  const annotationScope=kind==='article'?'article':'p'+page;
  const memoId=kind==='article'?'memo-'+memoBlock?.id:'memo';
  const annotations=useReaderAnnotations(h.studentId,did,doc.version,annotationScope,
    kind==='article'?!!blocks.length:doc.preview_ready,count,kind==='pdf');
  const memo=annotations.get(annotationScope)[memoId];
  const chosenMark=selectedMark?annotations.get(selectedMark.scope)[selectedMark.id]:null;
  const frame=chosenMark?.type==='frame'?chosenMark:null;
  const textMark=chosenMark?.type==='text'?chosenMark:null;
  const visibleTextStyle=textMark?{...defaultTextMarkStyle,...textMark}:textStyle;
  const memoText=memo?.type==='memo'?memo.text:'';
  const additionKey=['huiyan-note-additions',h.studentId,did,doc.version,annotationScope,memoId].join(':');
  const additions=noteAdditions[additionKey]||[];
  useEffect(()=>{
    let saved:NoteAddition[]=[];
    try{saved=JSON.parse(localStorage.getItem(additionKey)||'[]');}catch{}
    if(Array.isArray(saved))setNoteAdditions(current=>({...current,[additionKey]:saved}));
  },[additionKey]);
  useEffect(()=>{
    const query=new URLSearchParams({document:did,page:String(page)});
    if(block)query.set('block',block);
    if(readingMode==='review')query.set('review','1');
    rememberReading(h.studentId,{id:did,title:doc.title,href:'/reading?'+query});
  },[h.studentId,did,doc.title,page,block,readingMode]);
  useActivity('reading',did,page,!!(cid&&h.generating[cid]));

  const reloadNotes=useCallback(async()=>{setNotes(await api('/notes?document_id='+did));},[did]);
  useEffect(()=>{reloadNotes().catch(e=>h.notify(e.message));},[reloadNotes]);
  useEffect(()=>{
    let live=true;
    const cached=readingStructures.get(structureKey);if(cached)setStructure(cached);
    api('/documents/'+did+'/reading').then(data=>{if(live){readingStructures.set(structureKey,data);if(readingStructures.size>8)readingStructures.delete(readingStructures.keys().next().value!);setStructure(data);setLoadError('');}})
      .catch(error=>{if(live)setLoadError(error.message);});
    return()=>{live=false;};
  },[did,doc.preview_ready,doc.status,structureKey]);
  useEffect(()=>{if(helper)closeRobotButton.current?.focus();},[helper]);
  useEffect(()=>{
    if(!helper||cid)return;
    let live=true;
    api('/conversations?kind=reading&document_id='+did).then(async rooms=>{
      if(!live)return;
      const requested=params.get('conversation');
      const room=(requested?rooms.find((room:any)=>room.id===requested):rooms[0])||await post('/conversations',{kind:'reading',document_id:did,mode:'materials'});
      if(live)setCid(room.id);
    }).catch(error=>h.notify(error.message));
    return()=>{live=false;};
  },[helper,cid,did]);
  useEffect(()=>{
    const raw=localStorage.getItem('huiyan-handoff-'+did);
    if(raw)try{setHandoff(JSON.parse(raw));}catch{localStorage.removeItem('huiyan-handoff-'+did);}
  },[did]);
  useEffect(()=>{
    if(focus)document.documentElement.classList.add('huiyan-reading-focus');
    return()=>document.documentElement.classList.remove('huiyan-reading-focus');
  },[focus]);
  useEffect(()=>{
    const flush=()=>{
      if(!latestPosition.current)return;
      fetch(publicPath('/api/documents/'+did+'/progress'),{method:'PUT',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(latestPosition.current),keepalive:true}).catch(()=>{});
    };
    window.addEventListener('pagehide',flush);
    return()=>{clearTimeout(pending.current);cancelAnimationFrame(scrollTick.current);window.removeEventListener('pagehide',flush);flush();};
  },[did]);

  function savePosition(nextPage:number,nextBlock?:string,ratio=0){
    if(!doc.preview_ready&&kind!=='article')return;
    lastRatio.current=ratio;
    const value={page:nextPage,block:nextBlock||null,scroll_ratio:ratio};
    latestPosition.current=value;
    const query=new URLSearchParams(window.location.search);
    const previousPage=query.get('page');
    query.set('document',did);
    query.set('page',String(nextPage));
    if(nextBlock)query.set('block',nextBlock);else query.delete('block');
    if(previousPage!==String(nextPage))query.delete('region');
    query.delete('resume_ratio');
    query.delete('marks');query.delete('journal');
    if(h.studentId){
      const position=new URLSearchParams({document:did,page:String(nextPage)});
      if(nextBlock)position.set('block',nextBlock);
      if(readingMode==='review')position.set('review','1');
      if(kind!=='slides')position.set('resume_ratio',String(ratio));
      const href='/reading?'+position;
      const saved=readCheckpoints(h.studentId);
      const previous=saved[readingMode];
      const other=saved[readingMode==='learning'?'review':'learning'];
      if(previous?.href!==href||(other&&other.updated>previous.updated)){
        const next={...saved,[readingMode]:{href,updated:Date.now()}};
        try{localStorage.setItem(checkpointKey(h.studentId),JSON.stringify(next));}catch{}
        setCheckpoints(next);
      }
    }
    const search=query.toString();
    if(search!==window.location.search.slice(1)){
      lastQuery.current=search;
      window.history.replaceState(window.history.state,'',window.location.pathname+'?'+search);
    }
    clearTimeout(pending.current);
    pending.current=setTimeout(()=>{
      post('/documents/'+did+'/progress',value,'PUT').then(()=>{
        if(latestPosition.current===value)latestPosition.current=undefined;
      }).catch(()=>{});
    },300);
  }

  function locate(nextPage:number,nextBlock?:string,ratio=0,mode=kind){
    const value=Math.max(1,Math.min(count,nextPage||1));
    const part=nextBlock?blocks.find(item=>item.id===nextBlock):undefined;
    const targetPage=part?.page||value;
    setPage(targetPage);setPageField(String(targetPage));setBlock(nextBlock);
    if(mode==='slides'){savePosition(targetPage);return;}
    ignoreScroll.current=true;
    requestAnimationFrame(()=>{
      const container=canvas.current;
      if(!container){ignoreScroll.current=false;return;}
      const target=nextBlock?container.querySelector<HTMLElement>('[data-reader-block="'+nextBlock+'"]'):
        container.querySelector<HTMLElement>('[data-reader-page="'+targetPage+'"]');
      if(target){
        const top=target.getBoundingClientRect().top-container.getBoundingClientRect().top+container.scrollTop;
        container.scrollTo({top:top+ratio*target.clientHeight});
      }
      requestAnimationFrame(()=>{ignoreScroll.current=false;});
    });
    savePosition(targetPage,nextBlock,ratio);
  }

  function turn(value:number){
    setSelection(null);setSelectedMark(null);setScope('page');
    locate(value);
  }

  useEffect(()=>{
    if(!structure&&(!loadError||fileKind==='article')&&!original)return;
    if(!doc.preview_ready&&kind!=='article')return;
    const key=params.toString();
    if(key!==new URLSearchParams(window.location.search).toString())return;
    if(initial.current&&lastQuery.current===key)return;
    lastQuery.current=key;
    if(params.get('marks')==='1'||params.get('journal')==='1')setShowMarks(true);
    const requestedPage=Number(params.get('page'));
    const requestedBlock=params.get('block');
    const validBlock=requestedBlock&&blocks.some(item=>item.id===requestedBlock)?requestedBlock:undefined;
    const fallback=blocks.find(item=>item.page===(requestedPage||page))?.id||blocks[0]?.id;
    const restorable=!requestedPage||requestedPage===doc.last_page;
    const nextBlock=kind==='article'?(validBlock||(restorable&&!params.has('resume_ratio')?structure?.location?.block:undefined)||fallback):undefined;
    const bounds=params.get('region')?.split(',').map(Number);
    if(bounds?.length===4&&bounds.every(Number.isFinite))setSelection({page:requestedPage||page,rect:bounds as Box});
    const savedRatio=params.get('resume_ratio');
    const ratio=savedRatio!==null?Math.max(0,Math.min(1,Number(savedRatio)||0)):
      restorable&&!requestedBlock&&!bounds&&!params.has('review')?structure?.location?.ratio||0:0;
    locate(requestedPage||page,nextBlock,ratio);
    initial.current=true;
  },[structure,params,doc.preview_ready,loadError,original]);

  function trackScroll(){
    setSelection(previous=>previous?.point?{...previous,point:undefined}:previous);
    if(kind==='slides'||ignoreScroll.current||!initial.current||scrollTick.current)return;
    scrollTick.current=requestAnimationFrame(()=>{
      scrollTick.current=0;
      const container=canvas.current;
      if(!container)return;
      const children=container.firstElementChild?.children;
      if(!children?.length)return;
      const line=container.getBoundingClientRect().top+32;
      let low=0,high=children.length-1;
      while(low<high){
        const middle=Math.ceil((low+high)/2);
        if(children[middle].getBoundingClientRect().top<=line)low=middle;else high=middle-1;
      }
      const target=children[low] as HTMLElement;
      const rect=target.getBoundingClientRect();
      const ratio=Math.max(0,Math.min(1,(line-rect.top-32)/Math.max(rect.height,1)));
      const anchor=target.dataset.readerBlock;
      const newPage=Number(target.dataset.readerPage)||blocks.find(item=>item.id===anchor)?.page||page;
      setBlock(anchor);setPage(newPage);setPageField(String(newPage));
      savePosition(newPage,anchor,ratio);
    });
  }

  function sourceFrom(value:ReaderSelection):ReaderSource{
    return {...current,page:value.page,block:value.block,rect:value.rect,boxes:value.boxes,quote:value.quote,color};
  }

  async function saveHighlight(value:ReaderSelection){
    if(markInFlight.current)return;
    markInFlight.current=true;
    setSavingMark(true);
    try{
      await post('/notes',{title:value.quote?.slice(0,40)||doc.title+' · 区域标注',type:'highlight',sources:[sourceFrom(value)]});
      await reloadNotes();
      setSelection(previous=>previous===value?null:previous);
      if(['selection','region'].includes(scope))setScope(defaultScope);
      h.notify('高亮已保存');
    }catch(error){h.notify((error as Error).message);}
    finally{markInFlight.current=false;setSavingMark(false);}
  }

  function togglePreviousMarks(){
    if(showMarks){
      if(textMark)finishTextBox();
      setInkTool(null);setInkSelection([]);setArmedTool(null);setMarkTool(null);setSelectedMark(null);
    }
    setShowMarks(!showMarks);
  }

  function selectInkTool(tool:InkTool){
    setShowMarks(true);
    setInkTool(inkMode===tool?null:tool);
    setMarkTool(null);setSelectedMark(null);setArmedTool(null);setSelection(null);setInkSelection([]);
    if(['selection','region'].includes(scope))setScope(defaultScope);
    window.getSelection()?.removeAllRanges();
  }

  function selectHighlight(){
    setShowMarks(true);
    setInkTool(null);setInkSelection([]);setMarkTool(null);setSelectedMark(null);
    if(armedTool){setArmedTool(null);return;}
    setArmedTool('highlight');
    if(selection?.quote||selection?.rect)void saveHighlight(selection);
  }

  function selectMarkTool(tool:MarkTool){
    setShowMarks(true);
    setMarkTool(markTool===tool?null:tool);setSelectedMark(null);
    setInkTool(null);setInkSelection([]);setArmedTool(null);setSelection(null);
    if(['selection','region'].includes(scope))setScope(defaultScope);
    window.getSelection()?.removeAllRanges();
  }

  function updateTextStyle(patch:Partial<TextMarkStyle>){
    if(selectedMark&&textMark){
      annotations.set(selectedMark.scope,selectedMark.id,{...textMark,...patch});
    }else{
      setTextStyle(current=>({...current,...patch}));
    }
  }

  function finishTextBox(){
    if(!selectedMark||!textMark)return;
    annotations.set(selectedMark.scope,selectedMark.id,{...textMark,finished:true});
    setSelectedMark(null);setMarkTool(null);
  }

  function focusMemo(){
    setPanel(null);
    memoInput.current?.focus();
  }

  function storeNoteAdditions(history:NoteAddition[]){
    setNoteAdditions(current=>({...current,[additionKey]:history}));
    try{localStorage.setItem(additionKey,JSON.stringify(history));}catch{}
  }

  function currentNoteText(){
    const latest=annotations.getLatest(annotationScope)[memoId];
    return latest?.type==='memo'?latest.text:'';
  }

  function saveToMemo(text:string,isSupplement:boolean){
    const content=text.trim();
    if(!content)return;
    const previous=currentNoteText();
    const inserted=(previous?'\n\n':'')+content;
    const combined=previous+inserted;
    if(combined.length>6000){h.notify('本页笔记最多 6000 字，可选中需要的段落后再保存');return;}
    if(!annotations.set(annotationScope,memoId,{type:'memo',text:combined}))return;
    if(isSupplement){
      storeNoteAdditions([...additions,{offset:previous.length,prefix:previous.slice(-32),inserted}].slice(-10));
    }
    h.notify(isSupplement?'已加入补全建议，可在笔记区撤回':'已存到当前笔记');
  }

  function undoSupplement(){
    const addition=additions.at(-1);
    if(!addition)return;
    const current=currentNoteText();
    const start=findNoteAddition(current,addition);
    if(start<0){
      h.notify('这段补全已被修改或删除，当前笔记已保留');
      storeNoteAdditions(additions.slice(0,-1));
      return;
    }
    const text=current.slice(0,start)+current.slice(start+addition.inserted.length);
    if(!annotations.set(annotationScope,memoId,{type:'memo',text}))return;
    storeNoteAdditions(additions.slice(0,-1));
    h.notify('已撤回补全');
  }

  async function newReadingConversation(){
    try{
      const room=await post('/conversations',{kind:'reading',document_id:did,mode:'materials'});
      setCid(room.id);setPrompt('');setNoteReview(null);
    }catch(error){h.notify((error as Error).message);}
  }

  function closeHelper(){
    setHelper(false);
    requestAnimationFrame(()=>robotButton.current?.focus());
  }

  function capture(value:ReaderSelection){
    setSelection(value);
    if(armedTool==='highlight')void saveHighlight(value);
  }
  function ask(nextScope:string,question='',anchor?:ReaderSelection){
    setTutorOpen(false);
    setNoteReview(null);
    if(anchor)setSelection(anchor);
    else if(nextScope!=='selection'&&nextScope!=='region')setSelection(null);
    setScope(nextScope);setPrompt(question);setPromptVersion(v=>v+1);setHelper(true);
  }
  function reviewCurrentNote(action:NoteReview['action']){
    if(!memoText.trim()){focusMemo();h.notify('先写下笔记，再请慧研检查或补全');return;}
    ask(kind==='article'?'section':'page',action==='check'?'请对照资料检查这份笔记。':'请对照资料列出建议补写的要点，给出可以直接加入笔记的文字和依据。');
    setNoteReview({action,text:memoText,page,block:kind==='article'?memoBlock?.id:undefined});
  }

  useEffect(()=>{
    if(!textMark||!selectedMark)return;
    const finishOutside=(event:PointerEvent)=>{
      const target=event.target;
      if(!(target instanceof Element)||target.closest('.reader-ink-options,.reader-annotation-layer')||
        target.closest('[data-mark-id="'+selectedMark.id+'"]'))return;
      finishTextBox();
    };
    document.addEventListener('pointerdown',finishOutside,true);
    return()=>document.removeEventListener('pointerdown',finishOutside,true);
  },[textMark,selectedMark]);

  function askParagraph(item:WordBlock){
    ask('paragraph','请解释这段文字的含义。',{page:item.page,block:item.id});
  }
  function toggleFocus(){
    setFocus(!focus);setPanel(null);setHelper(false);setMarkTool(null);setSelectedMark(null);setArmedTool(null);
    locate(page,block,lastRatio.current);
  }
  useEffect(()=>{
    const key=(event:KeyboardEvent)=>{
      if(document.querySelector('dialog[open]'))return;
      const typing=(event.target as HTMLElement)?.closest('input,textarea,select,[contenteditable]');
      const letter=event.key.toLowerCase();
      if(showMarks&&inkAvailable&&!typing&&!event.defaultPrevented&&!event.altKey&&(event.ctrlKey||event.metaKey)&&
          (letter==='y'||(letter==='z'&&event.shiftKey))&&ink.canRedo&&!ink.busy){
        event.preventDefault();ink.redo();return;
      }
      if(event.key==='Escape'){
        if(textMark)finishTextBox();
        else if(markTool||selectedMark){setMarkTool(null);setSelectedMark(null);}
        else if(helper)closeHelper();
        else if(inkMode){setInkTool(null);setInkSelection([]);}
        else if(armedTool)setArmedTool(null);
        else if(panel)setPanel(null);
        else if(focus)toggleFocus();
      }
      if(kind==='slides'&&!event.defaultPrevented&&!(event.target as HTMLElement)?.closest('input,textarea,select,button,a,[contenteditable]')){
        if(event.key==='ArrowLeft'||event.key==='ArrowRight'){
          event.preventDefault();turn(page+(event.key==='ArrowRight'?1:-1));
        }
      }
    };
    window.addEventListener('keydown',key);
    return()=>window.removeEventListener('keydown',key);
  },[kind,page,focus,helper,panel,markTool,selectedMark,textMark,armedTool,inkMode,inkAvailable,ink,showMarks]);

  const pagination=kind!=='article'&&<div className={'reader-actions reader-pagination '+(kind==='slides'?'reader-slide-pagination':'')} role="group" aria-label={kind==='slides'?'幻灯片翻页':'文档翻页'}>
    <button type="button" className="home-action" aria-label="上一页" disabled={page<=1} onClick={()=>turn(page-1)}><ReaderIcon name="chevron"/></button>
    <form onSubmit={event=>{event.preventDefault();turn(Number(pageField)||page);}}>
      <input aria-label={kind==='slides'?'幻灯片编号':'物理页码'} inputMode="numeric" value={pageField} onChange={event=>setPageField(event.target.value)}/><span>/ {count}</span>
    </form>
    <button type="button" className="home-action" aria-label="下一页" disabled={page>=count} onClick={()=>turn(page+1)}><ReaderIcon name="chevron"/></button>
    {kind==='pdf'&&<select aria-label="缩放" value={zoom} onChange={event=>setZoom(Number(event.target.value))}><option value={85}>85%</option><option value={100}>适宽</option><option value={125}>125%</option><option value={150}>150%</option></select>}
  </div>;

  const current:ReaderSource={document_id:did,title:doc.title,version:doc.version,kind:fileKind,
    page:kind==='article'?currentBlock?.page:page,block:kind==='article'?block||blocks[0]?.id:undefined};
  const marks=showMarks?notes.filter(note=>note.type==='highlight').flatMap(note=>note.sources)
    .filter(source=>source.document_id===did&&source.version===doc.version):[];
  const activePage=(['region','selection'].includes(scope)?selection?.page:scope==='paragraph'||scope==='section'?selection?.page:undefined)||noteReview?.page||page;
  const activeBlock=(scope==='paragraph'||scope==='section'||scope==='selection'?selection?.block:undefined)||noteReview?.block||block;
  const context:ReaderContext={reading_scope:scope,reading_related:true,
    ...(['paragraph','section','selection'].includes(scope)&&kind==='article'?{reading_block:activeBlock}:{}),
    ...(scope==='region'?{reading_rect:selection?.rect}:{}),
    ...(noteReview?{reading_note_review:{action:noteReview.action,text:noteReview.text}}:{})};
  const canSend=scope==='region'?!!selection?.rect:scope==='selection'?!!selection?.quote:
    scope==='paragraph'||scope==='section'?!!activeBlock:true;
  const scopeName=scope==='region'?'框选区域':scope==='selection'?'选中文字':
    kind==='article'?'当前段落':kind==='slides'?'第 '+activePage+' 张':'第 '+activePage+' 页';
  const ready=kind==='article'?blocks.length>0:doc.preview_ready;
  const defaultScope=kind==='article'?'paragraph':'page';
  const bounds=main.current?.getBoundingClientRect();
  const point=selection?.point;
  const floating=point&&bounds&&bounds.width>540?{
    left:Math.max(10,Math.min(bounds.width-405,point.x-bounds.left-190)),
    top:Math.max(8,Math.min(bounds.height-104,point.y-bounds.top+10))
  }:undefined;

  return <div className={'reader-v2 reader-kind-'+kind+(focus?' reader-focus':'')}>
    <header className="reader-v2-header">
      <div className="reader-ribbon" role="group" aria-label="阅读工具">
        <button className="home-action reader-library-launcher" onClick={()=>setPanel(panel==='library'?null:'library')} aria-expanded={panel==='library'}>
          <ReaderIcon name="library"/><span>你的资料库</span>
        </button>
        <button className="home-action reader-library-launcher" type="button"
          onClick={()=>setPanel(panel==='recent'?null:'recent')} aria-expanded={panel==='recent'}>
          <ReaderIcon name="history"/><span>最近浏览</span>
        </button>
        {tutorSubmission&&tutorQuestion&&<button type="button" className="home-action reader-library-launcher"
         aria-expanded={tutorOpen} onClick={()=>{setHelper(false);setTutorOpen(open=>!open);}}>
         <ReaderIcon name="robot"/><span>试卷辅导</span>
        </button>}
        <div className="reader-ribbon-tools">
          <div className="reader-ribbon-row" aria-label="原页手写工具" title={!inkAvailable&&kind==='article'?'在原版预览中使用手写工具':undefined}>
            {([['pen','pen','手写笔'],['marker','highlight','荧光笔'],['eraser','eraser','橡皮'],['lasso','lasso','套索']] as const).map(([tool,icon,label])=>
              <button className="home-action" key={tool} onClick={()=>selectInkTool(tool)} disabled={!inkAvailable}
                aria-pressed={inkMode===tool}><ReaderIcon name={icon}/>{label}</button>)}
            <button className="home-action" onClick={ink.undo} disabled={!showMarks||!inkAvailable||ink.busy||!ink.canUndo}><ReaderIcon name="undo"/>撤销</button>
          </div>
          <div className="reader-ribbon-row" aria-label="阅读标注工具">
            <button className="home-action" onClick={selectHighlight} disabled={!ready||savingMark}
              aria-pressed={armedTool==='highlight'}><ReaderIcon name="highlight"/>高亮</button>
            <button className="home-action" onClick={()=>selectMarkTool('frame')} disabled={!ready}
              aria-pressed={markTool==='frame'}><ReaderIcon name="crop"/>框选</button>
            <button className="home-action" onClick={()=>selectMarkTool('text')} disabled={!ready}
              aria-pressed={markTool==='text'||!!textMark}><ReaderIcon name="text"/>文字框</button>
            <button className="home-action home-action-prominent" onClick={toggleFocus} aria-pressed={focus}><ReaderIcon name={focus?'exitFocus':'focus'}/>{focus?'退出专注':'专注阅读'}</button>
          </div>
        </div>
      </div>
      {inkMode&&<div className="reader-ink-options" aria-label="手写设置">
        {(inkMode==='pen'||inkMode==='marker')&&<>
          <label>笔色 <input aria-label="手写颜色" type="color" value={inkMode==='marker'?markerColor:penColor} onChange={event=>(inkMode==='marker'?setMarkerColor:setPenColor)(event.target.value)}/></label>
          <label>笔宽 <select aria-label="手写笔宽" value={inkMode==='marker'?markerWidth:penWidth}
            onChange={event=>(inkMode==='marker'?setMarkerWidth:setPenWidth)(Number(event.target.value))}>
            {(inkMode==='marker'?[.008,.014,.023]:[.002,.0035,.007]).map((width,i)=><option key={width} value={width}>{['细','中','粗'][i]}</option>)}
          </select></label>
        </>}
        {kind==='slides'&&!fingerInk&&<span>双指滑动翻页</span>}
        <button className="home-action" aria-pressed={fingerInk} onClick={()=>setFingerInk(!fingerInk)}>手指书写</button>
        {inkMode==='eraser'&&<span>拖过笔迹可擦除整笔</span>}
        {inkMode==='lasso'&&(inkSelection.length?<><span>已圈选 {inkSelection.length} 笔，可拖动</span>
          <button className="home-action" onClick={()=>{void ink.commit({put:[],remove:inkSelection}).then(saved=>{if(saved)setInkSelection([]);});}}>删除所选</button></>:<span>画圈选择手写笔迹</span>)}
      </div>}
      {armedTool==='highlight'&&<div className="reader-ink-options" aria-label="高亮设置">
        <label>颜色 <select className={'reader-color reader-color-'+color} aria-label="高亮颜色" value={color} onChange={e=>setColor(e.target.value)}>
          <option value="yellow">黄色</option><option value="rose">粉色</option><option value="blue">蓝色</option>
        </select></label>
        <span>选中文字即可高亮</span>
      </div>}
      {(markTool||textMark)&&<div className="reader-ink-options" aria-label="页内标注设置">
        {markTool==='frame'&&<>
          <label>框线颜色 <input type="color" aria-label="框线颜色" value={frame?.color||frameColor} onChange={event=>{
            const next=event.target.value;setFrameColor(next);
            if(selectedMark&&frame)annotations.set(selectedMark.scope,selectedMark.id,{...frame,color:next});
          }}/></label>
          <label>框线粗细 <select aria-label="框线粗细" value={frame?.width||frameWidth} onChange={event=>{
            const next=Number(event.target.value) as 2|4|6|8;setFrameWidth(next);
            if(selectedMark&&frame)annotations.set(selectedMark.scope,selectedMark.id,{...frame,width:next});
          }}>{[2,4,6,8].map(width=><option key={width} value={width}>{width} px</option>)}</select></label>
        </>}
        {(markTool==='text'||textMark)&&<>
          <label>字号 <select aria-label="文字字号" value={visibleTextStyle.font_size} onChange={event=>updateTextStyle({font_size:Number(event.target.value)})}>
            {[12,14,16,18,20,24,28,32,36,48].map(size=><option key={size} value={size}>{size} px</option>)}
          </select></label>
          <label>字色 <input type="color" aria-label="文字颜色" value={visibleTextStyle.color} onChange={event=>updateTextStyle({color:event.target.value})}/></label>
          <button type="button" className="home-action" aria-pressed={visibleTextStyle.bold} onClick={()=>updateTextStyle({bold:!visibleTextStyle.bold})}>加粗</button>
          {textMark&&<button className="home-action home-action-prominent" onClick={finishTextBox}>完成</button>}
        </>}
        {!chosenMark&&<span>{markTool==='frame'?'在原页拖动或点击添加矩形框':'在原页点击放置文字框'}</span>}
        {chosenMark&&selectedMark&&<button className="home-action" onClick={()=>{
          annotations.set(selectedMark.scope,selectedMark.id,null);setSelectedMark(null);
        }}>{chosenMark.type==='frame'?'删除选框':'删除'}</button>}
        {frame&&selectedMark&&selectedMark.scope!=='article'&&<button className="home-action" onClick={()=>
          ask('region','请解释选框里的内容。',{page:Number(selectedMark.scope.slice(1)),rect:frame.box})}>问选框</button>}
      </div>}
      <div className="reader-v2-title">
        <strong title={doc.title}>{doc.title}</strong><small>{fileKind==='slides'?'PPTX':fileKind==='article'?'DOCX':'PDF'} · v{doc.version}</small>
        {inkAvailable&&(inkMode||ink.strokes.length>0||ink.status==='error')&&<span className="reader-ink-state" role="status">
          {({loading:'正在读取笔迹',saved:'笔迹已同步',pending:'已保存到本机，等待同步',offline:'同步暂不可用',error:'笔迹保存失败'})[ink.status]}
        </span>}
      </div>
    </header>

    {panel&&<aside className="reader-v2-side" aria-label={panel==='library'?'你的资料库':'最近浏览'}>
      <header><strong>{panel==='library'?'你的资料库':'最近浏览'}</strong>
        <button className="icon-button" aria-label="关闭阅读侧栏" onClick={()=>setPanel(null)}><ReaderIcon name="close"/></button>
      </header>
      {panel==='library'&&<>
        {fileKind==='article'&&doc.preview_ready&&<button className="home-action reader-doc-view" onClick={()=>{
          const next=!original;setOriginal(next);setSelection(null);setMarkTool(null);setSelectedMark(null);setScope(next?'page':'paragraph');
          locate(page,next?undefined:blocks.find(p=>p.page===page)?.id||blocks[0]?.id,0,next?'pdf':'article');
        }}>{original?'正文视图':'原页视图'}</button>}
        <ReaderLibrary documents={h.documents} student={h.studentId} active={did} onNavigate={()=>setPanel(null)}/>
      </>}
      {panel==='recent'&&<ReaderRecent student={h.studentId} close={()=>setPanel(null)}/>}
    </aside>}

    <section className="reader-v2-main" ref={main} onTouchStart={event=>{
      const target=event.target as HTMLElement;
      if(kind!=='slides'||markTool||target.closest('.reader-assistant-dock,.reader-pagination,.reader-resume-actions,.reader-v2-footer,.reader-page-memo,.reader-annotation-layer')||
        main.current?.querySelector('[data-ink-writing=true]')){touch.current=null;return;}
      const first=event.touches[0],second=event.touches[1];
      if(!first||event.touches.length!==(inkMode?2:1)||(inkMode&&fingerInk)){touch.current=null;return;}
      const point:[number,number]=second?[(first.clientX+second.clientX)/2,(first.clientY+second.clientY)/2]:[first.clientX,first.clientY];
      touch.current={start:point,last:point,two:!!second};
    }} onTouchMove={event=>{
      const gesture=touch.current;
      const first=event.touches[0],second=event.touches[1];
      if(gesture?.two&&first&&second)gesture.last=[(first.clientX+second.clientX)/2,(first.clientY+second.clientY)/2];
    }} onTouchCancel={()=>{touch.current=null;}} onTouchEnd={event=>{
      const gesture=touch.current,p=event.changedTouches[0];
      touch.current=null;
      if(!gesture||!p||main.current?.querySelector('[data-ink-writing=true]'))return;
      const last=gesture.two?gesture.last:[p.clientX,p.clientY];
      if(Math.abs(last[1]-gesture.start[1])>45)return;
      const dx=last[0]-gesture.start[0];if(Math.abs(dx)>65)turn(page+(dx<0?1:-1));
    }}>
      <div className={'reader-content-with-memo '+(kind==='slides'?'memo-below':'memo-right')}>
      {ready?<ReaderCanvas doc={doc} kind={kind} blocks={blocks} page={page} block={block} count={count} ratios={structure?.ratios}
        zoom={zoom} font={font} leading={leading} column={column} canvas={canvas} selection={selection} marks={marks}
        showMarks={showMarks}
        annotation={{tool:markTool,color:frameColor,width:frameWidth,selected:selectedMark,textStyle,canSelectText:!inkMode&&!armedTool,
          onSelect:setSelectedMark,onFinishText:finishTextBox,get:annotations.get,set:annotations.set}}
        ink={showMarks&&inkAvailable?{settings:{tool:inkMode,color:inkMode==='marker'?markerColor:penColor,width:inkMode==='marker'?markerWidth:penWidth,finger:fingerInk},
          controller:ink,selected:inkSelection,onSelect:setInkSelection,activePage:page}:undefined}
        onSelect={capture} onParagraph={askParagraph} onMove={trackScroll} slidePagination={kind==='slides'?<div className="reader-slide-controls">{pagination}</div>:null}/>:
        <div className="empty-state reader-loading"><strong>{loadError||'正在准备阅读内容'}</strong>
          {doc.processing.error&&<p>{doc.processing.error}</p>}
          {['failed','needs_ocr','interrupted'].includes(doc.status)&&<button className="secondary"
            onClick={()=>post('/documents/'+did+'/retry',{}).then(h.reloadDocuments).catch(e=>h.notify(e.message))}>重试资料处理</button>}</div>}
      {ready&&<ReaderNotePane below={kind==='slides'} student={h.studentId} label={kind==='article'?'本节笔记':'本页笔记'}>
        <header>
          <label htmlFor="reader-memo"><ReaderIcon name="notes"/>{kind==='article'?'本节笔记':'本页笔记'}</label>
          <span role="status">{({loading:'读取中',pending:'待同步',saved:'已保存',offline:'同步暂不可用',error:'本机保存失败'})[annotations.status]}</span>
          <div className="reader-note-actions">
            <button type="button" className="home-action" aria-pressed={showMarks} onClick={togglePreviousMarks}>此前笔记</button>
            <button className="home-action" onClick={()=>reviewCurrentNote('check')}>检查笔记</button>
            <button className="home-action" onClick={()=>reviewCurrentNote('expand')}>补全笔记</button>
            {!!additions.length&&<button className="home-action" onClick={undoSupplement}>撤回补全</button>}
          </div>
        </header>
        <textarea id="reader-memo" ref={memoInput} value={memoText} maxLength={6000}
          placeholder="记下重点、疑问或自己的理解…"
          onChange={event=>annotations.set(annotationScope,memoId,{type:'memo',text:event.target.value})}/>
      </ReaderNotePane>}
      </div>
      {selection&&(selection.quote||selection.rect)&&<div className={"reader-selection"+(floating?" reader-selection-floating":"")} style={floating} role="group" aria-label="选区操作">
        <span>{selection.rect?'已框选原文':'已选择 '+selection.quote?.length+' 字'}</span>
        <button className="home-action" onClick={()=>ask(selection.rect?'region':'selection','请解释选中的内容。',selection)}>问慧研</button>
        <button className="reader-selection-dismiss" aria-label="取消选区" onClick={()=>{setSelection(null);if(['selection','region'].includes(scope))setScope(defaultScope);}}><ReaderIcon name="close"/></button>
      </div>}
      {kind!=='slides'&&<footer className="reader-v2-footer">
        {kind==='article'?<div className="reader-actions">
          <span className="reader-position">{currentBlock?.kind==='heading'?currentBlock.text:'正文'}</span>
          <label className="reader-view-option">字号<select aria-label="阅读字号" value={font} onChange={e=>setFont(Number(e.target.value))}><option value={16}>小</option><option value={18}>中</option><option value={22}>大</option></select></label>
          <label className="reader-view-option">栏宽<select aria-label="阅读栏宽" value={column} onChange={e=>setColumn(Number(e.target.value))}><option value={58}>窄</option><option value={74}>中</option><option value={92}>宽</option></select></label>
          <label className="reader-view-option">行距<select aria-label="阅读行距" value={leading} onChange={e=>setLeading(Number(e.target.value))}><option value={1.5}>紧凑</option><option value={1.8}>标准</option><option value={2.2}>宽松</option></select></label>
        </div>:pagination}

      </footer>}
      <ReaderAssistantDock student={h.studentId} buttonRef={robotButton} open={helper||tutorOpen}
       panelId={tutorSubmission&&tutorQuestion&&!helper?'question-tutor-popover':'reader-assistant-popover'}
       disabled={!ready||doc.processing.archived||doc.processing.course_role==='journal'}
       onToggle={()=>{
        if(helper)closeHelper();
        else if(tutorSubmission&&tutorQuestion)setTutorOpen(open=>!open);
        else ask(selection?.rect?'region':selection?.quote?'selection':defaultScope,'',selection||undefined);
       }}>
      {tutorSubmission&&tutorQuestion&&<QuestionTutor key={tutorSubmission+':'+tutorQuestion} open={tutorOpen}
       thread={{submission:tutorSubmission,question:tutorQuestion}}
       reading={{document_id:did,page,block:kind==='article'?block:undefined,
        selection:selection?.page===page&&(!selection.block||selection.block===block)?selection.quote:undefined}}
       close={()=>{setTutorOpen(false);requestAnimationFrame(()=>robotButton.current?.focus({preventScroll:true}));}}/>}
    {helper&&<aside id="reader-assistant-popover" className="huiyan-assistant reader-v2-helper reader-assistant-popover" role="dialog" aria-label="慧研小助手">
      <AssistantHeader subtitle="资料解读" close={closeHelper} closeRef={closeRobotButton} closeLabel="关闭慧研小助手"
       actions={<><button type="button" className="assistant-text-action" onClick={()=>void newReadingConversation()} disabled={!!(cid&&h.generating[cid])}>新对话</button>{cid&&<Link className="assistant-close" href={'/assistant?'+new URLSearchParams({record:'c:'+cid})} aria-label="在慧研助手中继续阅读疑问" title="带着资料位置和疑问继续"><ReaderIcon name="robot"/></Link>}</>}/>
      <div className="reader-assistant-options">
        <span>{scopeName} · 自动结合相关资料</span>
        {noteReview&&<div className="reader-note-review">
          <span>{noteReview.action==='check'?'检查':'建议补全'}{noteReview.block?'本节':'本页'}笔记</span>
          <button className="quiet" onClick={()=>setNoteReview(null)}>移除笔记</button>
        </div>}
      </div>
      <ChatPanel compact minimal id={cid} page={activePage} selectedText={scope==='selection'?selection?.quote:undefined} readingContext={context}
        readingLabel={scopeName} canSend={canSend} initialPrompt={prompt} promptVersion={promptVersion} onSaveToMemo={saveToMemo}/>
    </aside>}
      </ReaderAssistantDock>
    </section>

    {handoff&&<Modal title="从综合对话带来的问题" close={()=>setHandoff(null)}><p className="pre-wrap">{handoff.question}</p>
      <button className="primary" onClick={()=>{ask(defaultScope,handoff.question);localStorage.removeItem('huiyan-handoff-'+did);setHandoff(null);}}>带入阅读助手</button></Modal>}
  </div>;
}
