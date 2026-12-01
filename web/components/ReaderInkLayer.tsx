'use client';

import {PointerEvent as ReactPointerEvent,useEffect,useRef,useState} from 'react';
import {InkEdit,InkPoint,InkSettings,InkStroke} from './useReaderInk';

const clamp=(n:number)=>Math.max(0,Math.min(1,n));
const distance=(a:InkPoint,b:InkPoint,ratio:number)=>Math.hypot(a[0]-b[0],(a[1]-b[1])/ratio);
function nearSegment(point:InkPoint,a:InkPoint,b:InkPoint,ratio:number){
  const dx=b[0]-a[0],dy=(b[1]-a[1])/ratio;
  const x=point[0]-a[0],y=(point[1]-a[1])/ratio;
  const t=dx||dy?clamp((x*dx+y*dy)/(dx*dx+dy*dy)):0;
  return Math.hypot(x-t*dx,y-t*dy);
}

function inside(point:InkPoint,polygon:InkPoint[]){
  const [x,y]=point;
  let hit=false;
  for(let i=0,j=polygon.length-1;i<polygon.length;j=i++){
    const [a,b]=polygon[i],[c,d]=polygon[j];
    if((b>y)!==(d>y)&&x<(c-a)*(y-b)/(d-b)+a)hit=!hit;
  }
  return hit;
}

function drawStroke(ctx:CanvasRenderingContext2D,stroke:InkStroke,width:number,height:number,selected=false){
  const coords=stroke.points.map(([x,y,p])=>[x*width,y*height,p]);
  const size=stroke.width*width;
  ctx.save();
  ctx.fillStyle=ctx.strokeStyle=selected?'#365fe8':stroke.color;
  if(stroke.tool==='marker'||selected){
    ctx.globalAlpha=selected ? .38 : .28;
    ctx.lineWidth=size+(selected?5:0);
    ctx.lineCap=ctx.lineJoin='round';
    ctx.beginPath();
    ctx.moveTo(coords[0][0],coords[0][1]);
    for(const [x,y] of coords.slice(1))ctx.lineTo(x,y);
    if(coords.length===1)ctx.lineTo(coords[0][0]+.01,coords[0][1]);
    ctx.stroke();
  }else{
    const radius=(p:number)=>size*(.62+p*.76)/2;
    ctx.beginPath();
    coords.forEach(([x,y,p],i)=>{
      const r=radius(p);
      ctx.moveTo(x+r,y);ctx.arc(x,y,r,0,Math.PI*2);
      if(!i)return;
      const [a,b,q]=coords[i-1],len=Math.hypot(x-a,y-b);
      if(!len)return;
      const u=-(y-b)/len,v=(x-a)/len,s=radius(q);
      ctx.moveTo(a+u*s,b+v*s);ctx.lineTo(a-u*s,b-v*s);
      ctx.lineTo(x-u*r,y-v*r);ctx.lineTo(x+u*r,y+v*r);ctx.closePath();
    });
    ctx.fill();
  }
  ctx.restore();
}

function strokeBounds(strokes:InkStroke[]){
  let left=1,top=1,right=0,bottom=0;
  for(const stroke of strokes)for(const [x,y] of stroke.points){
    left=Math.min(left,x);top=Math.min(top,y);right=Math.max(right,x);bottom=Math.max(bottom,y);
  }
  return {left,top,right,bottom};
}

type Gesture={id:number;kind:'draw'|'erase'|'lasso'|'move';points:InkPoint[];removed:Set<string>;stroke?:InkStroke};

export default function ReaderInkLayer({settings,strokes,selected,onSelect,onEdit,disabled}:{
  settings:InkSettings;strokes:InkStroke[];selected:string[];onSelect:(ids:string[])=>void;
  onEdit:(edit:InkEdit)=>Promise<boolean>;disabled:boolean;
}){
  const canvas=useRef<HTMLCanvasElement>(null);
  const gesture=useRef<Gesture>();
  const [preview,setPreview]=useState<InkEdit|null>(null);
  const frame=useRef(0);
  const latest=useRef({strokes,selected,preview});
  latest.current={strokes,selected,preview};

  function translated(input:InkStroke[],delta:InkPoint){
    const {left,top,right,bottom}=strokeBounds(input);
    const dx=Math.max(-left,Math.min(1-right,delta[0])),dy=Math.max(-top,Math.min(1-bottom,delta[1]));
    return input.map(stroke=>({...stroke,points:stroke.points.map(([x,y,p]):InkPoint=>[clamp(x+dx),clamp(y+dy),p])}));
  }

  function displacement(current:Gesture):InkPoint{
    const a=current.points[0],b=current.points.at(-1)!;
    return [b[0]-a[0],b[1]-a[1],0];
  }

  function draw(){
    const element=canvas.current;
    if(!element)return;
    const ctx=element.getContext('2d');
    if(!ctx)return;
    const {width,height}=element.getBoundingClientRect();
    if(!width||!height)return;
    const scale=Math.min(devicePixelRatio||1,2);
    const pixelsWide=Math.round(width*scale),pixelsHigh=Math.round(height*scale);
    if(element.width!==pixelsWide||element.height!==pixelsHigh){element.width=pixelsWide;element.height=pixelsHigh;}
    ctx.setTransform(scale,0,0,scale,0,0);
    ctx.clearRect(0,0,width,height);
    const {strokes,selected,preview}=latest.current;
    const active=gesture.current,ghosts=active?.kind==='move'?translated(strokes.filter(stroke=>selected.includes(stroke.id)),displacement(active)):[];
    const replaced=new Set([...(preview?.remove||[]),...(preview?.put||[]).map(stroke=>stroke.id),...ghosts.map(stroke=>stroke.id),...(active?.removed||[])]);
    const visible=[...strokes.filter(stroke=>!replaced.has(stroke.id)),...(preview?.put||[]),...ghosts];
    for(const stroke of visible){
      if(selected.includes(stroke.id))drawStroke(ctx,stroke,width,height,true);
      drawStroke(ctx,stroke,width,height);
    }
    if(active?.stroke)drawStroke(ctx,active.stroke,width,height);
    if(active?.kind==='lasso'&&active.points.length>1){
      ctx.beginPath();
      active.points.forEach(([x,y],i)=>i?ctx.lineTo(x*width,y*height):ctx.moveTo(x*width,y*height));
      ctx.closePath();ctx.lineWidth=1.5;ctx.setLineDash([5,4]);ctx.strokeStyle='#365fe8';ctx.stroke();ctx.setLineDash([]);
    }
  }

  function paint(){
    if(!frame.current)frame.current=requestAnimationFrame(()=>{frame.current=0;draw();});
  }

  useEffect(()=>{
    const element=canvas.current;
    if(!element)return;
    const observer=new ResizeObserver(paint);observer.observe(element);paint();
    return()=>{observer.disconnect();cancelAnimationFrame(frame.current);frame.current=0;};
  },[]);
  useEffect(paint,[strokes,selected,preview]);
  useEffect(()=>{gesture.current=undefined;if(canvas.current)delete canvas.current.dataset.inkWriting;paint();},[settings.tool]);

  function point(event:PointerEvent,rect:DOMRect):InkPoint{
    return [clamp((event.clientX-rect.left)/rect.width),clamp((event.clientY-rect.top)/rect.height),
      event.pointerType==='pen'&&event.pressure>0?event.pressure:.5];
  }

  function collect(current:Gesture,event:ReactPointerEvent<HTMLCanvasElement>){
    const rect=event.currentTarget.getBoundingClientRect(),native=event.nativeEvent;
    const collected=native.getCoalescedEvents?.()||[];
    for(const input of collected.length?collected:[native]){
      const next=point(input,rect),last=current.points.at(-1),ratio=rect.width/rect.height;
      if(!last||distance(next,last,ratio)>.0007){
        if(current.points.length<1800)current.points.push(next);
        else current.points[current.points.length-1]=next;
      }
      if(current.kind==='erase'){
        for(const stroke of strokes){
          if(stroke.points.some((p,i)=>nearSegment(next,p,stroke.points[i-1]||p,ratio)<stroke.width/2+.012)){
            current.removed.add(stroke.id);
          }
        }
      }
    }
    paint();
  }

  return <canvas ref={canvas} className={'reader-ink-layer'+(settings.tool?' ink-input':'')}
    data-ink-count={strokes.length} aria-label="页内手写批注"
    onPointerDown={event=>{
      if(disabled||gesture.current||!settings.tool||event.button!==0||(event.pointerType==='touch'&&!settings.finger))return;
      event.preventDefault();
      const rect=event.currentTarget.getBoundingClientRect(),first=point(event.nativeEvent,rect);
      const selectedStrokes=strokes.filter(stroke=>selected.includes(stroke.id));
      let move=false;
      if(settings.tool==='lasso'&&selectedStrokes.length){
        const {left,top,right,bottom}=strokeBounds(selectedStrokes);
        move=first[0]>=left-.02&&first[0]<=right+.02&&first[1]>=top-.02&&first[1]<=bottom+.02;
      }
      const kind=settings.tool==='eraser'?'erase':settings.tool==='lasso'?move?'move':'lasso':'draw';
      if(kind==='lasso')onSelect([]);
      const points=[first],stroke=kind==='draw'?{id:crypto.randomUUID(),tool:settings.tool as 'pen'|'marker',
        color:settings.color,width:settings.width,points}:undefined;
      gesture.current={id:event.pointerId,kind,points,stroke,removed:new Set()};
      event.currentTarget.dataset.inkWriting='true';
      event.currentTarget.setPointerCapture(event.pointerId);
      collect(gesture.current,event);
    }}
    onPointerMove={event=>{if(gesture.current?.id===event.pointerId)collect(gesture.current,event);}}
    onPointerUp={async event=>{
      const current=gesture.current;
      if(!current||current.id!==event.pointerId)return;
      collect(current,event);gesture.current=undefined;delete event.currentTarget.dataset.inkWriting;
      let edit:InkEdit={put:[],remove:[]};
      if(current.stroke)edit.put=[current.stroke];
      if(current.kind==='erase')edit.remove=[...current.removed];
      if(current.kind==='move')edit.put=translated(strokes.filter(stroke=>selected.includes(stroke.id)),displacement(current));
      if(current.kind==='lasso'&&current.points.length>2)onSelect(strokes.filter(stroke=>stroke.points.some(p=>inside(p,current.points))).map(stroke=>stroke.id));
      if(edit.put.length||edit.remove.length){
        setPreview(edit);
        try{await onEdit(edit);}finally{setPreview(null);}
      }
      paint();
    }}
    onPointerCancel={event=>{if(gesture.current?.id===event.pointerId){gesture.current=undefined;delete event.currentTarget.dataset.inkWriting;paint();}}}
    onLostPointerCapture={event=>{if(gesture.current?.id===event.pointerId){gesture.current=undefined;delete event.currentTarget.dataset.inkWriting;paint();}}}/>;
}
