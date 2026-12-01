'use client';

import {useEffect,useRef,useState,type ReactNode} from 'react';

export default function ReaderNotePane({below,student,label,children}:{
  below:boolean;student:string|null;label:string;children:ReactNode;
}){
  const pane=useRef<HTMLElement>(null);
  const drag=useRef<{pointer:number;start:number;size:number}>();
  const [extent,setExtent]=useState(0);
  const [preferred,setPreferred]=useState<number|null>(null);
  const key='huiyan-note-pane:'+student+':'+(below?'height':'width');
  const min=below?108:100;
  const max=Math.max(min,Math.floor(extent*(below ? .62 : .56)));
  const base=below?Math.min(150,Math.round(extent*.22)):Math.min(290,Math.round(extent*.28));
  const limit=(value:number)=>Math.round(Math.max(min,Math.min(max,value)));
  const size=limit(preferred??base);

  useEffect(()=>{
    try{
      const value=Number(localStorage.getItem(key));
      setPreferred(value>0&&Number.isFinite(value)?value:null);
    }catch{setPreferred(null);}
    const parent=pane.current?.parentElement;
    if(!parent)return;
    const measure=()=>{
      const rect=parent.getBoundingClientRect();
      setExtent(below?rect.height:rect.width);
    };
    const observer=new ResizeObserver(measure);
    measure();
    observer.observe(parent);
    return()=>observer.disconnect();
  },[below,key]);

  function adjust(value:number){
    const next=limit(value);
    setPreferred(next);
    try{localStorage.setItem(key,String(next));}catch{}
  }

  return <aside ref={pane} className="reader-page-memo" aria-label={label}
    style={extent?{flexBasis:size}:undefined}>
    <button type="button" role="separator" className="reader-note-resize" tabIndex={0}
      aria-label={below?'调整笔记高度':'调整笔记宽度'} aria-orientation={below?'horizontal':'vertical'}
      aria-valuemin={min} aria-valuemax={max} aria-valuenow={size} aria-controls="reader-memo"
      onPointerDown={event=>{
        if(event.button!==0||drag.current)return;
        event.preventDefault();
        const start=below?event.clientY:event.clientX;
        drag.current={pointer:event.pointerId,start,size};
        event.currentTarget.setPointerCapture(event.pointerId);
      }}
      onPointerMove={event=>{
        const current=drag.current;
        if(current?.pointer!==event.pointerId)return;
        setPreferred(limit(current.size+current.start-(below?event.clientY:event.clientX)));
      }}
      onPointerUp={event=>{
        const current=drag.current;
        if(current?.pointer!==event.pointerId)return;
        drag.current=undefined;
        adjust(current.size+current.start-(below?event.clientY:event.clientX));
      }}
      onPointerCancel={()=>{drag.current=undefined;}}
      onLostPointerCapture={()=>{drag.current=undefined;}}
      onKeyDown={event=>{
        const bigger=below?'ArrowUp':'ArrowLeft',smaller=below?'ArrowDown':'ArrowRight';
        if(![bigger,smaller,'Home','End'].includes(event.key))return;
        event.preventDefault();
        adjust(event.key==='Home'?min:event.key==='End'?max:size+(event.key===bigger?20:-20));
      }}/>
    {children}
  </aside>;
}
