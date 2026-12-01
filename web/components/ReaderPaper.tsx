'use client';
import {useEffect,useState} from 'react';
import Link from 'next/link';
import {api} from './Hub';
import {publicPath} from './paths';
import LoadingProgress from './LoadingProgress';
import type {WordBlock} from './readerTypes';
import {rememberReading} from './ReaderRecent';
import {paperReadingHref} from './readerTypes';

export default function ReaderPaper({file,year,student}:{file:string;year:number;student:string|null}){
 const [blocks,setBlocks]=useState<WordBlock[]>(),[error,setError]=useState('');
 const endpoint='/course803/papers/source/'+encodeURIComponent(file);
 const url=publicPath('/api'+endpoint);
 const title=year?year+' 年真题原件':file;
 const word=/\.docx$/i.test(file);
 useEffect(()=>{
  rememberReading(student,{id:'paper:'+file+':'+year,title,href:paperReadingHref(file,year)});
  if(!word)return;
  const request=new AbortController();
  api(endpoint+'/layout',{signal:request.signal}).then(data=>setBlocks(data.blocks))
   .catch(e=>{if(!request.signal.aborted)setError(e.message);});
  return()=>request.abort();
 },[file,year,student]);
 useEffect(()=>{
  if(file!=='深大真题.docx'||!year||!blocks)return;
  const section=blocks.find(block=>block.text.replace(/\s+/g,'').startsWith(year+'年'));
  if(section)document.getElementById('paper-'+section.id)?.scrollIntoView({block:'start'});
 },[blocks,file,year]);
 return <section className="reader-paper">
  <header><Link className="quiet" href="/practice">返回习题训练</Link><h1>{title}</h1></header>
  {word?<div className="reader-paper-body">
   {error?<p role="alert">{error}</p>:!blocks?<LoadingProgress label="正在加载真题原件…"/>:
    <article className="reader-article">{blocks.map(block=><div id={'paper-'+block.id} key={block.id}>
     {block.kind==='table'?<div className="reader-word-table"><table><tbody>{block.rows?.map((row,i)=><tr key={i}>{row.map((cell,j)=><td key={j}>{cell}</td>)}</tr>)}</tbody></table></div>:
      block.kind==='heading'?<h2>{block.text}</h2>:block.text&&<p>{block.text}</p>}
     {block.images?.map(id=><img key={id} src={url+'/images/'+encodeURIComponent(id)} alt="真题插图" loading="lazy"/>)}
    </div>)}</article>}
  </div>:/\.(jpg|png)$/i.test(file)?<div className="reader-paper-body"><img className="reader-paper-scan" src={url} alt={title}/></div>:
   <iframe src={url} title={title}/>}
 </section>;
}
