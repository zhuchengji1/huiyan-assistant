'use client';

import {useEffect,useRef,useState} from 'react';
import {AssistantHeader} from './AssistantChrome';
import dynamic from 'next/dynamic';
const ChatPanel=dynamic(()=>import('./ChatPanel'));
import {api,useHub} from './Hub';
import LoadingProgress from './LoadingProgress';
import ReaderAssistantDock from './ReaderAssistantDock';
import ReaderIcon from './ReaderIcons';
import {publicPath} from './paths';

export type HomeNews={id:string;kind:'video'|'article';title:string};
export const homeNewsKey=(item:HomeNews)=>item.kind+':'+item.id;

export default function HomeAssistant({items,selected,setSelected,open,setOpen}:{
 items:HomeNews[];selected:string;setSelected:(value:string)=>void;open:boolean;setOpen:(value:boolean)=>void;
}){
 const h=useHub(),launcher=useRef<HTMLButtonElement>(null),closeButton=useRef<HTMLButtonElement>(null);
 const [id,setId]=useState<string|null>(null),[error,setError]=useState(''),[attempt,setAttempt]=useState(0);
 useEffect(()=>{
  if(!open||id||!h.ready)return;
  const request=new AbortController();
  setError('');
  async function load(){
   try{
    const rooms=await api('/conversations?kind=home',{signal:request.signal});
    if(request.signal.aborted)return;
    const room=rooms[0]||await api('/conversations',{method:'POST',body:JSON.stringify({kind:'home'}),signal:request.signal});
    if(!request.signal.aborted)setId(room.id);
   }catch(error){if(!request.signal.aborted)setError((error as Error).message);}
  }
  void load();
  return()=>request.abort();
 },[open,id,attempt,h.ready]);
 useEffect(()=>{if(open)closeButton.current?.focus({preventScroll:true});},[open]);
 const current=items.find(item=>homeNewsKey(item)===selected);
 function close(){setOpen(false);requestAnimationFrame(()=>launcher.current?.focus({preventScroll:true}));}
 return <div className="workspace-assistant-dock">
  <ReaderAssistantDock student={h.studentId} buttonRef={launcher} open={open} disabled={!h.ready}
   panelId="home-assistant-popover" storageScope="home" onToggle={()=>setOpen(!open)}>
   <aside id="home-assistant-popover" hidden={!open} className="huiyan-assistant question-tutor reader-v2-helper reader-assistant-popover"
    role="dialog" aria-label="慧研小助手" onKeyDown={event=>{
     if(event.key==='Escape'&&event.target instanceof Element&&!event.target.closest('dialog')){event.stopPropagation();close();}
    }}>
    <AssistantHeader subtitle="每日信息解读" close={close} closeRef={closeButton} closeLabel="关闭每日信息解读" actions={id?<a className="assistant-close" href={publicPath('/assistant?'+new URLSearchParams({record:'c:'+id}))} aria-label="在慧研助手中继续解读" title="继续当前消息与疑问"><ReaderIcon name="robot"/></a>:undefined}/>
    <div className="assistant-context-picker">
     <label>解读消息<select aria-label="选择要解读的消息" value={current?selected:''}
      disabled={!!(id&&h.generating[id])} onChange={event=>setSelected(event.target.value)}>
      <option value="">请选择每日信息</option>
      {items.map(item=><option key={homeNewsKey(item)} value={homeNewsKey(item)}>{item.title}</option>)}
     </select></label>
    </div>
    {id?<ChatPanel id={id} minimal initialPrompt={current?'请解释这条消息的主要内容、对我备考的影响，以及需要注意的事项。':undefined}
     promptVersion={selected?items.findIndex(item=>homeNewsKey(item)===selected)+1:0}
     newsItems={current?[{kind:current.kind,id:current.id}]:[]}
     emptyText="选择一条消息，可以问它在说什么、与备考有什么关系，或有哪些时间和事项需要关注。"/>:
     error?<div className="question-tutor-error" role="alert">{error}<button className="secondary" onClick={()=>setAttempt(n=>n+1)}>重试</button></div>:
     open&&<LoadingProgress label="正在打开每日信息解读…"/>}
   </aside>
  </ReaderAssistantDock>
 </div>;
}
