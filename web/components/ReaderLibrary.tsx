import Link from 'next/link';
import {useState} from 'react';
import PinStar from './PinStar';
import type {Doc} from './Hub';
import ReaderIcon from './ReaderIcons';
import {matchesReadingSearch,sourceHref} from './readerTypes';

function category(doc:Doc){
  const modules:Record<string,string>={gis:'地理信息系统',photo:'摄影测量',remote:'遥感',survey:'测量工程'};
  if(doc.processing.source==='exam_paper')return '历年真题';
  if(doc.processing.course_module)return modules[doc.processing.course_module]||'其他资料';
  const name=doc.original_name;
  if(doc.processing.source==='course_pptx'||(/\.pptx$/i.test(name)&&/数据科学|数据挖掘/.test(name)))return '数据科学课程 PPT';
  if(/\.pdf$/i.test(name)&&(doc.processing.source==='zhishu_textbooks'||/数据挖掘|数据科学/.test(name)))return '数据科学与数据挖掘教材';
  return '其他资料';
}

function groupBy<T>(items:T[],key:(item:T)=>string){
  const groups=new Map<string,T[]>();
  for(const item of items){
    const name=key(item);
    if(!groups.has(name))groups.set(name,[]);
    groups.get(name)!.push(item);
  }
  return groups;
}

export default function ReaderLibrary({documents,active,student,onNavigate}:{documents:Doc[];active:string;student:string|null;onNavigate:()=>void}){
  const key='huiyan-library-pins:'+student;
  const [query,setQuery]=useState('');
  const [pins,setPins]=useState<string[]>(()=>{
    try{const value=JSON.parse(localStorage.getItem(key)||'[]');return Array.isArray(value)?value:[];}
    catch{return [];}
  });
  const groups=groupBy(documents.filter(doc=>matchesReadingSearch(query,doc.title,doc.original_name,category(doc))),category);
  const sequence=['地理信息系统','摄影测量','遥感','测量工程','历年真题','数据科学课程 PPT','数据科学与数据挖掘教材','其他资料'];
  const order=(doc:Doc)=>doc.processing.lecture_number||Number(doc.title.match(/^第\s*(\d+)\s*讲/)?.[1]||Number.MAX_SAFE_INTEGER);
  const file=(doc:Doc,versionLabel=false)=>{
    const pinned=pins.includes(doc.id);
    return <div className="reader-library-entry" key={doc.id}>
      <Link aria-current={doc.id===active?'page':undefined} className={'reader-library-file'+(doc.id===active?' selected':'')}
       href={sourceHref({document_id:doc.id})} onClick={onNavigate}>
       <span className="reader-file-type">{doc.original_name.split('.').at(-1)?.toUpperCase()}</span>
       <span>{versionLabel?'版本 '+doc.version:doc.title}{!doc.preview_ready&&<small> · 准备中</small>}</span>
      </Link>
      <button type="button" className="pin-star-button reader-recent-star" aria-pressed={pinned}
       aria-label={(pinned?'取消置顶 ':'置顶 ')+doc.title} onClick={()=>{
        const next=pinned?pins.filter(id=>id!==doc.id):[doc.id,...pins];
        setPins(next);try{localStorage.setItem(key,JSON.stringify(next));}catch{}
       }}><PinStar active={pinned}/></button>
    </div>;
  };
  return <div className="reader-library">
    <div className="reader-file-search"><ReaderIcon name="search"/><input type="search" aria-label="搜索资料库"
     placeholder="输入文件名搜索" value={query} onChange={event=>setQuery(event.target.value)}/></div>
    {!groups.size&&<p className="empty">{query.trim()?'未找到匹配文件':'暂无资料'}</p>}
    {sequence.map(name=>{
      const files=groups.get(name);
      if(!files)return null;
      const pinned=pins.flatMap(id=>{const doc=files.find(item=>item.id===id);return doc?[doc]:[];});
      const unpinned=files.filter(doc=>!pins.includes(doc.id));
      const books=groupBy(unpinned,doc=>doc.title);
      return <details className="reader-library-category" key={name} open={!!query.trim()||files.some(doc=>doc.id===active)||pinned.length>0}>
        <summary><ReaderIcon name="chevron"/><ReaderIcon name="library"/><strong>{name}</strong><small>{files.length}</small></summary>
        <div className="reader-library-children">
          {pinned.map(doc=>file(doc))}
          {unpinned.some(doc=>doc.processing.course_role)?Object.entries({lecture:'课程课件',book:'教材',journal:'学习档案'}).map(([role,label])=>{
            const items=unpinned.filter(doc=>doc.processing.course_role===role).sort((a,b)=>order(a)-order(b)||a.title.localeCompare(b.title,'zh-CN'));
            return items.length?<details className="reader-library-book" key={role} open={!!query.trim()||items.some(doc=>doc.id===active)}>
             <summary>{label} · {items.length}</summary>{items.map(doc=>file(doc))}
            </details>:null;
          }):name==='数据科学课程 PPT'?unpinned.slice().sort((a,b)=>order(a)-order(b)||a.title.localeCompare(b.title,'zh-CN')||b.version-a.version).map(doc=>file(doc)):
            [...books].sort(([a],[b])=>a.localeCompare(b,'zh-CN')).map(([title,versions])=>
              name==='数据科学与数据挖掘教材'||versions.length>1?<details className="reader-library-book" key={title} open={!!query.trim()||versions.some(doc=>doc.id===active)}>
                <summary><ReaderIcon name="chevron"/><span>{title}</span></summary>
                {versions.slice().sort((a,b)=>b.version-a.version).map(doc=>file(doc,true))}
              </details>:file(versions[0]))}
        </div>
      </details>;
    })}
  </div>;
}
