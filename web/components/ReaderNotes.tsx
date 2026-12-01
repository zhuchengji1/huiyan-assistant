'use client';

import Link from 'next/link';
import {publicPath} from './paths';
import {ReaderSource,sourceHref,sourceLocation} from './readerTypes';

export function NoteSource({source,onJump,onNavigate}:{source:ReaderSource;onJump?:(source:ReaderSource)=>void;onNavigate?:()=>void}){
  return <div className="reader-note-source">
    {onJump?<button className="text-link" onClick={()=>onJump(source)}>{source.title} · {sourceLocation(source)} · v{source.version} ↗</button>:
      <Link className="text-link" href={sourceHref(source)} onClick={onNavigate}>{source.title} · {sourceLocation(source)} · v{source.version} ↗</Link>}
    {source.rect&&source.page&&<img loading="lazy" alt="摘录的原文区域"
      src={publicPath('/api/documents/'+source.document_id+'/pages/'+source.page+'/region?rect='+source.rect.join(','))}/>}
    {source.quote&&<blockquote>{source.quote}</blockquote>}
  </div>;
}
