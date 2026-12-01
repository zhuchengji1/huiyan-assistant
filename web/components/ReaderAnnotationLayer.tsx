'use client';

import {CSSProperties,PointerEvent,useRef,useState} from 'react';
import {flushSync} from 'react-dom';
import type {Box} from './readerTypes';
import {defaultTextMarkStyle,type PositionedMark,type ReaderMark,type TextMarkStyle} from './useReaderAnnotations';

export type MarkTool='frame'|'text';
export type SelectedMark={scope:string;id:string};
export type AnnotationControls={
  tool:MarkTool|null;color:string;width:2|4|6|8;selected:SelectedMark|null;textStyle:TextMarkStyle;canSelectText:boolean;
  onSelect:(mark:SelectedMark|null)=>void;
  onFinishText:()=>void;
  get:(scope:string)=>Record<string,ReaderMark>;
  set:(scope:string,id:string,value:ReaderMark|null)=>void;
};

type Point=[number,number];
type Corner='nw'|'ne'|'sw'|'se';
type Gesture={pointer:number;start:Point;id:string;original:PositionedMark;action:'create'|'move'|Corner};
const clamp=(value:number,min:number,max:number)=>Math.max(min,Math.min(max,value));
const corners:Corner[]=['nw','ne','sw','se'];

function calculate(gesture:Gesture,at:Point):Box{
  const {start:[a,b],original:{box:[x,y,w,h]},action}=gesture;
  const [cx,cy]=at;
  if(action==='create'){
    return [Math.min(a,cx,.98),Math.min(b,cy,.98),Math.max(.02,Math.abs(cx-a)),Math.max(.02,Math.abs(cy-b))];
  }
  if(action==='move')return [clamp(x+cx-a,0,1-w),clamp(y+cy-b,0,1-h),w,h];
  const left=action.endsWith('w')?clamp(x+cx-a,0,x+w-.02):x;
  const right=action.endsWith('e')?clamp(x+w+cx-a,x+.02,1):x+w;
  const top=action.startsWith('n')?clamp(y+cy-b,0,y+h-.02):y;
  const bottom=action.startsWith('s')?clamp(y+h+cy-b,y+.02,1):y+h;
  return [left,top,right-left,bottom-top];
}

function positioned([x,y,w,h]:Box):CSSProperties{
  return {left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'};
}

export default function ReaderAnnotationLayer({controls,scope,block}:{controls:AnnotationControls;scope:string;block?:string}){
  const layer=useRef<HTMLDivElement>(null),textarea=useRef<HTMLTextAreaElement>(null);
  const gesture=useRef<Gesture>();
  const [preview,setPreview]=useState<{id:string;value:PositionedMark}|null>(null);
  const [editing,setEditing]=useState<string|null>(null);
  const active=controls.selected?.scope===scope?controls.selected.id:null;

  const objects=Object.entries(controls.get(scope)).filter((entry):entry is [string,PositionedMark]=>
    entry[1].type!=='memo'&&(entry[1].block||undefined)===block);
  if(preview){
    const index=objects.findIndex(([id])=>id===preview.id);
    if(index<0)objects.push([preview.id,preview.value]);else objects[index]=[preview.id,preview.value];
  }
  if(!controls.tool&&!objects.length)return null;

  function point(event:PointerEvent):Point{
    const rect=layer.current!.getBoundingClientRect();
    return [clamp((event.clientX-rect.left)/rect.width,0,1),clamp((event.clientY-rect.top)/rect.height,0,1)];
  }
  function begin(event:PointerEvent,id:string,value:PositionedMark,action:Gesture['action']){
    if(event.button!==0||gesture.current)return;
    event.preventDefault();event.stopPropagation();
    controls.onSelect({scope,id});
    gesture.current={pointer:event.pointerId,start:point(event),id,original:value,action};
    layer.current?.setPointerCapture(event.pointerId);
  }
  function edit(id:string,value?:PositionedMark){
    flushSync(()=>{
      if(active&&active!==id&&controls.get(scope)[active]?.type==='text')controls.onFinishText();
      if(value?.type==='text')controls.set(scope,id,{...value,finished:false});
      controls.onSelect({scope,id});setEditing(id);
    });
    textarea.current?.focus();
  }
  return <div ref={layer} className={'reader-annotation-layer'+(controls.tool?' drawing':'')}
    onPointerDown={event=>{
      if(event.target!==event.currentTarget||!controls.tool||event.button!==0)return;
      if(active&&controls.get(scope)[active]?.type==='text'){
        controls.onFinishText();
        return;
      }
      const [x,y]=point(event),id=crypto.randomUUID();
      const box:Box=[clamp(x,0,.72),clamp(y,0,.78),.28,.22];
      const value:PositionedMark=controls.tool==='frame'?{type:'frame',color:controls.color,width:controls.width,box,block}:
        {type:'text',text:'',box,block,finished:false,...controls.textStyle};
      begin(event,id,value,'create');
    }}
    onPointerMove={event=>{
      const current=gesture.current;
      if(!current||current.pointer!==event.pointerId)return;
      setPreview({id:current.id,value:{...current.original,box:calculate(current,point(event))}});
    }}
    onPointerUp={event=>{
      const current=gesture.current;
      if(!current||current.pointer!==event.pointerId)return;
      gesture.current=undefined;setPreview(null);
      const at=point(event);
      const moved=Math.hypot(at[0]-current.start[0],at[1]-current.start[1])>.012;
      const box=moved?calculate(current,at):current.original.box;
      if(current.action==='create'&&current.original.type==='text')edit(current.id,{...current.original,box});
      else if(moved||current.action==='create')controls.set(scope,current.id,{...current.original,box});
    }}
    onPointerCancel={()=>{gesture.current=undefined;setPreview(null);}}
    onLostPointerCapture={()=>{gesture.current=undefined;setPreview(null);}}>
    {objects.map(([id,value])=>{
      const selected=active===id;
      const typing=value.type==='text'&&selected&&editing===id&&value.finished===false;
      const interactive=value.type==='text'?(controls.tool!=='frame'&&controls.canSelectText):controls.tool==='frame';
      const textStyle=value.type==='text'?{
        color:value.color||defaultTextMarkStyle.color,
        fontSize:value.font_size||defaultTextMarkStyle.font_size,
        fontWeight:value.bold?700:400
      }:{};
      const unfinished=value.type==='text'&&value.finished===false;
      return <div key={id} data-mark-id={id} data-mark-type={value.type}
        className={'reader-positioned-mark '+value.type+(selected?' selected':'')+(unfinished?' unfinished':value.type==='text'?' finished':'')}
        style={{...positioned(value.box),...(value.type==='frame'?{borderColor:value.color,borderWidth:value.width}:textStyle)}}>
        {interactive&&!typing&&<button type="button" className="reader-mark-target"
          aria-label={value.type==='frame'?'选择矩形框':'编辑文字框'}
          onPointerDown={event=>{
            if(value.type==='frame')begin(event,id,value,'move');
            else event.stopPropagation();
          }}
          onClick={()=>value.type==='frame'?controls.onSelect({scope,id}):edit(id,value)}/>}
        {value.type==='text'&&(typing?<textarea ref={textarea} aria-label="页内文字框" maxLength={1800}
          value={value.text} placeholder="输入文字" onPointerDown={event=>event.stopPropagation()}
          onChange={event=>controls.set(scope,id,{...value,text:event.target.value})}/>:<span>{value.text}</span>)}
        {selected&&interactive&&<>
          {value.type==='text'&&<button type="button" className="reader-mark-grip" aria-label="移动文字框"
            onPointerDown={event=>begin(event,id,value,'move')}>⠿</button>}
          {corners.map(corner=><button type="button" key={corner} className={'reader-mark-handle '+corner}
            aria-label={['左上','右上','左下','右下'][corners.indexOf(corner)]+'缩放手柄'}
            onPointerDown={event=>begin(event,id,value,corner)}/>)}
        </>}
      </div>;
    })}
  </div>;
}
