'use client';
import {useState} from 'react';
import Link from 'next/link';
import PinStar from './PinStar';
import ReaderIcon from './ReaderIcons';
import {matchesReadingSearch} from './readerTypes';

type ReadingEntry={id:string;title:string;href:string};
type Entry=ReadingEntry&{pinned:boolean;seen:number};
const storageKey=(student:string)=>'huiyan-recent-reading:'+student;

function recent(student:string|null):Entry[]{
 if(!student)return [];
 try{
  const rows:Entry[]=JSON.parse(localStorage.getItem(storageKey(student))||'[]');
  return Array.isArray(rows)?rows:[];
 }catch{return [];}
}

function save(student:string|null,rows:Entry[]){
 if(!student)return;
 try{localStorage.setItem(storageKey(student),JSON.stringify(rows));}catch{}
}

export function rememberReading(student:string|null,entry:ReadingEntry){
 const rows=recent(student),previous=rows.find(item=>item.id===entry.id);
 const rest=rows.filter(item=>item.id!==entry.id);
 save(student,[{...entry,pinned:previous?.pinned||false,seen:Date.now()},
  ...rest.filter(item=>item.pinned),...rest.filter(item=>!item.pinned).slice(0,19)]);
}

export default function ReaderRecent({student,close}:{student:string|null;close:()=>void}){
 const [items,setItems]=useState(()=>recent(student));
 const [query,setQuery]=useState('');
 const sorted=items.filter(item=>matchesReadingSearch(query,item.title)).sort((a,b)=>Number(b.pinned)-Number(a.pinned)||b.seen-a.seen);
 return <div className="reader-recent-list">
  <div className="reader-file-search"><ReaderIcon name="search"/><input type="search" aria-label="搜索最近浏览"
   placeholder="输入文件名搜索" value={query} onChange={event=>setQuery(event.target.value)}/></div>
  {!sorted.length&&<p className="empty">{query.trim()?'未找到匹配文件':'暂无浏览记录'}</p>}
  {sorted.map(item=><div key={item.id}>
  <Link className="reader-library-file" href={item.href} onClick={close}>{item.title}</Link>
  <button type="button" className="pin-star-button reader-recent-star" aria-label={(item.pinned?'取消置顶 ':'置顶 ')+item.title}
   aria-pressed={item.pinned} onClick={()=>{
    const next=recent(student).map(row=>row.id===item.id?{...row,pinned:!row.pinned}:row);
    save(student,next);setItems(next);
   }}><PinStar active={item.pinned}/></button>
 </div>)}</div>;
}
