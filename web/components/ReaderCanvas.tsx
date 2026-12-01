'use client';

import {CSSProperties, ReactNode, RefObject, useEffect, useState} from 'react';
import {api,Doc} from './Hub';
import {publicPath} from './paths';
import ReaderInkLayer from './ReaderInkLayer';
import ReaderAnnotationLayer,{AnnotationControls} from './ReaderAnnotationLayer';
import {InkSettings,useReaderInk} from './useReaderInk';
import {Box,ReaderKind,ReaderSource,WordBlock} from './readerTypes';

type InkOverlay={settings:InkSettings;controller:ReturnType<typeof useReaderInk>;selected:string[];onSelect:(ids:string[])=>void;activePage:number};

type Layout={width:number;height:number;lines:{text:string;box:Box}[]};
export type ReaderSelection={page?:number;block?:string;quote?:string;rect?:Box;boxes?:Box[];point?:{x:number;y:number}};

const styleBox=([x,y,w,h]:Box):CSSProperties=>({left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'});
function intersectBox(rect:DOMRect, frame:DOMRect):Box|null{
  const left=Math.max(rect.left,frame.left),right=Math.min(rect.right,frame.right);
  const top=Math.max(rect.top,frame.top),bottom=Math.min(rect.bottom,frame.bottom);
  if(right<=left||bottom<=top)return null;
  return [(left-frame.left)/frame.width,(top-frame.top)/frame.height,(right-left)/frame.width,(bottom-top)/frame.height];
}

function PageFrame({doc,number,ratio,active,current,region,marks,ink,annotation,showMarks}:{
  doc:Doc;number:number;ratio:number;active:boolean;current:boolean;region?:Box;marks:ReaderSource[];ink?:InkOverlay;annotation:AnnotationControls;showMarks:boolean;
}){
  const [layout,setLayout]=useState<Layout|null>(null);
  useEffect(()=>{
    if(!current||layout)return;
    let ignore=false;
    api('/documents/'+doc.id+'/pages/'+number+'/layout').then(value=>{if(!ignore)setLayout(value);}).catch(()=>{});
    return()=>{ignore=true;};
  },[current,doc.id,number,layout]);
  return <div className="reader-sheet" data-sheet={number} style={{aspectRatio:ratio}}>
    {active&&<><img className="reader-page-image" draggable={false} alt={'原文第 '+number+' 页'}
      loading={current?'eager':'lazy'} fetchPriority={current?'high':'low'}
      src={publicPath('/api/documents/'+doc.id+'/pages/'+number+'/image?format=webp'+(doc.preview_revision?'&revision='+doc.preview_revision:''))}/>
      {marks.flatMap((mark,i)=>(mark.boxes?.length?mark.boxes:mark.rect?[mark.rect]:[])
        .map((box,j)=><span aria-hidden="true" className={'reader-mark '+(mark.color||'yellow')} key={i+':'+j} style={styleBox(box)}/>))}
      {layout?.lines.map((line,i)=><span key={i} className="reader-text-line" style={{...styleBox(line.box),
        fontSize:line.box[3]*85/ratio+'cqw',letterSpacing:0}}>{line.text}</span>)}
      {ink&&<ReaderInkLayer settings={ink.settings} strokes={ink.controller.strokes} selected={ink.selected}
        onSelect={ink.onSelect} onEdit={ink.controller.commit} disabled={ink.controller.busy||ink.controller.status==='loading'}/>}
      {region&&<span className="reader-region" style={styleBox(region)} aria-hidden="true"/>}
      {showMarks&&<ReaderAnnotationLayer controls={annotation} scope={'p'+number}/>}
    </>}
  </div>;
}

export default function ReaderCanvas({doc,kind,blocks,page,block,count,ratios,zoom,font,leading,column,canvas,marks,selection,annotation,
  onSelect,onParagraph,onMove,ink,slidePagination,showMarks}:{
  doc:Doc;kind:ReaderKind;blocks:WordBlock[];page:number;block?:string;count:number;ratios?:number[];
  zoom:number;font:number;leading:number;column:number;canvas:RefObject<HTMLDivElement>;marks:ReaderSource[];
  selection:ReaderSelection|null;annotation:AnnotationControls;showMarks:boolean;onSelect:(value:ReaderSelection)=>void;
  onParagraph:(block:WordBlock)=>void;onMove:()=>void;ink?:InkOverlay;slidePagination?:ReactNode;
}){
  function readSelection(){
    if(annotation.tool||ink?.settings.tool)return;
    const selected=window.getSelection();
    const quote=selected?.toString().trim().slice(0,2000);
    if(!selected?.rangeCount||!quote)return;
    const range=selected.getRangeAt(0);
    const parent=range.startContainer.parentElement?.closest<HTMLElement>('[data-sheet],[data-reader-block]');
    if(!parent||!parent.contains(range.endContainer)||!canvas.current?.contains(parent))return;
    const end=range.getBoundingClientRect();
    const point={x:end.left+end.width/2,y:end.bottom};
    if(parent.dataset.readerBlock){
      const part=blocks.find(item=>item.id===parent.dataset.readerBlock);
      onSelect({block:part?.id,page:part?.page,quote,point});
      return;
    }
    const frame=parent.getBoundingClientRect();
    const boxes=Array.from(range.getClientRects()).map(rect=>intersectBox(rect,frame)).filter((box):box is Box=>!!box).slice(0,60);
    onSelect({page:Number(parent.dataset.sheet),quote,boxes,point});
  }
  function frame(number:number){
    return <PageFrame key={number} doc={doc} number={number} ratio={ratios?.[number-1]||ratios?.[0]||(kind==='slides'?16/9:0.707)}
      current={page===number} active={kind==='slides'||Math.abs(page-number)<=2} annotation={annotation} showMarks={showMarks}
      ink={ink?.activePage===number?ink:undefined}
      region={selection?.page===number?selection.rect:undefined}
      marks={marks.filter(mark=>mark.page===number&&!mark.block)}/>;
  }
  return <div className={'reader-scroll reader-scroll-'+kind} ref={canvas} onScroll={onMove}
    onMouseUp={()=>setTimeout(readSelection,0)} onTouchEnd={()=>setTimeout(readSelection,100)}
    onKeyUp={event=>{if(event.shiftKey)readSelection();}}>
    {kind==='slides'&&<div className="reader-slide-stack" style={{'--slide-ratio':ratios?.[page-1]||ratios?.[0]||16/9} as CSSProperties}>
      <div className="reader-slide-stage">{frame(page)}</div>
      {slidePagination}
    </div>}
    {kind==='pdf'&&<div className="reader-pages" style={{'--reader-zoom':zoom/100} as CSSProperties}>
      {Array.from({length:count},(_,i)=><section data-reader-page={i+1} aria-label={'第 '+(i+1)+' 页'} key={i}>
        {frame(i+1)}<span className="reader-page-number">{i+1}</span>
      </section>)}
    </div>}
    {kind==='article'&&<article className="reader-article" style={{fontSize:font,lineHeight:leading,width:'min(100%, '+column+'ch)'}}>
      {blocks.map(item=>{
        const Heading=(item.level===1?'h1':item.level===2?'h2':'h3') as 'h1'|'h2'|'h3';
        const highlighted=marks.some(mark=>mark.block===item.id);
        return <section data-reader-block={item.id} key={item.id} className={(block===item.id?'reader-current ':'')+(highlighted?'reader-block-mark':'')}>
          {item.kind==='heading'?<Heading>{item.text}</Heading>:item.kind==='table'?
            <div className="reader-word-table"><table><tbody>{item.rows?.map((row,i)=><tr key={i}>{row.map((cell,j)=><td key={j}>{cell}</td>)}</tr>)}</tbody></table></div>:
            item.text&&<p>{item.text}</p>}
          {item.images?.map(image=><img loading="lazy" alt="文档插图" key={image}
            src={publicPath('/api/documents/'+doc.id+'/reading/images/'+encodeURIComponent(image))}/>)}
          {showMarks&&<ReaderAnnotationLayer controls={annotation} scope="article" block={item.id}/>}
          <button className="quiet reader-ask-paragraph" onClick={()=>onParagraph(item)}>解释这段</button>
        </section>;
      })}
    </article>}
  </div>;
}

