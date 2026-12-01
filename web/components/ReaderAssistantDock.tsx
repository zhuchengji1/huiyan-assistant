'use client';

import {useEffect,useRef,useState,type CSSProperties,type PointerEvent,type ReactNode,type RefObject} from 'react';
import ReaderIcon from './ReaderIcons';

type Position = {side:'left'|'right'; height:number};
type Drag = {pointerId:number; x:number; y:number; moved:boolean};
type PanelPosition = {x:number;y:number};
type PanelDrag = {pointerId:number;x:number;y:number;left:number;top:number;width:number;height:number;moved:boolean};
const defaultPosition:Position = {side:'right',height:.58};
const clamp = (value:number,min:number,max:number) => Math.min(Math.max(value,min),max);

export default function ReaderAssistantDock({student,buttonRef,open,disabled,onToggle,children,panelId='reader-assistant-popover',storageScope='reader'}:{
  student:string|null; buttonRef:RefObject<HTMLButtonElement>; open:boolean; disabled:boolean;
  onToggle:()=>void; children:ReactNode; panelId?:string; storageScope?:'reader'|'practice'|'home';
}){
  const area=useRef<HTMLDivElement>(null);
  const gesture=useRef<Drag>();
  const panelGesture=useRef<PanelDrag>();
  const panelPosition=useRef<PanelPosition|null>(null);
  const [freePanel,setFreePanel]=useState<PanelPosition|null>(null);
  const skipClick=useRef(false);
  const [position,setPosition]=useState(defaultPosition);
  const [floating,setFloating]=useState<{x:number;height:number}|null>(null);
  const key='huiyan-'+storageScope+'-assistant-dock:'+student;

  useEffect(()=>{
    let saved=defaultPosition;
    let savedPanel:PanelPosition|null=null;
    try{
      const value=JSON.parse(localStorage.getItem(key)||'null');
      if(value&&(value.side==='left'||value.side==='right')&&typeof value.height==='number'&&Number.isFinite(value.height)){
        saved={side:value.side,height:clamp(value.height,0,1)};
        if(value.panel&&Number.isFinite(value.panel.x)&&Number.isFinite(value.panel.y)){
          savedPanel={x:clamp(value.panel.x,0,1),y:clamp(value.panel.y,0,1)};
        }
      }
    }catch{}
    setPosition(saved);
    panelPosition.current=savedPanel;setFreePanel(savedPanel);
  },[key]);

  function save(value:Position){
    setPosition(value);
    try{localStorage.setItem(key,JSON.stringify({...value,panel:panelPosition.current}));}catch{}
  }

  function movePanel(event:PointerEvent<HTMLDivElement>){
    const drag=panelGesture.current,rect=area.current?.getBoundingClientRect();
    if(!drag||drag.pointerId!==event.pointerId||!rect)return;
    if(!drag.moved&&Math.hypot(event.clientX-drag.x,event.clientY-drag.y)<5)return;
    drag.moved=true;
    const availableX=Math.max(0,rect.width-drag.width-16),availableY=Math.max(0,rect.height-drag.height-16);
    const left=clamp(drag.left+event.clientX-drag.x,8,8+availableX);
    const top=clamp(drag.top+event.clientY-drag.y,8,8+availableY);
    const value={x:availableX?(left-8)/availableX:0,y:availableY?(top-8)/availableY:0};
    panelPosition.current=value;setFreePanel(value);
    save({side:left+drag.width/2<rect.width/2?'left':'right',height:clamp((top+drag.height/2)/rect.height,0,1)});
  }

  function coordinates(event:PointerEvent<HTMLButtonElement>){
    const rect=area.current?.getBoundingClientRect();
    if(!rect||!rect.width||!rect.height)return null;
    const x=event.clientX-rect.left;
    const height=clamp((event.clientY-rect.top)/rect.height,0,1);
    return {x:clamp(x,22,Math.max(22,rect.width-22)),height,side:x<rect.width/2?'left' as const:'right' as const};
  }

  const style={'--dock-y':(floating?.height??position.height)*100+'%',
    ...(freePanel?{'--assistant-panel-x':freePanel.x,'--assistant-panel-y':freePanel.y}:{}),
    ...(floating?{'--dock-x':floating.x+'px'}:{})} as CSSProperties;
  return <div ref={area} className="reader-assistant-dock" data-side={position.side} data-dragging={!!floating}
    data-panel-free={!!freePanel} style={style}
    onPointerDown={event=>{
      if(!event.isPrimary||event.button!==0||!(event.target instanceof Element)||panelGesture.current)return;
      const header=event.target.closest('.assistant-header');
      if(!header||event.target.closest('button,a,input,select,textarea'))return;
      const panel=header.closest('.reader-assistant-popover'),bounds=area.current?.getBoundingClientRect();
      if(!panel||!bounds)return;
      const rect=panel.getBoundingClientRect();
      panelGesture.current={pointerId:event.pointerId,x:event.clientX,y:event.clientY,
        left:rect.left-bounds.left,top:rect.top-bounds.top,width:rect.width,height:rect.height,moved:false};
      event.currentTarget.setPointerCapture(event.pointerId);event.preventDefault();
    }}
    onPointerMove={movePanel}
    onPointerUp={event=>{if(panelGesture.current?.pointerId===event.pointerId){movePanel(event);panelGesture.current=undefined;}}}
    onLostPointerCapture={event=>{if(panelGesture.current?.pointerId===event.pointerId)panelGesture.current=undefined;}}>
    <button type="button" ref={buttonRef} className="home-action reader-robot-launcher"
      aria-label={open?'收起慧研小助手':'打开慧研小助手'}
      aria-haspopup="dialog" aria-expanded={open} aria-controls={open?panelId:undefined}
      disabled={disabled}
      onClick={event=>{
        if(event.detail!==0&&skipClick.current){skipClick.current=false;return;}
        onToggle();
      }}
      onPointerDown={event=>{
        if(!event.isPrimary||event.button!==0||gesture.current)return;
        skipClick.current=false;
        gesture.current={pointerId:event.pointerId,x:event.clientX,y:event.clientY,moved:false};
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={event=>{
        const current=gesture.current;
        if(current?.pointerId!==event.pointerId)return;
        if(!current.moved&&Math.hypot(event.clientX-current.x,event.clientY-current.y)<7)return;
        current.moved=true;
        panelPosition.current=null;setFreePanel(null);
        skipClick.current=true;
        setFloating(coordinates(event));
      }}
      onPointerUp={event=>{
        const current=gesture.current;
        if(current?.pointerId!==event.pointerId)return;
        gesture.current=undefined;
        if(current.moved){
          const next=coordinates(event);
          if(next)save({side:next.side,height:next.height});
        }
        setFloating(null);
      }}
      onLostPointerCapture={()=>{
        gesture.current=undefined;
        setFloating(null);
      }}
      onKeyDown={event=>{
        switch(event.key){
          case 'ArrowLeft': save({...position,side:'left'});break;
          case 'ArrowRight': save({...position,side:'right'});break;
          case 'ArrowUp': save({...position,height:clamp(position.height-.08,0,1)});break;
          case 'ArrowDown': save({...position,height:clamp(position.height+.08,0,1)});break;
          default:return;
        }
        event.preventDefault();
      }}>
      <ReaderIcon name="robot"/><span aria-hidden="true">慧研</span>
    </button>
    {children}
  </div>;
}
