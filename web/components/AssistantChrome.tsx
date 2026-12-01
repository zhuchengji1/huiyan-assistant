'use client';

import {useEffect,useRef,useState} from 'react';
import type {ReactNode,RefObject,KeyboardEventHandler} from 'react';
import ReaderIcon from './ReaderIcons';

export function AssistantHeader({subtitle,close,closeRef,closeLabel,actions}:{
 subtitle:string;close:()=>void;closeRef?:RefObject<HTMLButtonElement>;closeLabel:string;actions?:ReactNode;
}){
 return <header className="assistant-header">
  <div className="assistant-identity"><span className="assistant-avatar"><ReaderIcon name="robot"/></span>
   <div><strong>慧研小助手</strong><small>{subtitle}</small></div>
  </div>
  <div className="assistant-header-actions">{actions}
   <button type="button" className="assistant-close" ref={closeRef} aria-label={closeLabel} onClick={close}><ReaderIcon name="close"/></button>
  </div>
 </header>;
}

export function AssistantComposer({value,onChange,onKeyDown,disabled,busy=false,canSend=true,label,textareaRef,options,attachments,allowEmpty=false}:{
 value:string;onChange:(value:string)=>void;onKeyDown?:KeyboardEventHandler<HTMLTextAreaElement>;
 disabled?:boolean;busy?:boolean;canSend?:boolean;label:string;textareaRef?:RefObject<HTMLTextAreaElement>;options?:ReactNode;attachments?:ReactNode;allowEmpty?:boolean;
}){
 const [height,setHeight]=useState(0),[dragging,setDragging]=useState(false),drag=useRef<{id:number;y:number;height:number}|null>(null);
 const limit=(value:number)=>Math.round(Math.max(60,Math.min(360,window.innerHeight*.38,value)));
 const adjust=(value:number,save=false)=>{const next=limit(value);setHeight(next);if(save)try{localStorage.setItem('huiyan-composer-height',String(next));}catch{}};
 useEffect(()=>{try{const value=Number(localStorage.getItem('huiyan-composer-height'));if(value>=60)adjust(value);}catch{}},[]);
 return <div className={'composer assistant-composer'+(height?' is-user-sized':'')+(dragging?' is-input-resizing':'')} style={height?{'--input-height':height+'px'} as any:undefined}>
  <div className="assistant-input-resizer" role="separator" aria-label="调整输入框高度" aria-orientation="horizontal" aria-valuemin={60} aria-valuemax={360} aria-valuenow={height||60} tabIndex={0} title="向上拖动增高输入框，双击恢复默认"
   onDoubleClick={()=>{setHeight(0);try{localStorage.removeItem('huiyan-composer-height');}catch{}}}
   onPointerDown={event=>{if(event.button!==0)return;event.preventDefault();event.currentTarget.setPointerCapture(event.pointerId);drag.current={id:event.pointerId,y:event.clientY,height:event.currentTarget.parentElement!.querySelector('textarea')!.getBoundingClientRect().height};setDragging(true);}}
   onPointerMove={event=>{const value=drag.current;if(value?.id===event.pointerId)adjust(value.height+value.y-event.clientY);}}
   onPointerUp={event=>{const value=drag.current;if(value?.id===event.pointerId){adjust(value.height+value.y-event.clientY,true);drag.current=null;setDragging(false);event.currentTarget.releasePointerCapture(event.pointerId);}}}
   onLostPointerCapture={()=>{drag.current=null;setDragging(false);}} onPointerCancel={()=>{drag.current=null;setDragging(false);}}
   onKeyDown={event=>{if(['ArrowUp','ArrowDown','Home','End'].includes(event.key)){event.preventDefault();adjust(event.key==='Home'?60:event.key==='End'?360:(height||60)+(event.key==='ArrowUp'?16:-16),true);}}}/>
  {attachments}
  <textarea ref={textareaRef} aria-label={label} placeholder="输入你的问题…" value={value}
   onChange={event=>onChange(event.target.value)} onKeyDown={onKeyDown} maxLength={12000} rows={2} disabled={disabled}/>
  <footer><div className="assistant-composer-options">{options}</div>
   <button type="submit" className="send assistant-send" aria-label={busy?'停止回答':'发送问题'}
    disabled={disabled||(!busy&&((!value.trim()&&!allowEmpty)||!canSend))}>
    {busy?<span aria-hidden="true">■</span>:<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18"
     fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 19V5m-6 6 6-6 6 6"/></svg>}
   </button>
  </footer>
 </div>;
}
