'use client';
import {publicPath} from './paths';
import LoadingProgress,{LoadingRing} from './LoadingProgress';

import React,{createContext,useCallback,useContext,useEffect,useRef,useState} from 'react';
import Link from 'next/link';
import ReaderIcon from './ReaderIcons';
import {usePathname} from 'next/navigation';

export type Doc={id:string;title:string;original_name:string;version:number;status:string;preview_ready:boolean;preview_revision?:string;last_page:number;processing:{source?:string;course_role?:'lecture'|'book'|'journal';course_module?:string;lecture_number?:number;archived?:boolean;page_count?:number;indexed_pages?:number;error?:string;ocr?:string;index?:string}};
export type Profile={target_school:string;major:string;exam_date:string;daily_minutes:number;target_course_score:number};
export type Citation={url?:string;evidence_id:string;document_id:string;version:number;physical_page:number;block_id?:string;rect?:[number,number,number,number];title:string;text:string};
export type Msg={id:string;role:string;content:string;status:string;context:any};
export type Room={id:string;kind:string;title:string;mode:string;style:string;scope:string[];document_id?:string;messages?:Msg[]};
export async function api(path:string,options:RequestInit={}) {const response=await fetch(publicPath('/api'+path),{...options,headers:options.body instanceof FormData?options.headers:{'Content-Type':'application/json',...options.headers}});let value:any;try{value=await response.json();}catch{throw Error('服务返回无效，请检查本地 API 是否启动。');}if(!response.ok)throw Error(typeof value.detail==='string'?value.detail:'请求失败，请检查输入后重试。');return value;}
export const post=(path:string,value:any,method='POST')=>api(path,{method,body:JSON.stringify(value)});
type Hub={studentId:string|null;needsLogin:boolean;ready:boolean;error:string;documents:Doc[];profile:Profile|null;health:any;refresh:()=>Promise<void>;reloadDocuments:()=>Promise<void>;setProfile:(p:Profile)=>void;rooms:Record<string,Room>;loadRoom:(id:string)=>Promise<Room>;send:(id:string,text:string,context?:any)=>Promise<boolean>;cancel:(id:string)=>void;generating:Record<string,boolean>;notice:string;notify:(text:string)=>void};
const Context=createContext<Hub>(null as any);
export const useHub=()=>useContext(Context);
export function HubProvider({children}:{children:React.ReactNode}){
 const [ready,setReady]=useState(false),[error,setError]=useState(''),[documents,setDocuments]=useState<Doc[]>([]),[profile,setProfile]=useState<Profile|null>(null),[health,setHealth]=useState<any>({}),[rooms,setRooms]=useState<Record<string,Room>>({}),[generating,setGenerating]=useState<Record<string,boolean>>({}),[notice,setNotice]=useState('');
 const [studentId,setStudentId]=useState<string|null>(null),[needsLogin,setNeedsLogin]=useState(false);
 const controllers=useRef<Record<string,AbortController>>({});
 const reloadDocuments=useCallback(async()=>setDocuments(await api('/documents')),[]);
 const refresh=async()=>{try{const early=(window as any).__huiyanBootstrap;delete (window as any).__huiyanBootstrap;const identity=(early?await early:null)||await api('/bootstrap');setStudentId(identity.student_id);setNeedsLogin(!identity.authenticated);if(!identity.authenticated){setReady(false);setRooms({});setDocuments([]);setError('');return;}setDocuments(identity.documents);setProfile(identity.profile);setHealth(identity.health);setReady(true);setError('');}catch(e:any){setError(e.message);}};
 useEffect(()=>{refresh();},[]);
 const documentsPending=documents.some(doc=>['queued','processing'].includes(doc.status));
 useEffect(()=>{if(!ready||!documentsPending)return;const t=setInterval(()=>{if(!document.hidden)reloadDocuments().catch(()=>{});},8000);return()=>clearInterval(t);},[ready,documentsPending]);
 useEffect(()=>{if(notice){const t=setTimeout(()=>setNotice(''),7000);return()=>clearTimeout(t);}},[notice]);
 const pendingRooms=useRef<Record<string,Promise<Room>|undefined>>({});
 const recentRooms=useRef<Record<string,{value:Room;time:number}|undefined>>({});
 const loadRoom=async(id:string)=>{
  const pending=pendingRooms.current[id];if(pending)return pending;
  const recent=recentRooms.current[id];if(recent&&Date.now()-recent.time<1200)return recent.value;
  const job=api('/conversations/'+id).then(room=>{if(!controllers.current[id]){recentRooms.current[id]={value:room,time:Date.now()};setRooms(old=>({...old,[id]:room}));}return room;}).finally(()=>{delete pendingRooms.current[id];});
  pendingRooms.current[id]=job;return job;
 };
 const send=async(id:string,text:string,context:any={})=>{
  if(controllers.current[id])return false;delete recentRooms.current[id];
  const controller=new AbortController();controllers.current[id]=controller;setGenerating(g=>({...g,[id]:true}));
  const temp='pending-'+crypto.randomUUID();let answerId=temp,answer='',status='streaming';
  setRooms(old=>({...old,[id]:{...old[id],messages:[...(old[id]?.messages||[]),{id:crypto.randomUUID(),role:'user',content:text,status:'complete',context},{id:temp,role:'assistant',content:'',status:'streaming',context:{}}]}}));
  const update=(fn:(m:Msg)=>Msg)=>setRooms(old=>({...old,[id]:{...old[id],messages:(old[id]?.messages||[]).map(m=>m.id===answerId||m.id===temp?fn(m):m)}}));
  try{
   const response=await fetch(publicPath('/api/conversations/'+id+'/messages'),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({message:text,...context}),signal:controller.signal});
   if(!response.ok){const v=await response.json();throw Error(v.detail||'发送失败');}
   const reader=response.body!.getReader(),decoder=new TextDecoder();let buffer='';
   const frame=(raw:string)=>{const kind=raw.split('\n').find(x=>x.startsWith('event:'))?.slice(6).trim();const data=raw.split('\n').filter(x=>x.startsWith('data:')).map(x=>x.slice(5).trim()).join('\n');if(!data)return;const value=JSON.parse(data);
    if(kind==='start'){answerId=value.message_id;update(m=>({...m,id:answerId,context:{...value.context,citations:value.citations}}));}
    if(kind==='progress'){update(m=>({...m,context:{...m.context,progress:value}}));}
    if(kind==='delta'){answer+=value.text;update(m=>({...m,content:answer}));}
    if(kind==='evidence'){update(m=>({...m,context:{...m.context,citations:value.citations,retrieval_engine:value.engine}}));}
    if(kind==='error'){status='error';setNotice(value.message);update(m=>({...m,context:{...m.context,error:value.message},content:answer||'未能完成回答：'+value.message}));}
    if(kind==='done'){status=value.status;update(m=>({...m,status}));}
   };
   while(true){const chunk=await reader.read();buffer+=decoder.decode(chunk.value,{stream:!chunk.done});buffer=buffer.replace(/\r\n/g,'\n');let end;while((end=buffer.indexOf('\n\n'))>=0){frame(buffer.slice(0,end));buffer=buffer.slice(end+2);}if(status!=='streaming'){await reader.cancel();break;}if(chunk.done){if(buffer.trim())frame(buffer);break;}}
   if(status==='streaming')throw Error('连接中断，回答可能不完整。');
  }catch(e:any){status=e.name==='AbortError'?'interrupted':'error';if(e.name!=='AbortError')setNotice(e.message);update(m=>({...m,status,content:answer||(e.name==='AbortError'?'已停止回答。':'未能发送：'+e.message),context:{...m.context,error:e.name==='AbortError'?undefined:e.message}}));}
  finally{delete controllers.current[id];setGenerating(g=>({...g,[id]:false}));if(answerId!==temp)setTimeout(()=>{delete recentRooms.current[id];loadRoom(id).catch(()=>{});},300);}
  return status==='complete';
 };
 return <Context.Provider value={{studentId,needsLogin,ready,error,documents,profile,health,refresh,reloadDocuments,setProfile,rooms,loadRoom,send,cancel:id=>controllers.current[id]?.abort(),generating,notice,notify:setNotice}}>{children}</Context.Provider>;
}

export function Shell({children}:{children:React.ReactNode}){
 const h=useHub(),path=usePathname();const [open,setOpen]=useState<'import'|'account'|'profile'|null>(null);
 const [eyeCare,setEyeCare]=useState(false),[uploading,setUploading]=useState(false);
 const tools=useRef<HTMLDivElement>(null);
 useEffect(()=>{
  if(open!=='import'&&open!=='account')return;
  const closeOutside=(event:PointerEvent)=>{if(event.target instanceof Node&&!tools.current?.contains(event.target))setOpen(null);};
  const closeOnEscape=(event:KeyboardEvent)=>{if(event.key==='Escape')setOpen(null);};
  document.addEventListener('pointerdown',closeOutside);document.addEventListener('keydown',closeOnEscape);
  return()=>{document.removeEventListener('pointerdown',closeOutside);document.removeEventListener('keydown',closeOnEscape);};
 },[open]);
 useEffect(()=>setOpen(null),[path]);
 useEffect(()=>{let value=false;try{value=localStorage.getItem('huiyan-theme')==='eye-care';if(localStorage.getItem('huiyan-theme')==='dark')localStorage.setItem('huiyan-theme','light');}catch{}setEyeCare(value);document.documentElement.dataset.theme=value?'eye-care':'light';},[]);
 if(path.startsWith('/admin'))return <>{children}</>;
 if(h.needsLogin)return <StudentLogin/>;
 const nav=[['/','首页'],['/assistant','慧研助手'],['/reading','资料阅读'],['/practice','习题训练']];
 return <div className="workspace"><header className="global-nav"><Link href="/" className="brand"><img src={publicPath('/favicon.svg')} alt=""/><span>慧研<small>HUIYAN</small></span></Link><nav aria-label="主导航">{nav.map(([url,label])=><Link key={url} href={url} prefetch={false} className={path===url?'active':''}>{label}</Link>)}</nav><div className="nav-tools workspace-tools" ref={tools}>
  <div className="workspace-tool">
   <button type="button" className="workspace-tool-trigger" aria-label="导入资料" title="导入资料" aria-expanded={open==='import'} onClick={()=>setOpen(open==='import'?null:'import')}>
    <ReaderIcon name="upload"/>导入资料
   </button>
   {open==='import'&&<div className="workspace-tool-menu workspace-import-menu" aria-busy={uploading}>
    <label className="workspace-import-picker">
     <input aria-label="选择资料文件" aria-describedby="workspace-import-format" type="file"
      accept=".pdf,.pptx,.docx" disabled={!h.ready||uploading}
      onChange={async e=>{
      const input=e.currentTarget,file=input.files?.[0];if(!file)return;
      const body=new FormData();body.append('file',file);setUploading(true);
      try{
       await api('/documents',{method:'POST',body});await h.reloadDocuments();setOpen(current=>current==='import'?null:current);
       h.notify('资料已接收，后台会识别科目并为匹配的专业课资料建立向量索引。');
      }catch(err:any){h.notify(err.message);}
      finally{setUploading(false);input.value='';}
      }}/>
     <ReaderIcon name="upload"/>
     <span>{uploading?'正在上传…':'选择文件'}</span>
    </label>
    <p id="workspace-import-format">PDF、PPTX、DOCX<br/>旧版 PPT 请先另存为 PPTX</p>
    {uploading&&<LoadingRing label="正在上传资料"/>}
   </div>}
  </div>
  <button type="button" className="workspace-tool-trigger" aria-haspopup="dialog" aria-expanded={open==='profile'} onClick={()=>setOpen('profile')}>
   <ReaderIcon name="notes"/>我的档案
  </button>
  <button type="button" className="workspace-tool-trigger workspace-theme" aria-label={eyeCare?'切换正常模式':'开启护眼模式'} title={eyeCare?'切换正常模式':'开启护眼模式'} aria-pressed={eyeCare} onClick={()=>{
   setOpen(null);const value=!eyeCare;setEyeCare(value);try{localStorage.setItem('huiyan-theme',value?'eye-care':'light');}catch{}document.documentElement.dataset.theme=value?'eye-care':'light';
  }}><ReaderIcon name="eye"/></button>
  {h.studentId&&<div className="workspace-tool">
   <button type="button" className="workspace-tool-trigger workspace-account" aria-expanded={open==='account'} onClick={()=>setOpen(open==='account'?null:'account')}>
    <ReaderIcon name="account"/><span>学号 {h.studentId}</span><ReaderIcon name="chevron"/>
   </button>
   {open==='account'&&<div className="workspace-tool-menu workspace-account-menu">
    <button type="button" onClick={async()=>{
     Object.values(h.generating).some(Boolean)&&Object.keys(h.generating).forEach(h.cancel);
     try{await post('/auth/logout',{});location.replace(publicPath('/'));}
     catch(error){h.notify((error as Error).message);}
    }}>退出登录</button>
   </div>}
  </div>}
 </div></header>
 {h.error?<div className="connection-error">{h.error}<button onClick={h.refresh}>重新连接</button></div>:!h.ready?<div className="loading-page"><LoadingProgress label="正在打开你的学习空间…"/></div>:<main className="page-host">{children}</main>}
 {h.notice&&<div className="toast" role="status">{h.notice}</div>}
 {open==='profile'&&<ProfileDialog close={()=>setOpen(null)}/>}
 </div>;
}

export function ProfileDialog({close}:{close:()=>void}){
 const h=useHub();const [value,setValue]=useState<Profile>(h.profile||{target_school:'',major:'',exam_date:'',daily_minutes:120,target_course_score:0});const [error,setError]=useState(''),[saving,setSaving]=useState(false);
 const field=(key:keyof Profile,text:string,type='text')=><label>{text}<input type={type} value={value[key]} onChange={e=>setValue(v=>({...v,[key]:type==='number'?Number(e.target.value):e.target.value}))}/></label>;
 return <Modal title="我的档案" close={close}><p className="muted">考试日请以你确认的安排为准。未填写时不会自动推算成官方日期。</p><form className="form-stack" onSubmit={async e=>{e.preventDefault();setSaving(true);try{h.setProfile(await post('/profile',value,'PUT'));close();h.notify('学习档案已保存，首页同步更新。');}catch(err:any){setError(err.message);}finally{setSaving(false);}}}>{field('target_school','目标院校')}{field('major','目标专业 / 专业课')}{field('target_course_score','专业课目标分（0 为未设置）','number')}{field('exam_date','确认的考试日期','date')}{field('daily_minutes','每日专业课目标（分钟）','number')}{error&&<p className="error">{error}</p>}<button className="primary" disabled={saving}>{saving?'保存中…':'保存学习档案'}</button></form></Modal>;
}
export function Modal({title,description,close,children}:{title:string;description?:string;close:()=>void;children:React.ReactNode}){
 const ref=useRef<HTMLDialogElement>(null);useEffect(()=>{ref.current?.showModal();const el=ref.current;const handler=()=>close();el?.addEventListener('cancel',handler);return()=>el?.removeEventListener('cancel',handler);},[]);
 return <dialog ref={ref} className="modal" aria-label={title}>
  <header className={description?'modal-heading-described':undefined}>
   <h2>{title}</h2>{description&&<p className="modal-description">{description}</p>}
   <button type="button" aria-label="关闭面板" className="icon-button" onClick={close}><ReaderIcon name="close"/></button>
  </header>
  <div className="modal-body">{children}</div>
 </dialog>;
}
export function useActivity(kind:'reading'|'chat'|'practice',documentId?:string,page?:number,waiting=false){
 const h=useHub();const last=useRef(Date.now());useEffect(()=>{const mark=()=>last.current=Date.now();window.addEventListener('pointerdown',mark);window.addEventListener('keydown',mark);window.addEventListener('scroll',mark,true);let start=Date.now();const timer=setInterval(()=>{const now=Date.now();if(h.ready&&document.visibilityState==='visible'&&now-last.current<300000&&!waiting){post('/activities',{event_id:crypto.randomUUID(),kind,document_id:documentId,page,start:Math.floor(Math.max(start,now-60000)/1000),end:Math.floor(now/1000)}).catch(()=>{});}start=now;},15000);return()=>{clearInterval(timer);window.removeEventListener('pointerdown',mark);window.removeEventListener('keydown',mark);window.removeEventListener('scroll',mark,true);};},[h.ready,kind,documentId,page,waiting]);
}

function StudentLogin(){
 const h=useHub();const [number,setNumber]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 return <div className="student-entry"><section className="student-entry-card"><img src={publicPath('/favicon.svg')} alt=""/><span className="eyebrow">HUIYAN</span><h1>欢迎来到慧研</h1><p>输入学号，继续你的备考学习。</p><form className="form-stack" onSubmit={async e=>{e.preventDefault();setBusy(true);setError('');try{await post('/auth/login',{student_id:number.trim()});await h.refresh();}catch(err:any){setError(err.message);}finally{setBusy(false);}}}><label htmlFor="huiyan-student-id">学号</label><input id="huiyan-student-id" aria-label="学号" inputMode="numeric" autoComplete="username" maxLength={20} value={number} onChange={e=>setNumber(e.target.value)} placeholder="请输入学号" required/>{error&&<p className="error" role="alert">{error}</p>}<button className="primary" disabled={busy}>{busy?'正在验证…':'进入慧研'}</button></form></section></div>;
}
